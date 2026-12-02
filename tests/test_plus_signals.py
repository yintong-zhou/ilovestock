"""Offline tests for 3Q+ closing signals and indicative entry sizing."""

import json
from dataclasses import asdict
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from ilovestock.plus_signals import (
    Signal,
    detect_base,
    entry_signal,
    entry_timing,
    momentum,
    post_earnings_reaction,
    regime,
    trade_size,
)


@pytest.fixture
def cfg():
    return {
        "universe": {"adv_days": 50, "max_position_pct_of_adv": 0.01},
        "regime": {"index_sma_days": 200, "breadth_threshold": 0.5},
        "technical": {
            "atr_days": 14,
            "trend_short_days": 50,
            "trend_long_days": 200,
            "trend_slope_days": 21,
            "rs_skip_days": 21,
            "rs_lookback_days": 252,
            "sector_return_days": 126,
            "near_high_days": 252,
            "near_high_fraction": 0.75,
            "rs_line_sma_weeks": 52,
            "adx_period": 18,
            "volume_avg_days": 50,
            "breakout_volume_multiple": 1.5,
            "max_chase_pct": 0.05,
            "pivot_fallback": "donchian_10w",
            "donchian_entry_weeks": 10,
            "base": {
                "atr_days": 10,
                "prior_advance_min_pct": 0.3,
                "prior_advance_max_days": 65,
                "prior_advance_volume_multiple": 1.2,
                "max_lookback_days": 65,
                "type1": {"max_retracement": 0.5, "min_days": 20, "max_days": 65},
                "type2": {"max_retracement": 0.38, "min_days": 5, "max_days": 21},
            },
            "pullback": {"window_days": 10, "zone_above_pivot": 0.03, "zone_below_pivot": 0.03},
            "post_earnings": {"max_days_after": 3, "min_gap_pct": 0.04, "volume_multiple": 2.0},
        },
        "risk": {
            "equity_eur": 20_000,
            "risk_per_trade": 0.0075,
            "max_weight": 0.1,
            "max_gap_loss": 0.025,
            "gap_assumption_default": 0.25,
            "gap_assumption_high_risk": 0.4,
            "high_risk_atr_pct": 0.06,
            "high_risk_industries": ["BIOTECHNOLOGY"],
            "high_risk_max_market_cap": 300_000_000,
            "stop": {"buffer_pct": 0.005, "min_atr_multiple": 1.0, "max_distance_pct": 0.15},
        },
    }


def bars(close, volume=100, width=0.5):
    close = np.asarray(close, dtype=float)
    return pd.DataFrame(
        {
            "Open": close,
            "High": close + width,
            "Low": close - width,
            "Close": close,
            "Volume": volume,
        },
        index=pd.bdate_range("2024-01-01", periods=len(close)),
        dtype=float,
    )


@pytest.mark.parametrize(
    ("last", "breadth", "expected"),
    [
        (101, 0.62, "FULL"),
        (101, 0.45, "HALF"),
        (99, 0.70, "RISK_OFF"),
        (101, 0.5, "HALF"),
        (100, None, "HALF"),
        (101, None, "MISSING_DATA"),
        (99, None, "RISK_OFF"),
    ],
)
def test_regime_uses_breadth_only_when_index_above_sma(cfg, last, breadth, expected):
    assert regime(pd.Series([100] * 199 + [last]), breadth, cfg) == expected


def test_momentum_aligns_expected_sessions_and_ignores_todays_volume_for_adv(cfg):
    daily = bars(np.arange(100, 400), width=1.5)
    daily.iloc[-1, daily.columns.get_loc("Volume")] = 100_000
    benchmark = pd.Series(100.0, index=daily.index)
    result = momentum(daily, benchmark, cfg)
    assert result["adv_value"] == pytest.approx(37350)
    assert result["atr"] == pytest.approx(3)
    assert result["rs_12_1"] == pytest.approx(378 / 147 - 1)
    assert result["sector_return"] == pytest.approx(399 / 273 - 1)
    assert result["trend_template"] is True
    assert result["near_high"] is True
    assert result["above_sma200"] is True
    assert result["rs_line_ok"] is True
    assert result["adx_ok"] is False
    missing_anchor = benchmark.drop(benchmark.index[-253])
    assert momentum(daily, missing_anchor, cfg)["rs_12_1"] is None
    missing_stock_day = daily.drop(daily.index[-253])
    assert momentum(missing_stock_day, benchmark, cfg)["rs_12_1"] is None


def test_incomplete_windows_are_missing(cfg):
    daily = bars([30, 31])
    assert all(value is None for value in momentum(daily, daily["Close"], cfg).values())
    assert regime(daily["Close"], 0.7, cfg) == "MISSING_DATA"


