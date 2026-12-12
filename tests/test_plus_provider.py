import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest


def test_sample_uses_cap_buckets_and_reuses_closed_session(tmp_path, monkeypatch):
    from ilovestock.providers.plus import PlusSources

    def rows(url):
        assert "geo_usa" in url and "o=-marketcap" in url
        band = url.split("cap_")[1].split("&", 1)[0].upper()
        yield "SHARED", 100
        yield band, 80
        yield "UNCHOSEN", 60

    monkeypatch.setattr("ilovestock.providers.finviz.screener_rows", rows)
    source = PlusSources("iLoveStock dev@example.com", tmp_path)
    session = date(2026, 6, 9)
    expected = {"SHARED": "small", "SMALL": "small", "MID": "mid", "LARGE": "large", "MEGA": "mega"}
    assert source.sample(2, False, session) == expected

    def unavailable(*_):
        raise RuntimeError("network unavailable")

    monkeypatch.setattr("ilovestock.providers.finviz.screener_rows", unavailable)
    assert PlusSources("iLoveStock dev@example.com", tmp_path).sample(2, False, session) == expected
    with pytest.raises(RuntimeError, match="network unavailable"):
        source.sample(2, True, session)


def _growth_rules(**universe):
    from ilovestock.strategy_config import load_strategies

    rules = load_strategies(Path("does-not-exist.toml")).improved
    rules["universe"].update(universe)
    return rules


CODES = "fa_salesqoq_o20,fa_epsqoq_o20,fa_roi_o10,fa_peg_u2,sh_price_o5"


def test_sample_prefilter_is_off_by_default_and_has_its_own_cache(tmp_path, monkeypatch):
    from ilovestock.providers.plus import PlusSources

    urls = []

    def rows(url):
        urls.append(url)
        yield url, 100

    monkeypatch.setattr("ilovestock.providers.finviz.screener_rows", rows)
    session = date(2026, 6, 9)
    PlusSources("", tmp_path, rules=_growth_rules()).sample(1, False, session)
    assert urls and all("fa_" not in url for url in urls)
    urls.clear()
    on = PlusSources("", tmp_path, rules=_growth_rules(sample_prefilter=True))
    on.sample(1, False, session)  # the unfiltered sample of the same day must not be reused
    assert urls and all("geo_usa,cap_" in u and f",{CODES}&" in u for u in urls)


def test_sample_prefilter_skips_an_empty_band_only_when_filtered(tmp_path, monkeypatch):
    from ilovestock.providers import finviz
    from ilovestock.providers.plus import PlusSources

    def rows(url):
        if "cap_mega" in url:
            raise finviz.FinvizError("no rows: no stock matches the filters")
        yield "AAA", 100

    monkeypatch.setattr("ilovestock.providers.finviz.screener_rows", rows)
    session = date(2026, 6, 9)
    on = PlusSources("", tmp_path / "on", rules=_growth_rules(sample_prefilter=True))
    assert on.sample(1, False, session) == {"AAA": "small"}  # mega had no match: skipped
    off = PlusSources("", tmp_path / "off", rules=_growth_rules())
    with pytest.raises(finviz.FinvizError, match="no rows"):
        off.sample(1, False, session)


def test_finviz_accepts_the_sample_prefilter():
    # Finviz silently ignores unknown codes: a code missing from the applied list is wrong
    from ilovestock.providers.plus import sample_filters

    page = Path(__file__).parent / "fixtures" / "finviz_screener_plus_prefilter.html"
    m = re.search(
        r'applied-filters"><span> <b>Filters:</b> (.*?)</span>',  # Finviz markup varies by page
        page.read_text(encoding="utf-8"),
    )
    applied = set(m.group(1).replace("<!-- -->", " ").split())
    extra = sample_filters(_growth_rules(sample_prefilter=True))
    assert extra == "," + CODES
    assert {":".join(c.rsplit("_", 1)) for c in CODES.split(",")} <= applied
    assert {"geo:usa", "cap:small"} <= applied


