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
            eps_beat=True,
            revenue_beat=True,
            insider_net_buy=None,
            report_period_end=date(2026, 3, 31),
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


def test_analysis_and_scan_share_scoring_and_signal(tmp_path):
    from ilovestock.plus import run_plus

    settings = load_strategies(tmp_path / "strategies.toml")
    now = datetime.fromisoformat("2026-06-12T18:00:00-04:00")
    source = FixtureSources()
    scan = run_plus(source, settings.improved, now, max_results=1)
    analysis = run_plus(source, settings.improved, now, tickers=["AAA"])
    row = analysis.results[0]
    assert scan.shortlist == ["AAA"]
    assert row.scorecard == scan.results[0].scorecard
    assert row.signal == scan.results[0].signal
    assert row.signal.kind == "BREAKOUT"
    assert row.candidate and row.sizing.shares > 0
    assert row.bars
    assert scan.regime == "FULL"
    assert scan.liquid_count == 2  # knockout losers still count for breadth
    assert scan.results[1].knockouts[-1].status == "FAIL"


def test_unknown_constituent_blocks_full_breadth(tmp_path):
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
    assert scan.breadth is None
    assert scan.regime == "MISSING_DATA"
    assert not scan.results[0].candidate
    assert scan.coverage_errors[0].startswith("BBB")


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
    assert row["scorecard"] == screen["improved"]["results"][0]["scorecard"]
    assert row["sizing"]["shares"] > 0
    assert len(list((tmp_path / "strategy-runs").glob("*improved*.json"))) == 2
    (saved,) = client.get("/api/history/archived").json()
    assert (saved["ticker"], saved["profile"], saved["outcome"]) == (
        "AAA",
        "improved",
        "Entry candidate",
    )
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
    run = run_plus(FixtureSources(), cfg, datetime.fromisoformat("2026-06-15T10:00:00-04:00"))
    assert not run.results[0].candidate
    assert "SIGNAL_OPEN_ALREADY_PASSED" in run.results[0].entry_reasons


def test_missing_market_cap_excludes_one_stock_without_blocking_others(tmp_path):
    from ilovestock.plus import run_plus

    class NoShares(FixtureSources):
        def quarters(self, ticker, cutoff):
            quarters = super().quarters(ticker, cutoff)
            if ticker == "BBB":
                del quarters[0].values["shares_outstanding"]
            return quarters

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(NoShares(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"))
    assert run.regime == "FULL"
    assert run.liquid_count == 1
    assert any(r.code == "U-04_MISSING_DATA" for r in run.results[1].universe)


def test_earnings_surprise_from_an_unfiled_quarter_is_missing(tmp_path):
    from ilovestock.plus import run_plus

    class NewEarnings(FixtureSources):
        def snapshot(self, ticker, as_of, **options):
            meta = super().snapshot(ticker, as_of, **options)
            meta.report_period_end = date(2026, 6, 30)
            return meta

    cfg = load_strategies(tmp_path / "strategies.toml").improved
    run = run_plus(NewEarnings(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"))
    rule = next(r for r in run.results[0].scorecard.criteria if r.id == "G-05")
    assert rule.status == "MISSING_DATA"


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
    run = run_plus(BeforeEarnings(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"))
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
    run = plus.run_plus(FixtureSources(), cfg, datetime.fromisoformat("2026-06-12T18:00:00-04:00"))
    row = next(r for r in run.results if r.ticker == "AAA")
    assert row.price > row.sizing.max_entry
    assert "SKIPPED_CHASE" not in row.entry_reasons
    assert row.candidate and row.sizing.entry == row.sizing.max_entry
