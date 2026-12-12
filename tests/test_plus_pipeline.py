from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import partial
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ilovestock.providers.edgar import Quarter
from ilovestock.strategy_config import load_strategies


class FixtureSources:
    as_of = date(2026, 6, 12)
    use_sec = True

    def sample(self, per_band, allow_micro, as_of, *, check_progress=None):
        return {"AAA": "small", "BBB": "mid"}

    def history(self, ticker):
        dates = pd.bdate_range(end=self.as_of, periods=320)
        if ticker == "EURUSD=X":
            return pd.DataFrame({"Close": 1.1}, index=dates)
        close = 47 + np.arange(len(dates)) / 100
        volume = np.full(len(dates), 250_000)
        if ticker == "AAA":
            close[-1] += 0.3
            volume[-1] *= 2
        return pd.DataFrame(
            {
                "Open": close,
                "High": close + 0.15,
                "Low": close - 0.15,
                "Close": close,
                "Volume": volume,
                "Stock Splits": 0.0,
            },
            index=dates,
        )

    def snapshot(self, ticker, as_of, *, cutoff=None):
        return SimpleNamespace(
            sector="Industrials",
            industry="Equipment",
            instrument_type="EQUITY",
            us_listing=True,
            next_earnings=as_of + timedelta(days=35),
            last_earnings=as_of - timedelta(days=45),
            last_earnings_after_close=True,
            insider_ownership=0.1,
            institutional_ownership=0.5,
            institutional_change=0.1,
            rev_fy1=0.1,
            rev_fy2=0.1,
            eps_fy1=5,
            eps_fy2=6,
            long_term_growth=0.25,
            insider_net_buy=None,
            observed_at=cutoff,
        )

    def quarters(self, ticker, cutoff):
        ends = pd.date_range(end="2026-03-31", periods=8, freq="QE")[::-1]
        return [
            Quarter(
                end.date(),
                (end + pd.Timedelta(days=35)).date(),
                {
                    "revenue": 185e6 - i * 13e6,
                    "gross_profit": 80e6 - i * 7e6,
                    "operating_income": 52e6 - i * 5e6,
                    "depreciation_amortization": 1e6,
                    "pretax_income": 45e6,
                    "income_tax_expense": 9e6,
                    "net_income": 30e6,
                    "eps_diluted": 2 - i * 0.2,
                    "cfo": 44e6,
                    "capex": 5e6,
                    "total_debt": 100e6,
                    "cash_and_short_term_investments": 120e6,
                    "total_equity": 300e6,
                    "shares_diluted_weighted": 35e6 if ticker == "BBB" and i == 0 else 20e6,
                    "shares_outstanding": 20e6,
                },
            )
            for i, end in enumerate(ends)
        ]


def test_analysis_loads_only_requested_tickers_and_market_indexes(tmp_path):
    from ilovestock.plus import run_plus

    class TrackedSources(FixtureSources):
        def __init__(self):
            self.histories = []
            self.snapshots = []

        def sample(self, *_args, **_kwargs):
            pytest.fail("Analysis requested the Finviz stock sample")

        def history(self, ticker):
            self.histories.append(ticker)
            daily = super().history(ticker)
            if ticker in ("^DJI", "^IXIC"):
                daily["Close"] = daily["Close"].iloc[::-1].to_numpy()
            return daily

        def snapshot(self, ticker, as_of, **kwargs):
            self.snapshots.append(ticker)
            return super().snapshot(ticker, as_of, **kwargs)

    settings = load_strategies(tmp_path / "strategies.toml")
    now = datetime.fromisoformat("2026-06-12T18:00:00-04:00")
    scan = run_plus(FixtureSources(), settings.improved, now, max_results=1)
    source = TrackedSources()
    analysis = run_plus(source, settings.improved, now, tickers=["AAA"])
    row = analysis.results[0]
    assert source.histories == ["^GSPC", "^DJI", "^IXIC", "AAA", "EURUSD=X"]
    assert source.snapshots == ["AAA"]
    assert analysis.sample == {} and analysis.universe_size == 1
    assert (scan.sample_prefilter, analysis.sample_prefilter) == (False, None)
    assert analysis.indexes_above_sma == {
        "S&P 500": True,
        "Dow Jones": False,
        "Nasdaq Composite": False,
    }
    assert analysis.breadth == pytest.approx(1 / 3)
    assert analysis.regime == "HALF"
    assert scan.shortlist == ["AAA"]
    assert {"V-01", "M-01", "M-05"}.isdisjoint(rule.id for rule in row.scorecard.criteria)
    assert row.signal.kind == "BREAKOUT"
    assert row.candidate and row.sizing.shares > 0
    assert row.bars
    assert scan.results[1].knockouts[-1].status == "FAIL"