@pytest.mark.parametrize(
    ("agent", "rs_lookback_days", "window"),
    [
        ("", 252, {"start": "2024-12-09"}),
        ("", 390, {"start": "2024-09-09"}),
        ("iLoveStock dev@example.com", 252, {"period": "2y"}),
        ("iLoveStock dev@example.com", 520, {"start": "2024-02-09"}),
    ],
)
def test_history_preserves_split_events_and_drops_incomplete_session(
    tmp_path, monkeypatch, agent, rs_lookback_days, window
):
    from ilovestock.providers.plus import PlusSources
    from ilovestock.strategy_config import load_strategies

    now = pd.Timestamp("2026-06-09 15:00:00", tz="America/New_York")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)

    class Ticker:
        history_metadata = {"currency": "USD"}

        def history(self, *, auto_adjust, actions, **kwargs):
            assert kwargs == window
            assert auto_adjust is False and actions
            return pd.DataFrame(
                {
                    "Open": [98, 102],
                    "High": [103, 105],
                    "Low": [96, 101],
                    "Close": [100, 103],
                    "Adj Close": [95, 98],
                    "Volume": [200, 300],
                    "Stock Splits": [2, 0],
                },
                index=pd.date_range("2026-06-08", periods=2, tz="America/New_York"),
            )

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    rules = load_strategies(tmp_path / "strategies.toml").improved
    rules["technical"]["rs_lookback_days"] = rs_lookback_days
    daily = PlusSources(agent, tmp_path, rules=rules).history("TES.T")
    assert daily["Close"].tolist() == [100]
    assert daily["Stock Splits"].tolist() == [2]
    assert daily.index.tolist() == [pd.Timestamp("2026-06-08")]


def test_price_cache_rolls_at_scheduled_early_close_without_yahoo_close(tmp_path, monkeypatch):
    from ilovestock.providers.plus import PlusSources

    now = at_ny("2026-11-27 12:45")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)

    class Ticker:
        history_metadata = {"currency": "USD"}

        def history(self, **_):
            return pd.DataFrame(
                {
                    "Open": [98, 102],
                    "High": [103, 105],
                    "Low": [96, 101],
                    "Close": [100, 103],
                    "Volume": [200, 300],
                },
                index=pd.DatetimeIndex(["2026-11-25", "2026-11-27"], tz="America/New_York"),
            )

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    source = PlusSources("iLoveStock dev@example.com", tmp_path)
    assert source.history("TEST")["Close"].tolist() == [100]
    now = at_ny("2026-11-27 13:15")
    assert source.history("TEST")["Close"].tolist() == [100, 103]


