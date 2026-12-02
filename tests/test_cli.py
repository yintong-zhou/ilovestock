"""Config precedence, inputs, and the CLI end to end on recorded data (offline)."""

import pytest
from rich.console import Console
from typer.testing import CliRunner

from ilovestock import cli, config, errorlog, history, inputs
from ilovestock.models import DISCLAIMER, Quality
from ilovestock.screener import ScreenHit, ScreenResult

runner = CliRunner()


# --- config ---
def test_precedence_default_file_cli(tmp_path):
    path = tmp_path / "c.toml"
    assert config.load(path).capital == 20000  # built-in default
    assert config.load(path).growth_basis == "qoq"  # the method: vs the previous quarter
    path.write_text("[portfolio]\ncapital = 5000\nrisk_pct = 0.5\n")
    cfg = config.load(path)
    assert (cfg.capital, cfg.risk_pct, cfg.r_multiple) == (5000, 0.5, 3)  # file > default
    cfg = config.load(path, {"capital": 7000, "risk_pct": None})
    assert (cfg.capital, cfg.risk_pct) == (7000, 0.5)  # CLI > file; None = not given


@pytest.mark.parametrize(
    "text",
    [
        "[portfolio]\nrisk_pct = 3\n",  # method hard limit
        "[portfolio]\nfoo = 1\n",
        "[nope]\nx = 1\n",
        '[portfolio]\ncapital = "a lot"\n',
        "[plan]\nentry_mode = 'yolo'\n",
        "not toml ===",
        "[portfolio]\ncapital = nan\n",
        "[plan]\nr_multiple = inf\n",
        "[market_cap]\nsmall_max = 100\n",  # bands must increase: micro 300 > small 100
        "[portfolio]\nmax_position_pct = 25\n",  # method: a stock is at most 10%
        "[fundamental]\nroe_min = -5\n",
        "[fundamental]\ninstitutional_own_max = 120\n",
        "[screener]\nmax_candidates = 0\n",
        "[screener]\nmax_candidates_large = 501\n",
        "[screener]\nmax_candidates = 150.5\n",
    ],
)
def test_invalid_config_rejected(tmp_path, text):
    path = tmp_path / "c.toml"
    path.write_text(text)
    with pytest.raises(config.ConfigError):
        config.load(path)


