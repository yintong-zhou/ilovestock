"""Course baseline, with the original YoY selection and weekly confirmations."""

from dataclasses import replace
from datetime import date

import pandas as pd

from ilovestock import indicators as ind
from ilovestock.config import Config
from ilovestock.market_calendar import sessions
from ilovestock.models import CriterionResult, Fundamentals, Status, TradePlan
from ilovestock.plus_signals import average_true_range
from ilovestock.rules.fundamental import fundamental, market_cap_band
from ilovestock.rules.trade_plan import size_position


def effective_config(cfg: Config, course: dict) -> Config:
    f, r = course["fundamental"], course["risk"]
    return replace(
        cfg,
        growth_basis="yoy",
        sales_growth_min=100 * f["sales_growth_min"],
        eps_growth_min=100 * f["eps_growth_min"],
        roe_min=100 * f["roe_min"],
        institutional_own_max=100 * f["institutional_own_max"],
        risk_pct=100 * r["risk_per_trade"],
        max_position_pct=100 * r["max_weight"],
        entry_mode="breakout",
        r_multiple=r["second_partial_r"],
    )


def selection(
    fund: Fundamentals, daily: pd.DataFrame, cfg: Config, today: date, course: dict
) -> tuple[list[CriterionResult], CriterionResult]:
    cfg = effective_config(cfg, course)
    rules = fundamental(fund, daily, cfg)
    settings = course["fundamental"]
    cap = fund.market_cap
    classes = settings["market_cap_classes"]
    for r in rules:
        if r.name == "Market cap":
            r.threshold = "/".join(classes)
            if cap is not None:
                r.status = Status.PASS if market_cap_band(cap, cfg) in classes else Status.FAIL
        if r.name == "Institutional transactions":
            minimum = 100 * settings["institutional_transactions_min"]
            r.threshold = f"> {minimum:g}%"
            if fund.inst_trans_pct is not None:
                r.status = Status.PASS if fund.inst_trans_pct > minimum else Status.FAIL
    if not settings["dividend_yield_must_be_zero"]:
        rules = [r for r in rules if r.name != "Dividend yield"]
    blackout = course["technical"]["earnings_blackout_days"]
    days = (fund.next_earnings - today).days if fund.next_earnings else -1
    earn = _check(
        "Next earnings", days if days >= 0 else None, f"> {blackout} days", days > blackout
    )
    return rules, earn


def _check(name: str, value, threshold: str, passed: bool) -> CriterionResult:
    status = Status.ND if value is None else Status.PASS if passed else Status.FAIL
    return CriterionResult(name, status, value, threshold, "Missing input" if value is None else "")


def _closed_weeks(
    daily: pd.DataFrame, benchmark: pd.Series
) -> tuple[pd.DataFrame, pd.Series, pd.Timestamp]:
    close = daily["Close"]
    observed = close.dropna().index.union(benchmark.dropna().index)
    last_week = observed.max().to_period("W-FRI")
    calendar = sessions(daily.index[0], last_week.end_time.normalize())
    latest = calendar.intersection(observed).max()
    expected = calendar.to_series().resample("W-FRI").last()
    expected = expected[expected <= latest]
    weekly = ind.weekly(daily.loc[daily.index.intersection(calendar)]).reindex(expected.index)
    weekly.index = pd.DatetimeIndex(expected)
    stock, market = close.reindex(weekly.index), benchmark.reindex(weekly.index)
    valid = stock.gt(0) & market.gt(0)
    # Preserve missing weeks in rolling windows. An earlier close cannot stand in for Friday.
    return weekly.where(valid, axis=0), (stock / market).where(valid), latest