@pytest.mark.parametrize(("release_time", "after_close"), [("17:00", True), ("09:20", False)])
def test_snapshot_is_date_bounded_and_only_uses_known_ownership_and_estimates(
    tmp_path, monkeypatch, release_time, after_close
):
    from ilovestock.providers.plus import PlusSources

    now = pd.Timestamp("2026-06-09 18:00:00", tz="America/New_York")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)

    class Ticker:
        info = {
            "quoteType": "EQUITY",
            "exchange": "NMS",
            "sector": "Technology",
            "industry": "Software",
            "financialCurrency": "USD",
        }
        calendar = {"Earnings Date": [date(2026, 6, 10)]}
        _analysis = SimpleNamespace(
            _earnings_trend=[
                {
                    "period": "0y",
                    "endDate": "2026-12-31",
                    "epsTrend": {
                        "current": {"raw": 2.4},
                        "60daysAgo": {"raw": 2},
                    },
                },
                {
                    "period": "+1y",
                    "endDate": "2027-12-31",
                    "epsTrend": {
                        "current": {"raw": 2.8},
                        "60daysAgo": {"raw": 2.8},
                    },
                },
                {"period": "+5y", "growth": {"raw": 0.18}},
            ]
        )

        def get_earnings_estimate(self):
            return pd.DataFrame(
                {"avg": [2.4, 2.8], "numberOfAnalysts": [4, 5]}, index=["0y", "+1y"]
            )

        def get_earnings_dates(self, limit):
            assert limit > 0
            return pd.DataFrame(
                {"Reported EPS": [1.01, float("nan")], "EPS Estimate": [1, 1.1]},
                index=pd.DatetimeIndex(
                    [f"2026-05-01 {release_time}", "2026-06-10 08:00"], tz="America/New_York"
                ),
            )

        def get_earnings_history(self):
            pytest.fail("The earnings release date should not require an EPS comparison")

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    monkeypatch.setattr(
        "ilovestock.providers.finviz.get_stock",
        lambda _: {
            "Ticker": "TEST",
            "Insider Own": "6.5%",
            "Inst Own": "59%",
            "Inst Trans": "-1.6%",
            "Insider Trans": "3%",
        },
    )
    source = PlusSources("iLoveStock dev@example.com", tmp_path)
    live = source.snapshot("TEST", now.date())
    assert (live.instrument_type, live.us_listing, live.sector) == ("EQUITY", True, "Technology")
    assert (live.insider_ownership, live.institutional_ownership, live.institutional_change) == (
        0.065,
        0.59,
        -0.016,
    )
    assert live.insider_net_buy is None
    assert (live.eps_fy1, live.eps_fy2, live.long_term_growth) == (2.4, 2.8, 0.18)
    assert live.rev_fy1 == pytest.approx(0.2)
    assert live.rev_fy2 == 0
    assert live.revision_trends[60] == (pytest.approx(0.2), 0)
    assert live.next_earnings == date(2026, 6, 10)
    assert live.last_earnings == date(2026, 5, 1)
    assert live.last_earnings_after_close is after_close

    path = next((tmp_path / "snapshots").rglob("*.json"))
    cached = json.loads(path.read_text(encoding="utf-8"))
    cached.update(eps_beat=True, revenue_beat=None, report_period_end="2026-03-31")
    path.write_text(json.dumps(cached), encoding="utf-8")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now + pd.Timedelta(days=1))
    assert source.snapshot("TEST", now.date()) == live
    older = source.snapshot("TEST", date(2026, 5, 1))
    assert (older.sector, older.eps_fy1, older.next_earnings, older.observed_at) == (None,) * 4


def test_fresh_snapshot_cannot_cross_new_york_midnight(tmp_path, monkeypatch):
    from ilovestock.providers.plus import PlusSources

    now = pd.Timestamp("2026-06-09 23:59:59", tz="America/New_York")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)

    class Ticker:
        @property
        def info(self):
            nonlocal now
            now += pd.Timedelta(seconds=2)
            return {"quoteType": "ETF", "exchange": "PCX", "sector": "Fund"}

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    result = PlusSources("iLoveStock dev@example.com", tmp_path).snapshot("TEST", date(2026, 6, 9))
    assert result.instrument_type is None and result.observed_at is None


@pytest.fixture
def dated_quotes(monkeypatch):
    state = SimpleNamespace(now=None, broken=False)
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: state.now)

    class Ticker:
        @property
        def info(self):
            if state.broken:
                raise RuntimeError("quote feed unavailable")
            return {"quoteType": "ETF", "exchange": "PCX", "sector": state.now.isoformat()}

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    return state


def at_ny(when):
    return pd.Timestamp(when, tz="America/New_York")