def test_dump_roundtrip(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text(config.dump(config.load(path, {"capital": 1234.5})))
    assert config.load(path).capital == 1234.5


# --- inputs ---
def test_watchlist_txt_and_csv(tmp_path):
    txt = tmp_path / "w.txt"
    txt.write_text("hzo\n\n# comment\nNIO  # inline\n")
    csv = tmp_path / "w.csv"
    csv.write_text('Ticker,Name\n"AAPL",Apple\nmsft,Microsoft\n')
    assert inputs.read_watchlist(txt) == ["HZO", "NIO"]
    assert inputs.read_watchlist(csv) == ["AAPL", "MSFT"]


def test_invalid_ticker_rejected():
    with pytest.raises(ValueError):
        inputs.normalize("not a ticker")


def test_merge_dedupes_in_order():
    assert inputs.merge(["A", "B"], ["B", "C"], ["A", "D"]) == ["A", "B", "C", "D"]


# --- CLI ---
@pytest.fixture
def offline(monkeypatch, fake_yf, fake_finviz, tmp_path):
    monkeypatch.setattr(cli, "CachedProvider", lambda p: p)
    monkeypatch.setattr(cli, "console", Console(width=200))
    monkeypatch.setattr(cli.finviz, "screener_tickers", lambda url, limit=None: ["SCRN", "HZO"])
    monkeypatch.setattr(cli.finviz, "screener_rows", lambda url: [("SCRN", 1e9), ("HZO", 1e9)])
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.toml")
    monkeypatch.setattr(history, "HISTORY_PATH", tmp_path / "history.csv")
    monkeypatch.setattr(errorlog, "LOG_PATH", tmp_path / "log.csv")
    return tmp_path


def test_help():
    result = runner.invoke(cli.app, ["--help"])
    assert result.exit_code == 0 and "analyze" in result.output


def test_analyze_combines_three_inputs(offline):
    wl = offline / "w.txt"
    wl.write_text("HZO\nWLST\n")
    result = runner.invoke(
        cli.app,
        ["analyze", "HZO", "--watchlist", str(wl), "--finviz-url", "https://finviz.com/x"],
    )
    assert result.exit_code == 0, result.output
    rows = [line.split("│")[1].strip() for line in result.output.splitlines() if "NO-BUY" in line]
    assert rows == ["HZO", "WLST", "SCRN"]  # union, deduplicated, input order
    assert "Data error" in result.output  # WLST/SCRN have no recorded data: reported, not crashed
    assert f"Data errors: details in {offline / 'log.csv'}" in result.output
    assert DISCLAIMER in result.output.replace("\n", " ")


def test_analyze_detail_shows_criteria(offline):
    result = runner.invoke(cli.app, ["analyze", "HZO", "--detail"])
    assert result.exit_code == 0, result.output
    for text in ("Sales growth QOQ", "source: Finviz", "DMI 18d", "Trade plan", "Next earnings"):
        assert text in result.output


def test_baseline_alias_runs_picking_with_yoy(offline):
    result = runner.invoke(cli.app, ["analyze", "HZO", "--profile", "baseline_course", "--detail"])
    assert result.exit_code == 0, result.output
    assert "iGrowth Picking" in result.output
    assert "Sales growth YOY" in result.output
    assert "DMI 18d" in result.output
    assert (offline / "history.csv").exists()


@pytest.mark.parametrize("args", [["analyze", "HZO"], ["screen"]])
def test_cli_validates_only_selected_strategy_settings(offline, args):
    (offline / "strategies.toml").write_text(
        "[improved.technical]\nunknown = 3\n", encoding="utf-8"
    )
    if args[0] == "screen":
        args = [*args, "--out", str(offline / "results.txt")]
    for selected in ([], ["--profile", "current"], ["--profile", "baseline_course"]):
        response = runner.invoke(cli.app, [*args, *selected])
        assert response.exit_code == 0, response.output
    improved = runner.invoke(cli.app, [*args, "--profile", "improved"])
    assert improved.exit_code == 1
    assert "Unknown strategy setting: improved.technical.unknown" in improved.output


def test_analyze_rejects_risk_above_2(offline):
    result = runner.invoke(cli.app, ["analyze", "HZO", "--risk-pct", "2.5"])
    assert result.exit_code == 1 and "risk_pct" in result.output


def test_analyze_needs_tickers(offline):
    assert runner.invoke(cli.app, ["analyze"]).exit_code == 1


def test_config_init_show_path(offline):
    assert runner.invoke(cli.app, ["config", "init"]).exit_code == 0
    assert runner.invoke(cli.app, ["config", "init"]).exit_code == 1  # no silent overwrite
    show = runner.invoke(cli.app, ["config", "show"])
    assert show.exit_code == 0 and "capital = 20000" in show.output
    path = runner.invoke(cli.app, ["config", "path"])
    assert "config.toml" in path.output


def test_analyze_exports_three_files(offline):
    out = offline / "reports"
    result = runner.invoke(
        cli.app, ["analyze", "HZO", "WLST", "--export", "md,csv,json", "--out-dir", str(out)]
    )
    assert result.exit_code == 0, result.output
    files = sorted(p.name for p in out.glob("*/*"))
    assert files == ["report.md", "results.csv", "results.json"]
    for path in out.glob("*/*"):
        text = path.read_text(encoding="utf-8")
        assert DISCLAIMER in text
        assert "2026-10-19" in text  # data date of the recorded HZO prices
        assert "Finviz" in text and "Yahoo" in text  # sources


def test_analyze_rejects_unknown_export_format(offline):
    result = runner.invoke(cli.app, ["analyze", "HZO", "--export", "pdf"])
    assert result.exit_code == 1 and "export format" in result.output


def test_serve_asks_pin_in_terminal(monkeypatch, tmp_path):
    import typer.testing
    import uvicorn

    from ilovestock.api import pin as pinmod

    path, real = tmp_path / "pin.json", pinmod.PinStore
    monkeypatch.setattr(pinmod, "PinStore", lambda: real(path))
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    # The runner's stdin is a pipe: make it act as the terminal.
    monkeypatch.setattr(typer.testing._NamedTextIOWrapper, "isatty", lambda self: True)
    result = runner.invoke(cli.app, ["serve"], input="12\n12\n4821\n4821\n")
    assert result.exit_code == 0, result.output
    assert "4 to 8 digits" in result.output  # "12" refused, asked again
    assert real(path).verify("4821")


def test_serve_reads_pin_from_desktop_window(monkeypatch, tmp_path):
    import uvicorn

    from ilovestock.api import pin as pinmod

    path, real = tmp_path / "pin.json", pinmod.PinStore
    monkeypatch.setattr(pinmod, "PinStore", lambda: real(path))
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    # stdin is a pipe, as in the desktop window: one PIN per line, no confirmation
    result = runner.invoke(cli.app, ["serve"], input="12\n4821\n")
    assert result.exit_code == 0, result.output
    assert result.output.count(cli.ASK_PIN) == 2 and "4 to 8 digits" in result.output
    assert real(path).verify("4821")


def test_serve_without_pin_answer_fails(monkeypatch, tmp_path):
    import uvicorn

    from ilovestock.api import pin as pinmod

    path, real = tmp_path / "pin.json", pinmod.PinStore
    monkeypatch.setattr(pinmod, "PinStore", lambda: real(path))
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: pytest.fail("server started"))
    result = runner.invoke(cli.app, ["serve"])  # stdin closed: nobody to ask
    assert result.exit_code == 1 and "terminal" in result.output
    assert not path.exists()


def test_free_port_skips_busy():
    import socket

    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        taken = busy.getsockname()[1]
        assert cli.free_port(taken) > taken