def technical_and_plan(
    daily: pd.DataFrame, benchmark: pd.Series, cfg: Config, course: dict
) -> tuple[list[CriterionResult], TradePlan | None]:
    t, risk = course["technical"], course["risk"]
    cfg = effective_config(cfg, course)
    w, rs, latest = _closed_weeks(daily, benchmark)
    close = daily["Close"]
    sma = ind.sma(close, t["sma_days"]).iloc[-1]
    rules = [
        _check(
            "Price trend",
            close.iloc[-1] if pd.notna(sma) else None,
            f"> SMA {t['sma_days']}",
            close.iloc[-1] > sma,
        )
    ]
    n = t["rs_line_sma_weeks"]
    average = rs.rolling(n).mean().iloc[-1] if len(rs) >= n else None
    ratio = rs.iloc[-1] / average if pd.notna(average) and average > 0 else None
    rules.append(
        _check("Weekly relative strength", ratio, f"> SMA {n}w", ratio is not None and ratio > 1)
    )
    period = t["adx_period"]
    lag = t["adx_rising_lookback_days"]
    dmi = ind.dmi(daily["High"], daily["Low"], close, period).dropna()
    enough = len(dmi) >= 10 * period and len(dmi) > lag
    plus, minus, adx = dmi.iloc[-1] if enough else (None, None, None)
    rules.append(
        _check(
            "ADX",
            adx,
            "Rising below +DI and -DI",
            enough and dmi["adx"].iloc[-1 - lag] < adx < min(plus, minus),
        )
    )
    n = t["donchian_entry_weeks"]
    previous = w.iloc[-n - 1 : -1]
    has_week = len(previous) == n and w["Close"].iloc[-n - 1 :].notna().all()
    setup = w.index[-1] if has_week else None
    expired = setup is not None and setup < latest
    pivot = previous["High"].max() if has_week else None
    week_close = w["Close"].iloc[-1] if has_week else None
    breakout = _check(
        "Weekly Donchian breakout",
        week_close,
        f"> upper band {n}w",
        has_week and week_close > pivot and not expired,
    )
    expiry_reason = None
    if setup is not None:
        breakout.note = f"Setup session {setup:%Y-%m-%d}"
        if expired:
            expiry_reason = f"Weekly setup expired. Latest completed session {latest:%Y-%m-%d}"
            breakout.note = expiry_reason + f". Setup session {setup:%Y-%m-%d}."
    elif not w.empty and pd.isna(w["Close"].iloc[-1]):
        breakout.note = f"Missing stock or benchmark close for {w.index[-1]:%Y-%m-%d}"
    rules.append(breakout)
    if t["breakout_requires_volume_expansion"]:
        prior_volumes = previous["Volume"]
        mean_volume = prior_volumes.mean() if has_week and prior_volumes.notna().all() else 0
        vol = w["Volume"].iloc[-1] / mean_volume if mean_volume > 0 else None
        rules.append(
            _check("Weekly breakout volume", vol, "> 1× prior weeks", vol is not None and vol > 1)
        )

    stop = depth = None
    valid_base = False
    if has_week:
        before_breakout = daily.loc[: w.index[-2]]
        first = w.index[-n - 1].to_period("W-FRI").start_time
        highs = before_breakout.loc[first:, "High"]
        start = highs.idxmax()
        base = before_breakout.loc[start:]
        stop = float(base["Low"].min())
        settings = t["base"]
        prior_low = (
            before_breakout.loc[:start, "Low"].iloc[-settings["advance_lookback_days"] - 1 :].min()
        )
        depth = (pivot - stop) / (pivot - prior_low) if pivot > prior_low else None
        valid_base = any(
            depth is not None
            and rule["min_days"] <= len(base) <= rule["max_days"]
            and depth < rule["max_retracement"]
            for rule in (settings["type1"], settings["type2"])
        )
        if valid_base and settings["require_contraction"]:
            thirds = len(base) // 3
            atr = average_true_range(before_breakout, settings["atr_days"]).loc[start:]
            valid_base = (
                thirds > 0
                and atr.iloc[-1] < atr.iloc[thirds - 1]
                and base["Volume"].iloc[-thirds:].mean() < base["Volume"].iloc[:thirds].mean()
            )
    rules.append(
        _check(
            "Consolidation",
            depth,
            "Course base duration and retracement",
            valid_base,
        )
    )
    if setup is None or stop is None or week_close <= stop or stop <= 0:
        return rules, None
    entry = float(week_close)
    shares, binding = size_position(cfg.capital, cfg.risk_pct, cfg.max_position_pct, entry, stop)
    r = entry - stop
    first_r = risk["first_partial_r"]
    last_r = risk["second_partial_r"]
    trail_n = risk["trail_weeks"]
    trail = float(w["Low"].iloc[-trail_n - 1 : -1].min()) if len(w) > trail_n else None
    plan = TradePlan(
        entry=entry,
        stop=stop,
        target=round(entry + last_r * r, 2),
        shares=shares,
        max_loss=round(cfg.capital * risk["risk_per_trade"], 2),
        effective_risk=round(shares * r, 2),
        position_value=round(shares * entry, 2),
        binding=binding,
        info=[
            f"Scale-out: ½ at {first_r:g}R, ½ at {last_r:g}R",
            f"Trailing Donchian ({trail_n}w): {trail:.2f}"
            if trail
            else "Trailing level unavailable",
        ],
        discarded=expiry_reason or (None if shares else "0 shares"),
        setup_date=setup.date(),
    )
    return rules, plan