def test_monday_preopen_snapshot_cannot_score_friday(tmp_path, dated_quotes):
    from ilovestock.providers.plus import PlusSources

    source = PlusSources("iLoveStock dev@example.com", tmp_path)
    dated_quotes.now = at_ny("2026-06-12 17:00")
    source.snapshot("TEST", dated_quotes.now.date())
    dated_quotes.now = at_ny("2026-06-15 08:00")
    friday = source.snapshot("TEST", dated_quotes.now.date(), cutoff=at_ny("2026-06-12 16:00"))
    assert friday.observed_at is None and friday.instrument_type is None
    monday = source.snapshot("TEST", dated_quotes.now.date())
    assert monday.observed_at == at_ny("2026-06-15 08:00")


@pytest.mark.parametrize(
    ("trading_day", "late", "close"),
    [("2026-06-12", "17:00", "16:00"), ("2026-11-27", "13:15", "13:00")],
)
def test_late_capture_preserves_preclose_vintage(tmp_path, dated_quotes, trading_day, late, close):
    from ilovestock.providers.plus import PlusSources

    source = PlusSources("iLoveStock dev@example.com", tmp_path)
    dated_quotes.now = at_ny(f"{trading_day} 12:30")
    early = source.snapshot("TEST", dated_quotes.now.date())
    dated_quotes.now = at_ny(f"{trading_day} {late}")
    after = source.snapshot("TEST", dated_quotes.now.date())
    timely = source.snapshot(
        "TEST", dated_quotes.now.date(), cutoff=at_ny(f"{trading_day} {close}")
    )
    assert early.observed_at != after.observed_at
    assert timely == early


def test_missing_or_unavailable_quote_can_reuse_only_previous_session(tmp_path, dated_quotes):
    from ilovestock.providers.plus import PlusSources

    source = PlusSources("iLoveStock dev@example.com", tmp_path)
    dated_quotes.now = at_ny("2026-06-11 17:00")
    previous = source.snapshot("TEST", dated_quotes.now.date())
    dated_quotes.now = at_ny("2026-06-15 08:00")
    dated_quotes.broken = True
    assert (
        source.snapshot("TEST", dated_quotes.now.date(), cutoff=at_ny("2026-06-12 16:00"))
        == previous
    )

    dated_quotes.now = at_ny("2026-06-15 17:00")
    too_old = source.snapshot("TEST", dated_quotes.now.date(), cutoff=at_ny("2026-06-15 16:00"))
    assert too_old.observed_at is None and too_old.instrument_type is None


@pytest.mark.parametrize("agent", ["", "iLoveStock dev@example.com"])
def test_arbitrary_historical_cutoff_does_not_fetch_live_quotes(
    tmp_path, dated_quotes, monkeypatch, agent
):
    from ilovestock.providers.plus import PlusSources

    dated_quotes.now = at_ny("2026-06-18 17:00")

    def unexpected_quote(*_):
        pytest.fail("historic cutoff triggered a live quote fetch")

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", unexpected_quote)
    source = PlusSources(agent, tmp_path)
    actual = source.snapshot("TEST", dated_quotes.now.date(), cutoff=at_ny("2026-06-12 16:00"))
    assert actual.observed_at is None


@pytest.fixture
def one_proxy():
    from ilovestock.providers import proxies

    proxies.configure(["http://p1:1"])
    yield {"http": "http://p1:1", "https": "http://p1:1"}
    proxies.configure([])


def test_history_fails_over_on_dead_proxy(tmp_path, monkeypatch, one_proxy):
    import yfinance as yf
    from curl_cffi.requests import exceptions as curl_errors

    from ilovestock.providers.plus import PlusSources

    now = pd.Timestamp("2026-06-09 18:00:00", tz="America/New_York")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)
    seen = []

    class Ticker:
        history_metadata = {"currency": "USD"}

        def history(self, **_):
            seen.append(yf.config.network.proxy)
            if len(seen) == 1:
                raise curl_errors.ConnectionError("proxy refused")
            return pd.DataFrame(
                {"Open": [98], "High": [103], "Low": [96], "Close": [100], "Volume": [200]},
                index=pd.date_range("2026-06-08", periods=1, tz="America/New_York"),
            )

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    daily = PlusSources("iLoveStock dev@example.com", tmp_path).history("TEST")
    assert daily["Close"].tolist() == [100]
    assert seen == [one_proxy, {}]


