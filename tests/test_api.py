"""Web API: PIN gate, config, analysis on recorded data (offline)."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from ilovestock import config as cfgmod
from ilovestock import inputs, screener, watchlist
from ilovestock.api import pin as pinmod
from ilovestock.api.app import SESSION_HEADER, ProgressOut, create_app
from ilovestock.errorlog import CsvLog
from ilovestock.models import Quality
from ilovestock.plus import PlusResult, PlusRun
from ilovestock.providers import finviz
from ilovestock.providers.edgar import DilutedShares
from ilovestock.providers.finviz import FinvizProvider
from ilovestock.providers.yahoo import YahooProvider
from ilovestock.strategy_runs import save_run


def make_client(tmp_path, provider=None, **app_options):
    app = create_app(
        pin_path=tmp_path / "pin.json",
        config_path=tmp_path / "config.toml",
        provider=provider or FinvizProvider(YahooProvider()),
        static_dir=tmp_path / "no-dist",
        history_path=tmp_path / "history.csv",
        watchlist_path=tmp_path / "watchlist.txt",
        log_path=tmp_path / "log.csv",
        **app_options,
    )
    c = TestClient(app, base_url="http://127.0.0.1")
    c.pin_path = tmp_path / "pin.json"
    return c


@pytest.fixture
def client(tmp_path, fake_yf, fake_finviz):
    return make_client(tmp_path)


def login(client, pin="1234"):
    response = client.post("/api/pin/unlock", json={"pin": pin})
    assert response.status_code == 204 and "Set-Cookie" not in response.headers
    client.headers["Authorization"] = f"Bearer {response.headers[SESSION_HEADER]}"
    return client


def unlocked(client):
    pinmod.PinStore(client.pin_path).set("1234")  # what `ilovestock serve` does in the terminal
    return login(client)


def test_first_visit_asks_for_pin(client):
    assert client.get("/api/pin/status").json() == {"configured": False, "unlocked": False}
    assert client.get("/api/config").status_code == 401  # nothing open before the PIN


def test_pin_cannot_be_set_over_http(client):
    assert client.post("/api/pin/setup", json={"pin": "1234"}).status_code in (404, 405)
    assert client.post("/api/pin/unlock", json={"pin": "1234"}).status_code == 401
    unlocked(client)
    assert client.get("/api/pin/status").json() == {"configured": True, "unlocked": True}


@pytest.mark.parametrize("pin", ["123", "123456789", "12a4", ""])
def test_pin_format(tmp_path, pin):
    with pytest.raises(pinmod.PinError):
        pinmod.PinStore(tmp_path / "pin.json").set(pin)


def test_cross_origin_refused(client):
    unlocked(client)
    evil = {"Origin": "http://127.0.0.1:5173"}
    assert client.get("/api/config", headers=evil).status_code == 403
    own = {"Origin": "http://127.0.0.1"}
    assert client.get("/api/config", headers=own).status_code == 200
    assert "access-control-allow-origin" not in client.get("/api/config", headers=evil).headers


def test_pin_never_stored_in_clear(client, tmp_path):
    unlocked(client)
    assert "1234" not in (tmp_path / "pin.json").read_text()


def test_lock_and_unlock(client):
    unlocked(client)
    client.post("/api/pin/lock")
    assert client.get("/api/config").status_code == 401
    assert client.post("/api/pin/unlock", json={"pin": "0000"}).status_code == 401
    login(client)
    assert client.get("/api/config").status_code == 200


def test_session_uses_only_the_explicit_authorization_header(client):
    unlocked(client)
    response = client.get("/api/history")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    token = client.headers.pop("Authorization").removeprefix("Bearer ")
    client.cookies.set("ilovestock_session", token)
    assert client.get("/api/history").status_code == 401


def test_api_keeps_its_schema_without_serving_external_docs_scripts(client):
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404


def test_throttle_after_repeated_failures(client):
    unlocked(client)
    client.post("/api/pin/lock")
    codes = [client.post("/api/pin/unlock", json={"pin": "0000"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    # even the right PIN waits during the lockout
    assert client.post("/api/pin/unlock", json={"pin": "1234"}).status_code == 429


def test_throttle_expires():
    now = [0.0]
    t = pinmod.Throttle(clock=lambda: now[0])
    for _ in range(pinmod.MAX_FAILS):
        t.failed()
    assert t.wait_seconds() == pinmod.LOCKOUT_SECONDS
    now[0] += pinmod.LOCKOUT_SECONDS
    assert t.wait_seconds() == 0


def test_change_pin(client):
    unlocked(client)
    other = login(TestClient(client.app, base_url=str(client.base_url)))
    body = {"current_pin": "0000", "new_pin": "5678"}
    assert client.post("/api/pin/change", json=body).status_code == 401
    body["current_pin"] = "1234"
    changed = client.post("/api/pin/change", json=body)
    assert changed.status_code == 204 and "Set-Cookie" not in changed.headers
    assert other.get("/api/history").status_code == 401
    assert client.get("/api/config").status_code == 401
    client.headers["Authorization"] = f"Bearer {changed.headers[SESSION_HEADER]}"
    assert client.get("/api/config").status_code == 200
    client.post("/api/pin/lock")
    assert client.post("/api/pin/unlock", json={"pin": "1234"}).status_code == 401
    login(client, "5678")


def test_simultaneous_pin_changes_have_only_one_winner(client, monkeypatch):
    monkeypatch.setattr(pinmod, "ITERATIONS", 1000)
    unlocked(client)
    other = login(TestClient(client.app, base_url=str(client.base_url)))

    def change(browser, new_pin):
        return browser.post("/api/pin/change", json={"current_pin": "1234", "new_pin": new_pin})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(change, client, "5678")
        second = pool.submit(change, other, "4567")
        results = [(first.result(), "5678"), (second.result(), "4567")]
    assert sorted(response.status_code for response, _ in results) == [204, 401]
    winner = next(pin for response, pin in results if response.status_code == 204)
    login(client, winner)
    assert client.get("/api/history").status_code == 200


def test_untrusted_host_rejected(tmp_path):
    app = create_app(pin_path=tmp_path / "p.json", static_dir=tmp_path)
    c = TestClient(app, base_url="http://evil.example.com")
    assert c.get("/api/pin/status").status_code == 400


def test_config_read_and_update(client, tmp_path):
    unlocked(client)
    assert client.get("/api/config").json()["capital"] == 20000
    r = client.put("/api/config", json={"capital": 15000, "risk_pct": 0.5})
    assert r.status_code == 200 and r.json()["capital"] == 15000
    assert "capital = 15000" in (tmp_path / "config.toml").read_text()
    assert client.put("/api/config", json={"risk_pct": 3}).status_code == 422  # method limit
    assert client.put("/api/config", json={"nope": 1}).status_code == 422


@pytest.mark.parametrize(("route", "body"), [("analyze", {"tickers": ["HZO"]}), ("screen", {})])
def test_edgar_contact_from_settings_is_used_by_igrowth_plus(
    client, tmp_path, monkeypatch, route, body
):
    unlocked(client)
    monkeypatch.delenv("ILOVESTOCK_SEC_USER_AGENT", raising=False)
    assert client.get("/api/config").json().get("sec_contact_email") == ""
    assert client.get("/api/strategies").json()["edgar_configured"] is False
    run_request = {**body, "profile": "improved"}
    assert client.put("/api/config", json={"sec_contact_email": "invalid"}).status_code == 422

    agents = []

    def offline_run(source, *_args, fill_from_sec=False, **_kwargs):
        agents.append(
            (source.use_sec, source.edgar.user_agent if source.edgar else None, fill_from_sec)
        )
        return PlusRun(date(2026, 12, 2), "test", "UNKNOWN", None, 0, 0, [], {}, [], [])

    monkeypatch.setattr("ilovestock.api.app.run_plus", offline_run)
    assert client.post(f"/api/{route}", json=run_request).status_code == 200
    saved = client.put("/api/config", json={"sec_contact_email": " contact@example.org "})
    assert saved.status_code == 200 and saved.json()["sec_contact_email"] == "contact@example.org"
    assert cfgmod.load(tmp_path / "config.toml").sec_contact_email == "contact@example.org"
    assert client.get("/api/strategies").json()["edgar_configured"] is True
    assert client.post(f"/api/{route}", json=run_request).status_code == 200
    client.put("/api/config", json={"plus_source": "auto"}).raise_for_status()
    assert client.get("/api/strategies").json()["plus_source"] == "auto"
    assert client.post(f"/api/{route}", json=run_request).status_code == 200
    client.put("/api/config", json={"plus_source": "sec"}).raise_for_status()
    run = client.post(f"/api/{route}", json=run_request)
    assert run.status_code == 200, run.text
    assert run.json()["profile"] == "improved"
    assert agents == [
        (False, None, False),
        (False, "iLoveStock contact@example.org", False),
        (False, "iLoveStock contact@example.org", True),
        (True, "iLoveStock contact@example.org", False),
    ]
    client.put("/api/config", json={"sec_contact_email": ""}).raise_for_status()
    assert client.get("/api/strategies").json()["edgar_configured"] is False
    for mode in ("sec", "auto"):
        client.put("/api/config", json={"plus_source": mode}).raise_for_status()
        missing = client.post(f"/api/{route}", json=run_request)
        assert missing.status_code == 422 and "Settings" in missing.json()["detail"]


@pytest.mark.parametrize(
    "mode, imported, fallback, expected",
    [
        ("yahoo", False, False, ["Yahoo Finance"]),
        ("yahoo", True, False, ["Yahoo Finance", "Finviz"]),
        ("yahoo", False, True, ["Yahoo Finance", "SEC EDGAR"]),
        ("sec", False, False, ["Yahoo Finance", "SEC EDGAR", "Finviz"]),
        ("auto", False, True, ["Yahoo Finance", "SEC EDGAR"]),
    ],
)
def test_igrowth_plus_analysis_names_its_sources(
    client, monkeypatch, mode, imported, fallback, expected
):
    unlocked(client)
    as_of = date(2026, 12, 2)
    row = PlusResult("HZO")
    if fallback and mode == "auto":
        row.sec_rules = ["G-02"]
    elif fallback:
        row.sec_dilution = DilutedShares(as_of, 100, "https://www.sec.gov/")
    run = PlusRun(as_of, "test", None, None, 1, None, [], {}, [row], [], fundamentals_source=mode)
    monkeypatch.setattr("ilovestock.api.app.run_plus", lambda *a, **k: run)
    monkeypatch.setattr(finviz, "screener_tickers", lambda *a, **k: ["HZO"])
    body = {"tickers": ["HZO"], "profile": "improved"}
    if imported:
        body["finviz_url"] = "https://finviz.com/screener.ashx"
    response = client.post("/api/analyze", json=body)
    response.raise_for_status()
    sources = response.json()["sources"]
    assert [source.split(":")[0] for source in sources] == expected
    if mode == "auto":
        assert sources[1] == "SEC EDGAR: quarterly values missing or older on Yahoo"
    assert bool(response.json()["finviz_warning"]) == ("Finviz" in expected)


def test_legacy_baseline_is_equivalent_to_picking_with_yoy(client):
    unlocked(client)
    url = "/api/analyze"
    assert client.post(url, json={"tickers": ["HZO"], "profile": "invalid"}).status_code == 422
    response = client.post(url, json={"tickers": ["HZO"], "profile": "baseline_course"})
    assert response.status_code == 200
    result = response.json()
    assert result["profile"] == "current"
    assert result["methods"]["growth_basis"] == "yoy"
    assert result["results"][0]["fundamental"][0]["name"] == "Sales growth YOY"
    picking = client.post(url, json={"tickers": ["HZO"], "growth_basis": "yoy"})
    assert picking.status_code == 200
    assert result == picking.json()


@pytest.mark.parametrize(("route", "body"), [("analyze", {"tickers": ["HZO"]}), ("screen", {})])
def test_current_method_choices_apply_to_one_run(client, tmp_path, monkeypatch, route, body):
    unlocked(client)
    config_path = tmp_path / "config.toml"
    saved = {"entry_mode": "restart", "growth_basis": "qoq"}
    client.put("/api/config", json=saved).raise_for_status()
    before = config_path.read_bytes()
    assert client.get("/api/strategies").json()["default_methods"] == saved
    observed = []

    def analyze(tickers, provider, cfg, *args):
        observed.append((cfg.entry_mode, cfg.growth_basis))
        return []

    def screen(provider, cfg, *args, **kwargs):
        observed.append((cfg.entry_mode, cfg.growth_basis))
        return screener.ScreenResult(0, 0, [], [])

    monkeypatch.setattr("ilovestock.api.app.analyze_many", analyze)
    monkeypatch.setattr(screener, "screen", screen)
    url = f"/api/{route}"
    selected = {"entry_mode": "pullback", "growth_basis": "yoy"}
    assert client.post(url, json={**body, **selected}).json()["methods"] == selected
    assert client.post(url, json={**body, "growth_basis": "yoy"}).json()["methods"] == {
        **saved,
        "growth_basis": "yoy",
    }
    assert client.post(url, json=body).json()["methods"] == saved
    assert observed == [("pullback", "yoy"), ("restart", "yoy"), ("restart", "qoq")]
    assert config_path.read_bytes() == before
    assert client.post(url, json={**body, "entry_mode": "invalid"}).status_code == 422
    assert client.post(url, json={**body, **selected, "profile": "improved"}).status_code == 422


@pytest.mark.parametrize(("route", "body"), [("analyze", {"tickers": ["HZO"]}), ("screen", {})])
@pytest.mark.parametrize("default_profile", ["current", "baseline_course", "improved"])
def test_invalid_improved_settings_only_block_improved_runs(
    client,
    tmp_path,
    monkeypatch,
    route,
    body,
    default_profile,
):
    unlocked(client)
    monkeypatch.setattr(finviz, "screener_rows", lambda url: [("HZO", 1e9)])
    monkeypatch.delenv("ILOVESTOCK_SEC_USER_AGENT", raising=False)
    (tmp_path / "strategies.toml").write_text(
        f'default_profile = "{default_profile}"\n'
        'sec_user_agent = "iLoveStock test@example.test"\n'
        "[improved.risk]\nrisk_per_trade = 0.20\n",
        encoding="utf-8",
    )
    catalog = client.get("/api/strategies")
    assert catalog.status_code == 200
    assert catalog.json()["default_profile"] == (
        "current" if default_profile == "baseline_course" else default_profile
    )
    assert catalog.json()["edgar_configured"] is True
    assert catalog.json()["profiles"] == {"current": "iGrowth Picking", "improved": "iGrowth+"}
    if default_profile == "baseline_course":
        assert catalog.json()["default_methods"]["growth_basis"] == "yoy"
    for selected in ("current", "baseline_course"):
        response = client.post(f"/api/{route}", json={**body, "profile": selected})
        assert response.status_code == 200, response.json()
        assert response.json()["profile"] == "current"
    default_response = client.post(f"/api/{route}", json=body)
    assert default_response.status_code == (422 if default_profile == "improved" else 200)
    improved = client.post(f"/api/{route}", json={**body, "profile": "improved"})
    assert improved.status_code == 422
    assert "Risk per trade" in improved.json()["detail"]


def test_config_save_never_leaves_half_a_file(client, tmp_path, monkeypatch):
    unlocked(client)
    client.put("/api/config", json={"capital": 15000})
    before = (tmp_path / "config.toml").read_text()

    def crash(*a):
        raise OSError("disk full")

    monkeypatch.setattr(cfgmod.os, "replace", crash)
    with pytest.raises(OSError):
        client.put("/api/config", json={"capital": 9000})
    assert (tmp_path / "config.toml").read_text() == before


def test_analyze(client):
    unlocked(client)
    r = client.post("/api/analyze", json={"tickers": ["hzo", "WLST"]})
    assert r.status_code == 200, r.text
    doc = r.json()
    assert "not financial advice" in doc["disclaimer"]
    assert doc["data_date"] == "2026-10-19"
    hzo, wlst = doc["results"]
    assert hzo["ticker"] == "HZO" and hzo["verdict"] == "NO-BUY"
    assert any(c["note"] == "source: Finviz" for c in hzo["fundamental"])
    assert hzo["quality"]["roic_pct"] == 0.28
    assert hzo["plan"]["shares"] >= 1
    assert 2 <= len(hzo["bars"]) <= 130
    assert hzo["bars"][-1]["date"] == hzo["data_date"]
    assert hzo["bars"][-1]["close"] == pytest.approx(hzo["price"], abs=0.005)
    assert wlst["error"]  # no recorded data: reported per ticker
    assert wlst["bars"] == []


@pytest.mark.parametrize(
    "body", [{"tickers": []}, {"tickers": ["not a ticker"]}, {"tickers": ["A"] * 51}]
)
def test_analyze_bad_input(client, body):
    unlocked(client)
    if len(body["tickers"]) > 50:
        body["tickers"] = [f"T{i}" for i in range(51)]
    assert client.post("/api/analyze", json=body).status_code == 422


def test_frontend_not_built_message(client):
    assert "npm run build" in client.get("/").text


def test_parallel_guesses_cannot_skip_throttle(client):
    unlocked(client)
    client.post("/api/pin/lock")
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(
                lambda _: client.post("/api/pin/unlock", json={"pin": "0000"}).status_code, range(8)
            )
        )
    assert codes.count(401) == pinmod.MAX_FAILS and codes.count(429) == 3


def test_history_api(client):
    assert client.get("/api/history").status_code == 401  # locked
    unlocked(client)
    assert client.get("/api/history").json() == []
    client.post("/api/analyze", json={"tickers": ["HZO", "WLST"]})
    client.post("/api/analyze", json={"tickers": ["HZO"]})
    rows = client.get("/api/history").json()
    assert [r["ticker"] for r in rows] == ["HZO", "HZO"]  # WLST: data error, not saved
    assert {r["profile"] for r in rows} == {"current"}
    rid = rows[0]["id"]

    r = client.patch(f"/api/history/{rid}", json={"note": "watching", "stop": 1.5})
    assert r.status_code == 200 and r.json()["note"] == "watching" and r.json()["edited_at"]
    assert client.patch(f"/api/history/{rid}", json={"verdict": "MAYBE"}).status_code == 422
    assert client.patch("/api/history/nope", json={"note": "x"}).status_code == 404

    assert client.delete(f"/api/history/{rid}").status_code == 204
    assert len(client.get("/api/history").json()) == 1
    assert client.delete("/api/history", params={"ticker": "hzo"}).status_code == 204
    assert client.get("/api/history").json() == []


def test_archived_history_reads_legacy_analyses_and_omits_screens(client, tmp_path):
    endpoint = "/api/history/archived"
    assert client.get(endpoint).status_code == 401
    unlocked(client)
    assert client.get(endpoint).json() == []
    directory = tmp_path / "strategy-runs"
    rows = [{"ticker": "HZO", "candidate": True}]
    save_run(
        directory,
        {
            "profile": "baseline_course",
            "data_date": "2026-10-19",
            "results": [{"ticker": "HZO", "verdict": "NO-BUY"}],
        },
        datetime(2026, 10, 20),
    )
    save_run(
        directory,
        {"profile": "improved", "operation": "analyze", "improved": {"results": rows}},
        datetime(2026, 10, 21),
    )
    save_run(
        directory,
        {"profile": "improved", "screened_on": "2026-10-22", "improved": {"results": rows}},
        datetime(2026, 10, 22),
    )
    archived = client.get(endpoint).json()
    assert [(r["profile"], r["ticker"], r["outcome"]) for r in archived] == [
        ("improved", "HZO", "Entry candidate"),
        ("baseline_course", "HZO", "NO-BUY"),
    ]
    save_run(
        directory,
        {
            "profile": "improved",
            "operation": "analyze",
            "improved": {"results": [{"ticker": "ODD", "scorecard": ["not", "a", "dict"]}]},
        },
        datetime(2026, 10, 23),
    )
    archived = client.get(endpoint, params={"evaluation": True}).json()
    assert [(r["ticker"], r["evaluation"] is None) for r in archived] == [
        ("ODD", True),
        ("HZO", False),
        ("HZO", False),
    ]


def test_history_bulk_delete(client):
    assert client.post("/api/history/delete", json={"ids": ["x"]}).status_code == 401  # locked
    unlocked(client)
    for _ in range(3):
        client.post("/api/analyze", json={"tickers": ["HZO"]})
    ids = [r["id"] for r in client.get("/api/history").json()]
    r = client.post("/api/history/delete", json={"ids": [ids[0], "nope"]})
    assert r.status_code == 404 and len(client.get("/api/history").json()) == 3  # all or nothing
    assert client.post("/api/history/delete", json={"ids": ids[:2]}).status_code == 204
    assert [r["id"] for r in client.get("/api/history").json()] == ids[2:]
    assert client.post("/api/history/delete", json={"ids": []}).status_code == 422


def test_portfolio_records_only_explicitly_saved_positions(client, tmp_path):
    endpoint = "/api/portfolio"
    purchase = {"ticker": " hzo ", "shares": 2.5, "average_price": 24.50}
    assert client.get(endpoint).status_code == 401
    assert client.post(endpoint, json=purchase).status_code == 401
    unlocked(client)
    client.post("/api/analyze", json={"tickers": ["HZO"]}).raise_for_status()
    assert client.get(endpoint).json() == []
    assert client.post(endpoint, json={**purchase, "shares": 0}).status_code == 422
    assert client.post(endpoint, json={**purchase, "average_price": True}).status_code == 422

    created = client.post(endpoint, json=purchase)
    assert created.status_code == 201
    assert created.json() == [{**purchase, "ticker": "HZO"}]
    assert client.post(endpoint, json={**purchase, "shares": 9}).status_code == 409
    client.post("/api/analyze", json={"tickers": ["HZO"]}).raise_for_status()
    assert client.get(endpoint).json() == created.json()

    reopened = unlocked(make_client(tmp_path))
    assert reopened.get(endpoint).json() == created.json()
    assert (
        reopened.put(f"{endpoint}/OTHER", json={"shares": 3, "average_price": 25}).status_code
        == 404
    )
    updated = reopened.put(f"{endpoint}/hzo", json={"shares": 3, "average_price": 25})
    assert updated.json() == [{"ticker": "HZO", "shares": 3, "average_price": 25}]
    assert reopened.delete(f"{endpoint}/HZO").json() == []


def test_clear_history_removes_csv_and_archived_analyses_only(client, tmp_path):
    endpoint = "/api/history/clear"
    assert client.post(endpoint).status_code == 401
    unlocked(client)
    client.post("/api/analyze", json={"tickers": ["HZO"]}).raise_for_status()
    client.post(
        "/api/portfolio", json={"ticker": "HZO", "shares": 2, "average_price": 24}
    ).raise_for_status()
    client.put("/api/watchlist/HZO").raise_for_status()
    directory = tmp_path / "strategy-runs"
    now = datetime(2026, 12, 2)
    analysis = save_run(
        directory,
        {
            "profile": "improved",
            "operation": "analyze",
            "improved": {
                "results": [{"ticker": "HZO"}, {"ticker": "ABC"}],
            },
        },
        now,
    )
    legacy = save_run(
        directory,
        {"profile": "baseline_course", "data_date": "2026-12-01", "results": [{"ticker": "HZO"}]},
        now,
    )
    screen = save_run(directory, {"profile": "improved", "operation": "screen"}, now)
    assert len(client.get("/api/history/archived").json()) == 3

    assert client.post(endpoint).status_code == 204
    assert client.get("/api/history").json() == []
    assert client.get("/api/history/archived").json() == []
    assert not analysis.exists() and not legacy.exists() and screen.exists()
    assert client.get("/api/portfolio").json() == [
        {"ticker": "HZO", "shares": 2, "average_price": 24}
    ]
    assert client.get("/api/watchlist").json() == ["HZO"]
    assert client.post(endpoint).status_code == 204
    client.post("/api/analyze", json={"tickers": ["HZO"]}).raise_for_status()
    assert len(client.get("/api/history").json()) == 1


def test_history_pdf(client):
    body = {"title": "History", "ids": ["x"]}
    assert client.post("/api/history/pdf", json=body).status_code == 401  # locked
    unlocked(client)
    client.post("/api/analyze", json={"tickers": ["HZO"]})
    rid = client.get("/api/history").json()[0]["id"]
    r = client.post("/api/history/pdf", json={"title": "History", "ids": [rid]})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    assert client.post("/api/history/pdf", json=body).status_code == 404  # no id matches
    r = client.post("/api/history/pdf", json={"title": "History", "ids": ["nope", rid]})
    assert r.status_code == 404 and "nope" in r.json()["detail"]  # never a partial PDF
    twice = {"title": "History", "ids": [rid, rid]}
    assert client.post("/api/history/pdf", json=twice).status_code == 422
    assert client.post("/api/history/pdf", json={"title": "History", "ids": []}).status_code == 422
    assert client.post("/api/history/pdf", json={"title": "Other", "ids": [rid]}).status_code == 422


def test_watchlist_api(client, tmp_path, monkeypatch):
    assert client.get("/api/watchlist").status_code == 401  # locked
    unlocked(client)
    assert client.get("/api/watchlist").json() == []
    assert client.put("/api/watchlist/hzo").json() == ["HZO"]
    assert client.put("/api/watchlist/HZO").json() == ["HZO"]  # already there: no duplicate
    assert client.put("/api/watchlist/BRK.B").json() == ["HZO", "BRK.B"]
    assert client.put("/api/watchlist/no%20way").status_code == 422
    assert inputs.read_watchlist(tmp_path / "watchlist.txt") == ["HZO", "BRK.B"]  # CLI reads it

    monkeypatch.setattr(watchlist, "MAX", 2)
    assert client.put("/api/watchlist/WLST").status_code == 422  # full
    assert client.delete("/api/watchlist/hzo").json() == ["BRK.B"]
    assert client.delete("/api/watchlist/HZO").json() == ["BRK.B"]  # already gone: no error


def test_pin_input_checked_before_hashing(client):
    assert client.post("/api/pin/unlock", json={"pin": "1" * 100}).status_code == 422
    big = "x" * (70 * 1024)
    assert client.post("/api/pin/unlock", json={"pin": big}).status_code == 413
    chunked = client.post("/api/pin/unlock", content=iter([big.encode()]))
    assert chunked.status_code == 411  # no Content-Length: the size is not known up front


# --- screener ---
def test_screen_needs_session(client):
    assert client.post("/api/screen", json={"max": 20}).status_code == 401


def test_screen_bounds(client):
    unlocked(client)
    assert client.post("/api/screen", json={"max": 51}).status_code == 422
    assert client.post("/api/screen", json={"max": 0}).status_code == 422


def test_screen_returns_counts_and_no_history(client, monkeypatch, tmp_path):
    unlocked(client)
    monkeypatch.setattr(finviz, "screener_rows", lambda url: [("HZO", 1e9)])
    r = client.post("/api/screen", json={"max": 20})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["candidates"], body["passed"], body["hits"]) == (1, 0, [])
    assert "not financial advice" in body["disclaimer"]
    assert not (tmp_path / "history.csv").exists()


def test_screen_serializes_hits(client, monkeypatch):
    unlocked(client)
    hit = screener.ScreenHit("ABCD", "1,240M (small)", Quality(31.2, 18.1, 14.0, 4.1), 96.0, 2, 3)
    monkeypatch.setattr(
        screener, "screen", lambda *a, **k: screener.ScreenResult(47, 47, ["ZZZ"], [hit])
    )
    body = client.post("/api/screen", json={}).json()
    assert body["errors"] == ["ZZZ"]
    assert body["hits"][0]["quality"]["margin_change_pt"] == 4.1
    assert body["hits"][0]["roic_rank"] == 2


def test_screen_include_large(client, monkeypatch):
    unlocked(client)
    seen = {}

    def fake(*a, **k):
        seen.update(k)
        return screener.ScreenResult(0, 0, [], [])

    monkeypatch.setattr(screener, "screen", fake)
    body = client.post("/api/screen", json={"include_large": True}).json()
    assert seen["include_large"] is True and body["include_large"] is True
    assert client.post("/api/screen", json={}).json()["include_large"] is False


def test_screen_sample_settings_override_strategies_for_one_run(client, tmp_path, monkeypatch):
    unlocked(client)
    (tmp_path / "strategies.toml").write_text(
        "[improved.universe]\nsample_per_band = 40\n", encoding="utf-8"
    )
    assert client.get("/api/strategies").json()["plus_sample"] == {
        "sample_prefilter": False,
        "sample_per_band": 40,
    }
    seen = []

    def offline_run(source, parameters, **_kwargs):
        u = parameters["universe"]
        seen.append((u["sample_prefilter"], u["sample_per_band"]))
        return PlusRun(date(2026, 12, 2), "test", "UNKNOWN", None, 0, 0, [], {}, [], [])

    monkeypatch.setattr("ilovestock.api.app.run_plus", offline_run)
    run = {"profile": "improved", "sample_prefilter": True, "sample_per_band": 100}
    assert client.post("/api/screen", json=run).status_code == 200
    assert client.post("/api/screen", json={"profile": "improved"}).status_code == 200
    assert seen == [(True, 100), (False, 40)]  # the run's choice, then the file again
    assert client.post("/api/screen", json={**run, "sample_per_band": 101}).status_code == 422
    current = client.post("/api/screen", json={"profile": "current", "sample_prefilter": True})
    assert current.status_code == 422 and "iGrowth+" in current.json()["detail"]
    (tmp_path / "strategies.toml").write_text(
        '[improved.growth]\nmode = "sequential_strict"\n', encoding="utf-8"
    )
    assert client.post("/api/screen", json=run).status_code == 422  # Finviz has only YoY
    assert seen == [(True, 100), (False, 40)]


def test_screen_too_many_is_422(client, monkeypatch):
    unlocked(client)

    rows = [(f"T{i}", 1e9) for i in range(101)]
    monkeypatch.setattr(finviz, "screener_rows", lambda url: iter(rows))
    r = client.post("/api/screen", json={})
    assert r.status_code == 422 and "more than 100" in r.json()["detail"]


# --- progress and log ---
IDLE = {"screen": None, "analyze": None}


def test_progress_and_log_need_session(client):
    for path in ("/api/progress", "/api/log", "/api/log/csv"):
        assert client.get(path).status_code == 401
    assert client.post(f"/api/progress/{uuid4()}/stop").status_code == 401


@pytest.mark.parametrize("route", ["analyze", "screen"])
@pytest.mark.parametrize("profile", ["current", "improved"])
def test_stop_run_is_scoped_and_discards_partial_results(
    tmp_path, monkeypatch, fake_yf, fake_finviz, route, profile
):
    entered, finish = Event(), Event()
    checked = []

    def wait_for_stop():
        entered.set()
        assert finish.wait(5)

    class Picking(FinvizProvider):
        def fundamentals(self, ticker):
            checked.append(ticker)
            wait_for_stop()
            return super().fundamentals(ticker)

    class Improved:
        def history(self, ticker):
            checked.append(ticker)
            wait_for_stop()
            return YahooProvider().history(ticker)

        def sample(self, *args, **kwargs):
            checked.append("sample")
            return {"HZO": "small", "NEXT": "mid"}

    monkeypatch.setattr(screener, "candidates", lambda *a, **k: ["HZO", "NEXT"])
    client = unlocked(make_client(tmp_path, Picking(YahooProvider()), plus_provider=Improved()))
    other = TestClient(client.app, base_url="http://127.0.0.1")
    login(other)
    run_id = str(uuid4())
    progress_url = f"/api/progress?run_id={run_id}"
    stop_url = f"/api/progress/{run_id}/stop"
    payload = {"profile": profile, "run_id": run_id}
    if route == "analyze":
        payload["tickers"] = ["HZO", "NEXT"]

    with ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(client.post, f"/api/{route}", json=payload)
        try:
            assert entered.wait(5)
            assert client.get(progress_url).json()[route] is not None
            assert other.get(progress_url).json() == IDLE
            assert other.post(stop_url).status_code == 404
            assert client.post(stop_url).status_code == 204
        finally:
            finish.set()
        response = run.result(timeout=5)

    assert response.status_code == 409, response.text
    assert response.json() == {"detail": "Run stopped"}
    expected_checks = {
        ("current", "analyze"): ["HZO"],
        ("current", "screen"): ["HZO"],
        ("improved", "analyze"): ["^GSPC"],
        ("improved", "screen"): ["sample", "HZO"],
    }
    assert checked == expected_checks[profile, route]
    assert client.get(progress_url).json() == IDLE
    assert client.get("/api/progress").json() == IDLE
    assert client.post(stop_url).status_code == 404
    assert not (tmp_path / "strategy-runs").exists()
    assert not (tmp_path / "history.csv").exists()


def test_progress_idle_and_after_failure(client, monkeypatch, caplog):
    unlocked(client)
    assert client.get("/api/progress").json() == IDLE

    def fail(cfg, include_large=False, progress=None):
        progress("Reading the Finviz screener: 1 rows, 1 candidates", 0, 0)
        raise finviz.FinvizError("page changed")

    monkeypatch.setattr(screener, "candidates", fail)
    assert client.post("/api/screen", json={}).status_code == 422
    assert client.get("/api/progress").json() == IDLE  # no stale bar after a failed run
    assert [r.levelname for r in caplog.records] == ["ERROR"]


def test_progress_during_screen(tmp_path, monkeypatch):
    seen = []

    class Spy:
        def fundamentals(self, t):
            seen.append(c.app.state.running["screen"].text)
            raise ConnectionError("offline")

    c = unlocked(make_client(tmp_path, Spy()))
    monkeypatch.setattr(screener, "candidates", lambda *a, **k: ["A"])
    assert c.post("/api/screen", json={}).json()["errors"] == ["A"]
    assert seen == ["Checking fundamentals: A (1 of 1)"]


def test_progress_timing_and_phase_changes(tmp_path, monkeypatch):
    now = [0.0]
    wall = [1000.0]
    seen = []
    c = unlocked(make_client(tmp_path, clock=lambda: now[0], wall=lambda: wall[0]))

    def candidates(cfg, include_large=False, progress=None):
        def snapshot(text, done, total, at):
            now[0] = at
            progress(text, done, total)
            seen.append(c.get("/api/progress").json()["screen"])

        snapshot("reading", 0, 0, 0)
        snapshot("checking", 1, 10, 100)
        snapshot("checking", 2, 10, 110)
        wall[0] = 9000.0  # system clock changes do not affect the estimate
        seen.append(c.get("/api/progress").json()["screen"])
        snapshot("new total", 2, 20, 200)
        snapshot("new total", 4, 20, 220)
        snapshot("reading again", 0, 0, 300)
        snapshot("checking again", 2, 10, 400)
        return []

    monkeypatch.setattr(screener, "candidates", candidates)
    assert c.post("/api/screen", json={}).status_code == 200
    assert all(item["started_at"] == 1000.0 for item in seen)
    assert [item["eta_seconds"] for item in seen] == [None, None, 40, 40, 0, 80, None, 0]
    assert all(set(item) == {"text", "done", "total", "started_at", "eta_seconds"} for item in seen)
    assert c.get("/api/progress").json() == IDLE

    seen.clear()
    assert c.post("/api/screen", json={}).status_code == 200
    assert all(item["started_at"] == 9000.0 for item in seen)


def test_progress_defaults_for_older_payload():
    step = ProgressOut.model_validate({"text": "waiting", "done": 0, "total": 0})
    assert step.started_at is None and step.eta_seconds is None


def test_short_run_keeps_long_runs_progress(tmp_path, fake_yf, fake_finviz):
    # a Watchlist refresh ends while a long analysis runs: the long run's step stays on show
    step = ProgressOut(
        text="Analyzing A (3 of 40)", done=2, total=40, started_at=123, eta_seconds=None
    )

    class Racing(FinvizProvider):
        def fundamentals(self, t):
            c.app.state.running["analyze"] = step  # the long run reports its next ticker
            return super().fundamentals(t)

    c = unlocked(make_client(tmp_path, Racing(YahooProvider())))
    assert c.post("/api/analyze", json={"tickers": ["HZO"]}).status_code == 200
    assert c.get("/api/progress").json()["analyze"] == step.model_dump()


def test_log_routes(client, tmp_path):
    unlocked(client)
    assert client.get("/api/log").json() == {"path": str(tmp_path / "log.csv"), "rows": []}
    assert client.get("/api/log/csv").status_code == 404
    record = {"name": "ilovestock.screener", "levelname": "WARNING", "levelno": logging.WARNING}
    record |= {"msg": "Skipped", "ticker": "AB"}
    CsvLog(tmp_path / "log.csv").handle(logging.makeLogRecord(record))
    (row,) = client.get("/api/log").json()["rows"]
    assert (row["level"], row["where"], row["ticker"], row["message"]) == (
        "WARNING",
        "ilovestock.screener",
        "AB",
        "Skipped",
    )
    r = client.get("/api/log/csv")
    assert r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith(b"\xef\xbb\xbf")  # Excel reads the accents


def test_config_proxies_round_trip(client, tmp_path):
    unlocked(client)
    assert client.get("/api/config").json()["proxies"] == []
    r = client.put("/api/config", json={"proxies": ["http://a:1", ""]})
    assert r.status_code == 200 and r.json()["proxies"] == ["http://a:1"]
    assert 'proxies = ["http://a:1"]' in (tmp_path / "config.toml").read_text()
    assert client.put("/api/config", json={"proxies": ["socks5://a:1"]}).status_code == 422


class Unavailable:
    def __getattr__(self, name):
        raise RuntimeError("source unavailable")


@pytest.mark.parametrize("route", ["analyze", "screen"])
@pytest.mark.parametrize("profile", ["current", "improved"])
def test_runs_load_the_proxies(tmp_path, fake_yf, fake_finviz, monkeypatch, route, profile):
    client = unlocked(make_client(tmp_path, plus_provider=Unavailable()))
    (tmp_path / "config.toml").write_text('[network]\nproxies = ["http://a:1"]\n')
    monkeypatch.setattr(finviz, "screener_rows", lambda url: [("HZO", 1e9)])
    calls = []
    monkeypatch.setattr(
        "ilovestock.providers.proxies.configure", lambda urls: calls.append(tuple(urls))
    )
    body = {"tickers": ["HZO"]} if route == "analyze" else {}
    try:
        client.post(f"/api/{route}", json={**body, "profile": profile})
    except RuntimeError:  # the improved source is a stub: only the proxy setup matters here
        pass
    assert calls == [("http://a:1",)]


@pytest.mark.parametrize("profile", ["current", "improved"])
def test_invalid_proxies_stop_the_run(client, tmp_path, profile):
    unlocked(client)
    (tmp_path / "config.toml").write_text('[network]\nproxies = ["socks5://a:1"]\n')
    r = client.post("/api/analyze", json={"tickers": ["HZO"], "profile": profile})
    assert r.status_code == 422 and "proxies entry 1" in r.json()["detail"]