@pytest.mark.parametrize("primary_can_trade", [True, False])
def test_secondary_depends_on_a_sized_primary(tmp_path, monkeypatch, primary_can_trade):
    from ilovestock import plus

    class SameSetups(FixtureSources):
        def history(self, ticker):
            return super().history("AAA" if ticker == "BBB" else ticker)

        def quarters(self, ticker, cutoff):
            return super().quarters("AAA", cutoff)

        def snapshot(self, ticker, as_of, **options):
            result = super().snapshot(ticker, as_of, **options)
            result.industry = ticker
            return result

    score, trade_size = plus.score, plus.trade_size
    tiers = iter(("PRIMARY", "SECONDARY"))

    def score_with_tier(*args, **kwargs):
        return replace(score(*args, **kwargs), tier=next(tiers))

    def size_for_industry(signal, price, atr, adv, cap, industry, fx, cfg, **options):
        sized = trade_size(signal, price, atr, adv, cap, industry, fx, cfg, **options)
        if industry == "AAA" and not primary_can_trade:
            return replace(sized, shares=0, reason="STOP_TOO_WIDE")
        return sized

    monkeypatch.setattr(plus, "score", score_with_tier)
    monkeypatch.setattr(plus, "trade_size", size_for_industry)
    cfg = load_strategies(tmp_path / "strategies.toml").improved
    now = datetime.fromisoformat("2026-06-12T18:00:00-04:00")
    primary, secondary = plus.run_plus(SameSetups(), cfg, now, tickers=["AAA", "BBB"]).results
    assert primary.candidate == primary_can_trade and secondary.candidate != primary_can_trade
    assert ("PRIMARY_SIGNAL_EXISTS" in secondary.entry_reasons) == primary_can_trade