def test_observe_reads_go_through_the_proxy(tmp_path, monkeypatch, one_proxy):
    import yfinance as yf

    from ilovestock.providers.plus import PlusSources

    now = pd.Timestamp("2026-06-09 15:00:00", tz="America/New_York")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)
    seen = []

    class Ticker:
        @property
        def info(self):
            seen.append(yf.config.network.proxy)
            return {"quoteType": "ETF", "exchange": "PCX"}  # not an equity: no further reads

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    PlusSources("iLoveStock dev@example.com", tmp_path).snapshot("TEST", date(2026, 6, 9))
    assert seen == [one_proxy]


def test_observe_finviz_http_error_is_logged_not_hidden(tmp_path, monkeypatch, caplog):
    import requests

    from ilovestock.providers.plus import PlusSources

    now = pd.Timestamp("2026-06-09 15:00:00", tz="America/New_York")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)

    class Ticker:
        info = {"quoteType": "EQUITY", "exchange": "NMS", "industry": "Software"}
        calendar = {}

        def get_earnings_estimate(self):
            return pd.DataFrame()

        def get_earnings_dates(self, limit):
            return pd.DataFrame()

        def get_earnings_history(self):
            return pd.DataFrame()

    def finviz_404(ticker):
        response = requests.Response()
        response.status_code = 404
        raise requests.HTTPError("404 Client Error", response=response)

    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    monkeypatch.setattr("ilovestock.providers.finviz.get_stock", finviz_404)
    PlusSources("iLoveStock dev@example.com", tmp_path).snapshot("TEST", date(2026, 6, 9))
    assert "iGrowth+ Finviz ownership unavailable" in caplog.text


def test_yahoo_snapshot_reads_recorded_quote_fields(tmp_path, monkeypatch):
    from conftest import FIX

    from ilovestock.providers.plus import PlusSources

    # Financial fields from the DAN snapshot captured on 2026-12-03.
    info = json.loads((FIX / "DAN_plus_info.json").read_text(encoding="utf-8"))
    quote = SimpleNamespace(
        info={**info, "quoteType": "EQUITY", "exchange": "NYQ", "industry": "Auto Parts"},
        quarterly_income_stmt=pd.DataFrame(),
        calendar={},
        get_earnings_estimate=pd.DataFrame,
        get_earnings_dates=lambda **_: pd.DataFrame(),
    )
    now = at_ny("2026-12-03 04:05")
    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)
    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: quote)

    snapshot = PlusSources("", tmp_path).snapshot("DAN", now.date())
    assert snapshot.yahoo_financials == {"cash": 321_000_000, "ev_sales": 0.446}
    assert snapshot.insider_ownership == 0.01723


def test_year_over_year_reads_the_recorded_yahoo_statement():
    from conftest import FIX

    from ilovestock.providers.plus import _year_over_year

    statement = pd.read_csv(FIX / "HZO_income.csv", index_col=0)
    values, latest, year_ago = _year_over_year(statement)
    assert (latest, year_ago) == (date(2026, 6, 30), date(2025, 6, 30))
    assert values == {
        "revenue_latest": 611258000.0,
        "revenue_year_ago": 657159000.0,
        "eps_latest": 0.66,
        "eps_year_ago": -2.42,
        "shares_latest": 23157811.0,
        "shares_year_ago": 21515092.0,
    }
    # Yahoo can drop the Total Revenue row: Operating Revenue stands in for both quarters.
    assert _year_over_year(statement.drop(index="Total Revenue"))[0] == values
    # Without the year-ago quarter only the latest quarter end is known.
    assert _year_over_year(statement.iloc[:, :4]) == ({}, date(2026, 6, 30), None)