def test_analyze_saves_history(offline):
    runner.invoke(cli.app, ["analyze", "HZO"])
    runner.invoke(cli.app, ["analyze", "HZO", "NOPE"])  # NOPE: data error, not saved
    rows = history.read(offline / "history.csv")
    assert [r["ticker"] for r in rows] == ["HZO", "HZO"] and rows[0]["price"] > 0


def test_analyze_ticker_limit(offline):
    result = runner.invoke(cli.app, ["analyze", "AAA", "BBB", "CCC", "--max-tickers", "2"])
    assert result.exit_code == 1 and "max 2" in result.output


def test_detail_shows_quality_row(offline):
    result = runner.invoke(cli.app, ["analyze", "HZO", "--detail"])
    assert result.exit_code == 0, result.output
    assert "Quality" in result.output and "INFO" in result.output
    assert "ROIC 0.3%" in result.output


# --- screen ---
def test_screen_none_pass_exits_zero_without_file(offline):
    # offline: screener_rows -> SCRN, HZO; SCRN has no data, HZO fails (ROE 0.42%)
    result = runner.invoke(cli.app, ["screen", "--out", str(offline / "w.txt")])
    assert result.exit_code == 0, result.output
    assert "No stock passes" in result.output and not (offline / "w.txt").exists()
    assert f"Skipped for data errors: SCRN. Details: {offline / 'log.csv'}" in result.output
    assert "2 candidates from Finviz, 0 pass every fundamental rule" in result.output


def test_screen_saves_watchlist(offline, monkeypatch):
    hits = [
        ScreenHit("ABCD", "1,240M (small)", Quality(31.2, 18.1, 14.0, 4.1), 96.0, 2, 3),
        ScreenHit("EFGH", "640M (small)", Quality(22.8, 9.0, 2.7, 6.3), 93.0, 4, 1),
    ]
    monkeypatch.setattr(cli.screener, "screen", lambda *a, **k: ScreenResult(47, 47, [], hits))
    out = offline / "w.txt"
    result = runner.invoke(cli.app, ["screen", "--max", "2", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert inputs.read_watchlist(out) == ["ABCD", "EFGH"]
    assert f"ilovestock analyze --watchlist {out}" in result.output.replace("\n", "")
    assert "ROIC #2, margin #3 of 47" in result.output
    assert DISCLAIMER in result.output.replace("\n", " ")


def test_picking_screen_handoff_preserves_profile_and_growth_basis(offline, monkeypatch):
    (offline / "strategies.toml").write_text('default_profile = "improved"\n', encoding="utf-8")
    hit = ScreenHit("ABCD", "1,240M (small)", Quality(31.2, 18.1, 14.0, 4.1), 96.0, 2, 3)

    def screen(provider, cfg, *args):
        assert cfg.growth_basis == "yoy"
        return ScreenResult(1, 1, [], [hit])

    monkeypatch.setattr(cli.screener, "screen", screen)
    out = offline / "w.txt"
    result = runner.invoke(
        cli.app,
        ["screen", "--profile", "current", "--growth-basis", "yoy", "--out", str(out)],
    )
    assert result.exit_code == 0, result.output
    expected = "ilovestock analyze --profile current --growth-basis yoy --watchlist"
    assert expected in result.output.replace("\n", "")


def test_screen_failure_is_logged(offline, monkeypatch, caplog):
    def fail(*_, **__):
        raise cli.finviz.FinvizError("more than 100 micro/small/mid candidates")

    monkeypatch.setattr(cli.screener, "screen", fail)
    result = runner.invoke(cli.app, ["screen"])
    assert result.exit_code == 1 and f"Details: {offline / 'log.csv'}" in result.output
    (rec,) = caplog.records
    assert rec.levelname == "ERROR" and "more than 100" in rec.getMessage() and rec.exc_info


def test_screen_max_is_bounded():
    result = runner.invoke(cli.app, ["screen", "--max", "51"])
    assert result.exit_code == 2
    assert "1<=x<=50" in result.output or "less than or equal to 50" in result.output


@pytest.mark.parametrize("command", [["analyze", "HZO"], ["screen"]])
def test_invalid_proxies_stop_an_improved_run(tmp_path, command):
    path = tmp_path / "c.toml"
    path.write_text('[network]\nproxies = ["socks5://x:1"]\n')
    result = runner.invoke(cli.app, [*command, "--profile", "improved", "--config", str(path)])
    assert result.exit_code != 0 and "proxies entry 1" in result.output


def test_cli_run_loads_the_proxies(tmp_path, offline, monkeypatch):
    path = tmp_path / "c.toml"
    path.write_text('[network]\nproxies = ["http://a:1"]\n')
    calls = []
    monkeypatch.setattr(
        "ilovestock.providers.proxies.configure", lambda urls: calls.append(tuple(urls))
    )
    runner.invoke(cli.app, ["analyze", "HZO", "--config", str(path)])
    assert calls == [("http://a:1",)]