def test_screener_only_filters_fundamentals(tmp_path):
    from ilovestock.plus import run_plus

    class FundamentalSources(FixtureSources):
        def history(self, ticker):
            assert ticker in ("AAA", "BBB"), ticker
            return super().history(ticker)[["Close", "Stock Splits"]]

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    cfg["universe"].update(min_price=100, min_adv_value=1e12)
    scan = run_plus(FundamentalSources(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"))
    assert scan.shortlist == ["AAA"]
    row, rejected = scan.results
    assert {rule.id[0] for rule in row.scorecard.criteria} == {"G", "Q", "V"}
    assert row.signal is row.sizing is row.timing is row.verdict is None
    assert rejected.knockouts[-1].status == "FAIL"
    assert scan.regime is None and scan.indexes_above_sma == {}


def test_screener_reports_fundamental_coverage_errors(tmp_path):
    from ilovestock.plus import run_plus

    class BrokenData(FixtureSources):
        def quarters(self, ticker, cutoff):
            if ticker == "BBB":
                raise RuntimeError("offline")
            return super().quarters(ticker, cutoff)

    settings = load_strategies(tmp_path / "strategies.toml")
    scan = run_plus(
        BrokenData(), settings.improved, datetime.fromisoformat("2026-06-12T18:00:00-04:00")
    )
    assert scan.coverage_errors[0].startswith("BBB")
    card = scan.results[0].scorecard
    assert next(r for r in card.criteria if r.id == "V-01").status == "PASS"


def test_screener_uses_the_previous_close_until_yahoo_publishes_the_session(tmp_path):
    from ilovestock.plus import run_plus

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    # Monday after the close; the fixture's last bar is Friday 2026-06-12.
    late = run_plus(FixtureSources(), cfg, datetime.fromisoformat("2026-06-15T16:05:00-04:00"))
    assert late.shortlist == ["AAA"] and not late.coverage_errors
    stale = run_plus(FixtureSources(), cfg, datetime.fromisoformat("2026-06-16T18:00:00-04:00"))
    assert all(row.error for row in stale.results)


def test_stale_index_bar_blocks_entry_even_if_stock_data_is_complete(tmp_path):
    from ilovestock.plus import run_plus

    class StaleIndex(FixtureSources):
        def history(self, ticker):
            daily = super().history(ticker)
            return daily.iloc[:-1] if ticker == "^DJI" else daily

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(
        StaleIndex(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"), tickers=["AAA"]
    )
    assert run.indexes_above_sma["Dow Jones"] is None
    assert run.regime == "MISSING_DATA"
    assert run.results[0].signal.kind == "BREAKOUT"
    assert "REGIME_MISSING_DATA" in run.results[0].entry_reasons
    assert not run.results[0].candidate


def test_api_serves_and_archives_the_same_strategy_in_both_flows(tmp_path, monkeypatch):
    from test_api import make_client, unlocked

    from ilovestock.plus import run_plus

    monkeypatch.setattr(
        "ilovestock.api.app.run_plus",
        partial(run_plus, now=datetime.fromisoformat("2026-06-12T18:00:00-04:00")),
    )
    client = unlocked(make_client(tmp_path, plus_provider=FixtureSources()))
    assert client.get("/api/strategies").json()["default_profile"] == "current"
    response = client.post("/api/screen", json={"profile": "improved", "max": 1})
    assert response.status_code == 200, response.text
    screen = response.json()
    assert screen["improved"]["shortlist"] == ["AAA"]
    response = client.post("/api/analyze", json={"profile": "improved", "tickers": ["AAA"]})
    assert response.status_code == 200, response.text
    row = response.json()["improved"]["results"][0]
    assert response.json()["improved"]["sample"] == {}
    assert row["verdict"] == "BUY"
    assert row["sizing"]["stop"] < row["sizing"]["entry"] <= row["sizing"]["max_entry"]
    assert screen["improved"]["results"][0]["verdict"] is None
    assert row["sizing"]["shares"] > 0
    assert row["timing"]["phase"] == "ENTRY"
    assert [c["id"] for c in row["timing"]["criteria"]][0] == "T-01"
    assert len(list((tmp_path / "strategy-runs").glob("*improved*.json"))) == 2
    (saved,) = client.get("/api/history/archived").json()
    assert (saved["ticker"], saved["profile"], saved["outcome"]) == (
        "AAA",
        "improved",
        "Entry candidate",
    )
    (watch_analysis,) = client.get("/api/history/archived", params={"evaluation": True}).json()
    evaluation = watch_analysis["evaluation"]
    assert evaluation["verdict"] == "BUY"
    assert evaluation["tier"] == row["scorecard"]["tier"]
    assert evaluation["score"] == row["scorecard"]["score"]
    assert evaluation["timing_phase"] == "ENTRY"
    assert evaluation["signal"] == "BREAKOUT"
    assert evaluation["entry"] == pytest.approx(52.8045)
    assert evaluation["stop"] == pytest.approx(49.2525)
    assert not (tmp_path / "history.csv").exists()


def test_split_adjustment_preserves_yoy_dilution_basis():
    from ilovestock.plus import split_aligned

    dates = pd.bdate_range("2025-01-03", "2026-06-12")
    splits = pd.Series(0.0, index=dates)
    splits.loc["2025-12-01"] = 4
    q = Quarter(
        date(2025, 6, 30), date(2025, 8, 1), {"eps_diluted": 2.0, "shares_diluted_weighted": 5e6}
    )
    assert split_aligned(q, splits) == {"eps_diluted": 0.5, "shares_diluted_weighted": 20e6}
    revised = Quarter(q.period_end, date(2026, 1, 15), q.values)
    assert split_aligned(revised, splits) == {}  # no known pre- or post-split basis


def test_opening_already_passed_blocks_the_candidate(tmp_path):
    from ilovestock.plus import run_plus

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(
        FixtureSources(), cfg, datetime.fromisoformat("2026-06-15T10:00:00-04:00"), tickers=["AAA"]
    )
    assert not run.results[0].candidate
    assert run.results[0].verdict == "NO-BUY"
    assert "SIGNAL_OPEN_ALREADY_PASSED" in run.results[0].entry_reasons
    assert run.results[0].timing.phase == "EXPIRED"


def test_missing_market_cap_excludes_one_stock_without_blocking_others(tmp_path):
    from ilovestock.plus import run_plus

    class NoShares(FixtureSources):
        def quarters(self, ticker, cutoff):
            quarters = super().quarters(ticker, cutoff)
            if ticker == "BBB":
                del quarters[0].values["shares_outstanding"]
            return quarters

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(
        NoShares(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"), tickers=["AAA", "BBB"]
    )
    assert run.regime == "FULL"
    assert run.liquid_count == 1
    assert any(r.code == "U-04_MISSING_DATA" for r in run.results[1].universe)


@pytest.mark.parametrize(
    ("release", "after_close", "volume_multiple", "status"),
    [
        (date(2026, 6, 11), True, 2.2, "PASS"),
        (date(2026, 6, 12), False, 2.2, "PASS"),
        (date(2026, 6, 12), False, 1.8, "FAIL"),
    ],
)
def test_score_uses_market_reaction_to_earnings_without_eps_estimate(
    tmp_path, release, after_close, volume_multiple, status
):
    from ilovestock.plus import run_plus

    class NewEarnings(FixtureSources):
        def snapshot(self, ticker, as_of, **options):
            meta = super().snapshot(ticker, as_of, **options)
            meta.last_earnings = release
            meta.last_earnings_after_close = after_close
            return meta

        def history(self, ticker):
            daily = super().history(ticker)
            if ticker == "AAA":
                opening = daily["Close"].iloc[-2] * 1.05
                day = daily.index[-1]
                daily.loc[day, ["Open", "High", "Low", "Close"]] = [
                    opening,
                    opening + 0.6,
                    opening - 0.1,
                    opening + 0.5,
                ]
                daily.loc[day, "Volume"] = int(250_000 * volume_multiple)
            return daily

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(
        NewEarnings(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"), tickers=["AAA"]
    )
    row = run.results[0]
    rules = {rule.id: rule for rule in row.scorecard.criteria}
    assert "G-05" not in rules
    if status == "PASS":
        reaction = rules["M-06"]
        assert (reaction.status, reaction.points) == ("PASS", 3)
        assert reaction.values == pytest.approx(
            {"opening_gap_pct": 5, "volume_multiple": volume_multiple}
        )
    else:  # a bonus: a missed reaction scores like a stock with no recent report
        assert "M-06" not in rules
    assert (row.signal is not None and row.signal.kind == "POST_EARNINGS") == (status == "PASS")


def test_fx_can_be_newer_than_previous_equity_session():
    from ilovestock.plus import _fx

    rates = pd.DataFrame({"Close": [1.1]}, index=pd.DatetimeIndex(["2026-06-19"]))
    assert _fx(SimpleNamespace(history=lambda _: rates), date(2026, 6, 22)) == 1.1


def test_negative_ebit_falls_back_to_sales_for_valuation_rank(tmp_path):
    from ilovestock.plus import run_plus

    class NegativeOperatingIncome(FixtureSources):
        def quarters(self, ticker, cutoff):
            quarters = super().quarters(ticker, cutoff)
            for q in quarters:
                if ticker == "AAA":
                    q.values["operating_income"] = -1e6
            return quarters

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(
        NegativeOperatingIncome(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00")
    )
    row = next(r for r in run.results if r.ticker == "AAA")
    valuation = next(r for r in row.scorecard.criteria if r.id == "V-01")
    assert valuation.values == {"valuation_percentile": 0.75}


def test_earnings_blackout_stops_a_valid_setup(tmp_path):
    from ilovestock.plus import run_plus

    class BeforeEarnings(FixtureSources):
        def snapshot(self, ticker, as_of, **options):
            meta = super().snapshot(ticker, as_of, **options)
            meta.next_earnings = as_of + timedelta(days=3)
            return meta

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(
        BeforeEarnings(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"), tickers=["AAA"]
    )
    row = next(r for r in run.results if r.ticker == "AAA")
    assert row.signal.kind == "BREAKOUT"
    assert not row.candidate
    assert "EARNINGS_BLACKOUT" in row.entry_reasons


def test_signal_does_not_use_a_snapshot_after_its_close(tmp_path):
    from ilovestock.plus import run_plus

    class AfterClose(FixtureSources):
        def snapshot(self, ticker, as_of, **options):
            meta = super().snapshot(ticker, as_of, **options)
            meta.observed_at = datetime.fromisoformat("2026-06-15T08:30:00-04:00")
            return meta

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(AfterClose(), cfg, datetime.fromisoformat("2026-06-15T09:00:00-04:00"))
    assert run.as_of == date(2026, 6, 12)
    assert run.results[0].snapshot_observed_at is None
    assert not run.results[0].candidate
    assert any(r.code == "U-01_MISSING_DATA" for r in run.results[0].universe)


@pytest.mark.parametrize("run_time", ["2026-06-12 18:00", "2026-06-15 08:00"])
def test_yahoo_mode_scores_the_latest_session_with_a_fresh_snapshot(
    tmp_path, monkeypatch, run_time
):
    from ilovestock.plus import run_plus
    from ilovestock.providers.plus import PlusSources

    now = pd.Timestamp(run_time, tz="America/New_York")

    class Ticker:
        info = {
            "quoteType": "EQUITY",
            "exchange": "NMS",
            "sector": "Industrials",
            "industry": "Equipment",
            "marketCap": 1e9,
            "financialCurrency": "USD",
            "returnOnEquity": 0.25,
            "enterpriseToRevenue": 2,
            "totalDebt": 100e6,
            "totalCash": 120e6,
            "ebitda": 50e6,
            "operatingCashflow": 80e6,
            "freeCashflow": 60e6,
            "heldPercentInsiders": 0.1,
            "heldPercentInstitutions": 0.6,
        }
        calendar = {"Earnings Date": [date(2026, 7, 27)]}
        # Row names as in the recorded tests/fixtures/HZO_income.csv.
        quarterly_income_stmt = pd.DataFrame(
            {"2026-03-31": [125e6, 1.2, 20.2e6], "2025-03-31": [100e6, 0.9, 20e6]},
            index=["Total Revenue", "Diluted EPS", "Diluted Average Shares"],
        )
        _analysis = SimpleNamespace(
            _earnings_trend=[
                {
                    "period": period,
                    "endDate": f"{year}-12-31",
                    "epsTrend": {"current": {"raw": 5}, "60daysAgo": {"raw": 4}},
                }
                for period, year in (("0y", 2026), ("+1y", 2027))
            ]
        )

        def get_earnings_estimate(self):
            return pd.DataFrame({"avg": [5, 6], "numberOfAnalysts": [5, 5]}, index=["0y", "+1y"])

        def get_earnings_dates(self, **_):
            return pd.DataFrame()

    def unexpected(*_args, **_kwargs):
        pytest.fail("Yahoo mode tried to fetch filings or a Finviz quote")

    monkeypatch.setattr("ilovestock.providers.plus._now", lambda: now)
    monkeypatch.setattr("ilovestock.providers.plus.yf.Ticker", lambda _: Ticker())
    monkeypatch.setattr("ilovestock.providers.plus.EdgarProvider", unexpected)
    monkeypatch.setattr("ilovestock.providers.plus.finviz.get_stock", unexpected)
    source = PlusSources("", tmp_path)
    fixtures = FixtureSources()
    monkeypatch.setattr(source, "sample", fixtures.sample)
    monkeypatch.setattr(source, "history", fixtures.history)
    cfg = load_strategies(tmp_path / "strategies.toml").improved

    run = run_plus(source, cfg, now.to_pydatetime(), tickers=["AAA"])
    row = run.results[0]
    assert run.as_of == fixtures.as_of
    assert run.coverage_errors == []
    assert row.snapshot_observed_at == now
    assert {rule.code: rule.status for rule in row.universe}["U-01"] == "PASS"
    assert all(rule.status in ("PASS", "NOT_APPLICABLE") for rule in row.universe)
    assert row.market_cap == 1e9
    assert (row.knockouts[-1].code, row.knockouts[-1].status) == ("KO-03", "PASS")
    rules = {rule.id: rule.status for rule in row.scorecard.criteria}
    assert (rules["G-01"], rules["G-02"], rules["Q-06"]) == ("PASS",) * 3
    assert row.scorecard.tier in ("PRIMARY", "SECONDARY")
    assert row.signal.kind == "BREAKOUT"


def test_rule_missing_for_most_stocks_is_reported_as_a_data_gap():
    # 2026-12-12: Yahoo dropped the share rows, KO-03 was missing for all 132 stocks and the
    # screen came back empty with no warning.
    from ilovestock.plus import MIN_GAP_STOCKS, DataGap, PlusResult, data_gaps
    from ilovestock.plus_score import Check, CriterionStatus

    ok = Check("KO-01", CriterionStatus.PASS, "")
    gone = Check("KO-03_MISSING_DATA", CriterionStatus.MISSING, "")
    kept = Check("KO-03", CriterionStatus.PASS, "")

    def rows(missing, total):
        return [
            PlusResult(f"T{i}", knockouts=[ok, gone if i < missing else kept]) for i in range(total)
        ]

    assert data_gaps(rows(132, 132)) == [DataGap("KO-03", 132, 132)]
    assert data_gaps(rows(66, 132)) == []  # half is a mix of stocks, not an outage
    assert data_gaps(rows(MIN_GAP_STOCKS - 1, MIN_GAP_STOCKS - 1)) == []
    assert data_gaps([PlusResult("ERR", error="down")] * 10) == []


@pytest.mark.parametrize("min_peers, expected", [(2, "MISSING_DATA"), (3, "PASS")])
def test_unclassified_stock_uses_market_rank_only_if_sector_cannot_change_peers(
    tmp_path, min_peers, expected
):
    from ilovestock.plus import run_plus

    class NoSector(FixtureSources):
        def snapshot(self, ticker, as_of, **options):
            meta = super().snapshot(ticker, as_of, **options)
            if ticker == "AAA":
                meta.sector = None
            return meta

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    cfg["scoring"]["sector_min_members"] = min_peers
    run = run_plus(NoSector(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"))
    row = next(r for r in run.results if r.ticker == "AAA")
    valuation = next(r for r in row.scorecard.criteria if r.id == "V-01")
    assert valuation.status == expected


def test_close_above_chase_limit_keeps_next_open_pending(tmp_path, monkeypatch):
    from ilovestock import plus
    from ilovestock.plus_signals import Signal

    monkeypatch.setattr(
        plus,
        "entry_signal",
        lambda daily, *_: Signal("RESTART", 47.8, "donchian", 47, 47.8, daily.index[-1].date()),
    )
    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = plus.run_plus(
        FixtureSources(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"), tickers=["AAA"]
    )
    row = next(r for r in run.results if r.ticker == "AAA")
    assert row.price > row.sizing.max_entry
    assert "SKIPPED_CHASE" not in row.entry_reasons
    assert row.candidate and row.sizing.entry == row.sizing.max_entry


NOW = datetime.fromisoformat("2026-06-12T18:00:00-04:00")


class YahooSources(FixtureSources):
    use_sec = False
    financials = {
        "market_cap": 2e9,
        "revenue_latest": 130e6,
        "revenue_year_ago": 100e6,
        "roe": 0.2,
        "ev_sales": 3,
        "cash": 5e8,
        "debt": 1e8,
        "ebitda": 2e8,
        "cfo": 1.5e8,
        "fcf": 1e8,
        "eps_latest": 1.2,
        "eps_year_ago": 0.9,
        "shares_latest": 101e6,
        "shares_year_ago": 100e6,
    }

    def snapshot(self, ticker, as_of, **options):
        meta = super().snapshot(ticker, as_of, **options)
        meta.yahoo_financials = dict(self.financials)
        meta.quarter_end, meta.year_ago_quarter_end = date(2026, 3, 31), date(2025, 3, 31)
        return meta

    def quarters(self, ticker, cutoff):
        pytest.fail("Yahoo mode read SEC quarters")

    def diluted_shares(self, ticker, cutoff, period_end):
        return None


def test_yahoo_mode_checks_eps_growth_and_dilution(tmp_path):
    from ilovestock.plus import run_plus

    class NoFallbackNeeded(YahooSources):
        def diluted_shares(self, *_):
            pytest.fail("Yahoo supplied a comparable diluted share pair")

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    row = run_plus(NoFallbackNeeded(), cfg, NOW, tickers=["AAA"]).results[0]
    rules = {rule.id: rule for rule in row.scorecard.criteria}
    assert rules["G-02"].values == {"eps_growth_latest": pytest.approx(1 / 3)}
    assert (rules["G-02"].status, rules["Q-06"].status) == ("PASS", "PASS")
    assert (row.knockouts[-1].code, row.knockouts[-1].status) == ("KO-03", "PASS")


class YahooOutage(YahooSources):
    """Yahoo's quarterly statement without EPS and share rows, as on 2026-12-12."""

    financials = {
        k: v for k, v in YahooSources.financials.items() if not k.startswith(("eps_", "shares_"))
    }
    quarter_end = date(2026, 3, 31)

    def snapshot(self, ticker, as_of, **options):
        meta = super().snapshot(ticker, as_of, **options)
        if self.quarter_end is None:  # no statement at all
            meta.quarter_end = meta.year_ago_quarter_end = None
            meta.yahoo_financials = {
                k: v for k, v in meta.yahoo_financials.items() if not k.startswith("revenue_")
            }
        else:
            year_ago = self.quarter_end.replace(year=self.quarter_end.year - 1)
            meta.quarter_end, meta.year_ago_quarter_end = self.quarter_end, year_ago
        return meta

    def quarters(self, ticker, cutoff):
        return FixtureSources.quarters(self, ticker, cutoff)


@pytest.mark.parametrize(
    ("quarter_end", "filled"),
    [
        (date(2026, 3, 31), ["G-02", "Q-06"]),  # same quarter: only what Yahoo lacks
        (date(2025, 12, 31), ["G-01", "G-02", "Q-06"]),  # Yahoo a quarter behind EDGAR
        (None, ["G-01", "G-02", "Q-06"]),
    ],
)
def test_auto_mode_fills_missing_yahoo_values_from_sec(tmp_path, quarter_end, filled):
    from ilovestock.plus import run_plus

    class Outage(YahooOutage):
        pass

    Outage.quarter_end = quarter_end
    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(Outage(), cfg, NOW, tickers=["AAA"], fill_from_sec=True)
    row = run.results[0]
    rules = {rule.id: rule for rule in row.scorecard.criteria}
    assert run.fundamentals_source == "auto"
    assert (row.sec_rules, row.sec_quarter) == (filled, date(2026, 3, 31))
    # EDGAR fixture: EPS 2.0 against 1.2, revenue 185M against 133M; Yahoo revenue 130M/100M
    assert rules["G-02"].values == {"eps_growth_latest": pytest.approx(2 / 1.2 - 1)}
    sales = 0.3 if quarter_end == date(2026, 3, 31) else 185 / 133 - 1
    assert rules["G-01"].values == {"sales_growth_latest": pytest.approx(sales)}
    assert {rules[r].status for r in ("G-01", "G-02", "Q-06")} == {"PASS"}
    assert (row.knockouts[-1].code, row.knockouts[-1].status) == ("KO-03", "PASS")


@pytest.mark.parametrize("problem", ["filed_on_session", "edgar_down"])
def test_auto_mode_fills_nothing_without_a_usable_sec_quarter(tmp_path, problem):
    from ilovestock.plus import run_plus
    from ilovestock.providers.base import DataError

    class Unusable(YahooOutage):
        def quarters(self, ticker, cutoff):
            if problem == "edgar_down":
                raise DataError("SEC EDGAR request failed")
            latest, *older = super().quarters(ticker, cutoff)
            # Filed on the session itself: the latest quarter EDGAR may use is Yahoo's previous one.
            return [replace(latest, available_date=cutoff), *older]

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    row = run_plus(Unusable(), cfg, NOW, tickers=["AAA"], fill_from_sec=True).results[0]
    assert row.error is None and row.sec_rules == []
    assert row.knockouts[-1].code == "KO-03_MISSING_DATA"


@pytest.mark.parametrize(
    ("latest", "prior", "precision", "status"),
    [
        (110e6, 100e6, 0, "PASS"),
        (115e6, 100e6, 0, "FAIL"),
        (101e6, None, 0, "MISSING_DATA"),
        (110e6, 100e6, 100_000, "MISSING_DATA"),
    ],
)
def test_sec_diluted_shares_fill_only_the_yahoo_knockout(
    tmp_path, latest, prior, precision, status
):
    from ilovestock.plus import run_plus
    from ilovestock.providers.edgar import DilutedShares

    class MixedSources(YahooSources):
        def history(self, ticker):
            daily = super().history(ticker)
            if ticker == "AAA":
                daily.loc[daily.index[-30], "Stock Splits"] = 2.0
            return daily

        def diluted_shares(self, ticker, cutoff, period_end):
            assert (ticker, cutoff, period_end) == ("AAA", self.as_of, date(2026, 3, 31))
            return DilutedShares(
                period_end,
                latest,
                "https://www.sec.gov/filing",
                date(2025, 3, 31) if prior else None,
                prior,
                precision,
            )

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(MixedSources(), cfg, NOW, tickers=["AAA"])
    row = run.results[0]
    assert run.fundamentals_source == "yahoo"
    assert row.knockouts[-1].status == status
    assert row.sec_dilution.shares == latest
    if status == "PASS":
        rules = {rule.id: rule.status for rule in row.scorecard.criteria}
        assert rules["Q-06"] == rules["G-02"] == "MISSING_DATA"
        assert row.knockouts[-1].value == pytest.approx(0.10)
    else:
        assert row.scorecard is None


@pytest.mark.parametrize(
    ("split", "shares", "code", "status"),
    [(True, 101e6, "KO-03_MISSING_DATA", "MISSING_DATA"), (False, 115e6, "KO-03", "FAIL")],
)
def test_yahoo_dilution_knockout_needs_split_free_shares(tmp_path, split, shares, code, status):
    from ilovestock.plus import run_plus

    class Diluted(YahooSources):
        financials = {**YahooSources.financials, "shares_latest": shares}

        def history(self, ticker):
            daily = super().history(ticker)
            if split and ticker == "AAA":
                daily.loc[daily.index[-30], "Stock Splits"] = 2.0
            return daily

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    row = run_plus(Diluted(), cfg, NOW, tickers=["AAA"]).results[0]
    assert (row.knockouts[-1].code, row.knockouts[-1].status) == (code, status)
    assert row.scorecard is None


def test_falling_sp500_is_risk_off_even_without_the_other_indexes(tmp_path):
    from ilovestock.plus import run_plus

    class Falling(FixtureSources):
        def history(self, ticker):
            daily = super().history(ticker)
            if ticker == "^GSPC":
                daily["Close"] = daily["Close"].iloc[::-1].to_numpy()
            return daily.iloc[:-1] if ticker == "^DJI" else daily

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(Falling(), cfg, NOW, tickers=["AAA"])
    assert run.indexes_above_sma["Dow Jones"] is None
    assert run.regime == "RISK_OFF"


def test_blocked_setup_is_not_shown_as_an_entry(tmp_path):
    from ilovestock.plus import run_plus

    class StaleCalendar(FixtureSources):
        def snapshot(self, ticker, as_of, **options):
            meta = super().snapshot(ticker, as_of, **options)
            meta.next_earnings, meta.last_earnings = None, as_of - timedelta(days=130)
            return meta

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    row = run_plus(StaleCalendar(), cfg, NOW, tickers=["AAA"]).results[0]
    assert row.signal.kind == "BREAKOUT"
    assert "EARNINGS_DATE_STALE" in row.entry_reasons and not row.candidate
    assert row.timing.phase == "BLOCKED"


@pytest.mark.parametrize(
    ("period_end", "scored"), [(date(2026, 3, 31), True), (date(2025, 12, 31), False)]
)
def test_earnings_reaction_waits_until_the_score_has_the_reported_quarter(
    tmp_path, period_end, scored
):
    from ilovestock.plus import _reaction, _Stock

    daily = FixtureSources().history("AAA")
    opening = daily["Close"].iloc[-2] * 1.05
    daily.loc[daily.index[-1], ["Open", "High", "Low", "Close", "Volume"]] = [
        opening,
        opening + 0.6,
        opening - 0.1,
        opening + 0.5,
        550_000,
    ]
    meta = SimpleNamespace(last_earnings=date(2026, 6, 11), last_earnings_after_close=True)
    stock = _Stock(None, daily, {}, meta, True, period_end)
    cfg = load_strategies(tmp_path / "strategies.toml").improved
    reaction = _reaction(stock, cfg)
    assert (reaction is not None and reaction.signal is not None) == scored


def test_screen_tie_break_ranks_roic_then_margin_change_with_roe_as_fallback():
    from types import SimpleNamespace

    from ilovestock.plus import _tie_break

    def stock(ticker, **metrics):
        return SimpleNamespace(row=SimpleNamespace(ticker=ticker), metrics=metrics)

    quality = _tie_break(
        [
            stock("A", roe=0.10),  # Yahoo: ROE only
            stock("B", roe=0.30),
            stock("C", roic=0.20, operating_margin_change=0.05, roe=0.01),
            stock("D", roic="NOT_APPLICABLE"),
        ]
    )
    assert quality["C"] > quality["B"] > quality["A"] > quality["D"]


class _LateQuote(FixtureSources):
    def snapshot(self, ticker, as_of, **options):
        meta = super().snapshot(ticker, as_of, **options)
        meta.observed_at = datetime.fromisoformat("2026-06-15T08:30:00-04:00")
        return meta


def test_live_sec_run_scores_the_latest_session_with_a_later_quote_but_blocks_entries(
    tmp_path, monkeypatch
):
    import ilovestock.plus as plus

    monday = datetime.fromisoformat("2026-06-15T09:00:00-04:00")
    monkeypatch.setattr(plus, "market_now", lambda: monday)
    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = plus.run_plus(_LateQuote(), cfg, tickers=["AAA"])
    [row] = run.results
    assert run.as_of == date(2026, 6, 12)
    assert row.snapshot_observed_at == datetime.fromisoformat("2026-06-15T08:30:00-04:00")
    assert row.scorecard is not None and row.scorecard.criteria
    assert "QUOTE_OBSERVED_AFTER_CLOSE" in row.entry_reasons
    assert not row.candidate
    assert row.timing is None or row.timing.phase != "ENTRY"


@pytest.mark.parametrize(
    "options",
    [{}, {"tickers": ["AAA"], "now": datetime.fromisoformat("2026-06-15T09:00:00-04:00")}],
    ids=["live-screen", "historical-analysis"],
)
def test_screens_and_dated_runs_never_use_a_quote_after_the_close(tmp_path, monkeypatch, options):
    import ilovestock.plus as plus

    monkeypatch.setattr(
        plus, "market_now", lambda: datetime.fromisoformat("2026-06-15T09:00:00-04:00")
    )
    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = plus.run_plus(_LateQuote(), cfg, **options)
    assert run.results
    assert all(row.snapshot_observed_at is None for row in run.results)
    assert all("QUOTE_OBSERVED_AFTER_CLOSE" not in row.entry_reasons for row in run.results)