def test_weekly_relative_strength_includes_thursday_when_friday_is_closed(cfg):
    cfg["technical"]["rs_line_sma_weeks"] = 2
    daily = bars([100] * 8 + [130])
    daily.index = pd.bdate_range("2026-03-23", "2026-04-02")
    benchmark = pd.Series(100.0, index=daily.index)
    assert momentum(daily, benchmark, cfg)["rs_line_ok"] is True


def test_contraction_and_type_one_breakout(cfg):
    daily = bars([21] * 50 + list(np.linspace(20.1, 39.9, 40)) + [38] * 39 + [40.5])
    daily.loc[daily.index[50:90], "Volume"] = 150
    daily.loc[daily.index[50], "Low"] = 20
    daily.loc[daily.index[51], "Low"] = 20.25
    daily.loc[daily.index[89], "High"] = 40
    daily.loc[daily.index[88], "High"] = 39.7
    daily.loc[daily.index[90:103], "Low"] = 31
    daily.loc[daily.index[90:103], "High"] = 39
    daily.loc[daily.index[103:-1], "Volume"] = 75
    daily.loc[daily.index[-1], "Volume"] = 200
    setup = detect_base(daily, cfg)
    assert setup is not None
    assert setup.type == 1
    assert setup.retracement == pytest.approx(0.45)
    assert setup.pivot == 40
    signal = entry_signal(daily, cfg)
    assert signal is not None
    assert (signal.kind, signal.pivot_source, signal.base_type) == ("BREAKOUT", "base", 1)
    assert signal.reference_low == 37.5
    assert signal.base_start == daily.index[89].date()
    assert signal.base_end == daily.index[-2].date()
    constant_volume = daily.assign(Volume=100)
    assert detect_base(constant_volume, cfg) is None


def test_fallback_uses_weekly_bands_before_the_signal_week(cfg):
    daily = bars([40] * 52 + [41], [100] * 52 + [150], width=0.5)
    daily.loc[daily.index[-2], "High"] = 44
    signal = entry_signal(daily, cfg)
    assert signal is not None and signal.kind == "BREAKOUT"
    assert (signal.pivot_source, signal.pivot, signal.reference_low) == ("donchian", 40.5, 39.5)
    daily.iloc[-1, daily.columns.get_loc("Close")] = 43
    daily.iloc[-1, daily.columns.get_loc("High")] = 43.5
    assert entry_signal(daily, cfg) is None


def test_low_volume_retest_and_restart_share_the_original_pivot(cfg):
    daily = bars([40] * 55 + [41, 40.5, 42], [100] * 55 + [150, 70, 105], width=0.5)
    pullback = entry_signal(daily.iloc[:-1], cfg)
    restart = entry_signal(daily, cfg)
    assert pullback is not None and pullback.kind == "PULLBACK"
    assert restart is not None and restart.kind == "RESTART"
    assert restart.reference_low == pullback.reference_low == 40
    assert restart.pivot == pullback.pivot == 40.5


def test_pullback_outside_the_window_is_ignored(cfg):
    cfg["technical"]["pullback"]["window_days"] = 1
    daily = bars([40] * 55 + [41, 39, 40.5], [100] * 55 + [150, 70, 70])
    assert entry_signal(daily, cfg) is None


def test_post_earnings_requires_gap_volume_upper_half_and_intact_reaction_low(cfg):
    daily = bars([40] * 55 + [42, 42], [100] * 55 + [200, 80])
    daily.iloc[-1, daily.columns.get_loc("Low")] = 41.6
    reaction = daily.index[-2].date()
    signal = entry_signal(daily, cfg, post_earnings_reaction(daily, cfg, reaction))
    assert signal is not None and signal.kind == "POST_EARNINGS"
    assert (signal.reference_low, signal.chase_reference) == (41.5, 42)
    daily.iloc[-1, daily.columns.get_loc("Low")] = 41
    disrupted = entry_signal(daily, cfg, post_earnings_reaction(daily, cfg, reaction))
    assert disrupted is None or disrupted.kind != "POST_EARNINGS"
    assert post_earnings_reaction(daily, cfg, reaction + timedelta(days=10)) is None


@pytest.mark.parametrize(("field", "value"), [("Open", 41), ("Volume", 199), ("Close", 41.9)])
def test_post_earnings_rejects_reaction_missing_a_required_confirmation(cfg, field, value):
    daily = bars([40] * 55 + [42], [100] * 55 + [200])
    reaction = daily.index[-1]
    daily.loc[reaction, field] = value
    signal = entry_signal(daily, cfg, post_earnings_reaction(daily, cfg, reaction.date()))
    assert signal is None or signal.kind != "POST_EARNINGS"


@pytest.mark.parametrize(
    ("reference_low", "atr", "expected_stop", "shares", "binding", "reason"),
    [
        (45 / 0.995, 2, 45, 30, "risk", None),
        (49 / 0.995, 0.5, 49, 40, "weight", None),
        (49.5, 2, 48, 40, "weight", None),
        (40 / 0.995, 2, 40, 0, None, "STOP_TOO_WIDE"),
        (45 / 0.995, 4, 45, 25, "gap", None),
    ],
)
def test_sizing_uses_reference_buffer_atr_and_position_caps(
    cfg,
    reference_low,
    atr,
    expected_stop,
    shares,
    binding,
    reason,
):
    signal = Signal(
        kind="BREAKOUT",
        pivot=50,
        pivot_source="base",
        reference_low=reference_low,
        chase_reference=50,
        signal_date=pd.Timestamp("2025-01-03").date(),
    )
    sizing = trade_size(signal, 50, atr, 10_000_000, 1_000_000_000, "Software", 1, cfg)
    assert sizing.stop == pytest.approx(expected_stop)
    assert sizing.shares == shares
    assert sizing.binding_constraint == binding
    assert sizing.reason == reason
    assert sizing.risk_eur == pytest.approx(shares * (50 - expected_stop))


def test_sizing_converts_to_eur_and_rejects_chased_open(cfg):
    signal = Signal(
        kind="POST_EARNINGS",
        pivot=49,
        pivot_source="earnings",
        reference_low=45 / 0.995,
        chase_reference=50,
        signal_date=pd.Timestamp("2025-01-03").date(),
    )
    size = trade_size(signal, 50, 2, 10_000_000, 1_000_000_000, "Software", 2, cfg)
    assert (size.shares, size.value_eur, size.risk_eur) == (60, 1500, 150)
    chased = trade_size(signal, 53, 2, 10_000_000, 1_000_000_000, "Software", 2, cfg)
    assert chased.max_entry == 52.5
    assert (chased.reason, chased.shares) == ("SKIPPED_CHASE", 0)
    missing = trade_size(signal, 50, 2, 10_000_000, 1_000_000_000, "Software", None, cfg)
    assert missing.reason == "MISSING_DATA"
    invalid = trade_size(signal, float("nan"), 2, 10_000_000, 1_000_000_000, "Software", 1, cfg)
    assert invalid.entry is None
    json.dumps(asdict(invalid), allow_nan=False)


def test_sizing_respects_liquidity_and_biotech_gap(cfg):
    signal = Signal(
        kind="BREAKOUT",
        pivot=50,
        pivot_source="base",
        reference_low=45 / 0.995,
        chase_reference=50,
        signal_date=pd.Timestamp("2025-01-03").date(),
    )
    liquid = trade_size(signal, 50, 2, 10_000_000, 1_000_000_000, "Biotechnology", 1, cfg)
    assert (liquid.shares, liquid.binding_constraint) == (25, "gap")
    thin = trade_size(signal, 50, 2, 20_000, 1_000_000_000, "Biotechnology", 1, cfg)
    assert (thin.shares, thin.binding_constraint) == (4, "liquidity")


STRONG = {"trend_template": True, "above_sma200": True, "rs_line_ok": True}


@pytest.mark.parametrize(
    ("last", "volume", "metrics", "earnings", "phase", "pivot_points"),
    [
        (41, 150, STRONG, None, "ENTRY", 25),
        (43, 150, STRONG, None, "EXTENDED", 0),
        (40, 100, STRONG, None, "WATCH", 15),
        (36, 100, STRONG, None, "EARLY", 0),
        (41, 150, {**STRONG, "above_sma200": False}, None, "AVOID", 25),
        (41, 150, STRONG, "EARNINGS_BLACKOUT", "WAIT_EARNINGS", 25),
    ],
)
def test_entry_timing_phases(cfg, last, volume, metrics, earnings, phase, pivot_points):
    daily = bars([40] * 52 + [last], [100] * 52 + [volume])
    timing = entry_timing(daily, metrics, cfg, "FULL", earnings, entry_signal(daily, cfg))
    by_id = {c.id: c for c in timing.criteria}
    assert timing.phase == phase
    assert by_id["T-04"].points == pivot_points
    assert by_id["T-04"].values["pivot"] == 40.5
    assert sum(c.max for c in timing.criteria) == 100
    if phase == "ENTRY":
        assert timing.score == 100 and timing.missing_points == 0


def test_entry_timing_marks_missing_inputs_as_missing_never_pass(cfg):
    daily = bars([40] * 52 + [41], [100] * 52 + [150])
    signal = entry_signal(daily, cfg)
    timing = entry_timing(daily, {}, cfg, "FULL", "EARNINGS_CALENDAR_MISSING_DATA", signal)
    statuses = {c.id: c.status for c in timing.criteria}
    assert timing.phase == "MISSING_DATA"
    assert timing.missing_points == 45
    assert {statuses[r] for r in ("T-02", "T-03", "T-06")} == {"MISSING_DATA"}
    short = bars([40, 41])
    empty = entry_timing(short, STRONG, cfg, "MISSING_DATA", None, None)
    assert empty.phase == "MISSING_DATA"
    assert {c.status for c in empty.criteria if c.id in ("T-01", "T-04", "T-05")} == {
        "MISSING_DATA"
    }
