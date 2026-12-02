"""Pure end-of-session calculations for iGrowth+ prices, signals and indicative size."""

import math
from dataclasses import dataclass, replace
from datetime import date

import pandas as pd

from ilovestock import indicators as ind
from ilovestock.market_calendar import last_week_session


@dataclass(frozen=True)
class Base:
    type: int
    pivot: float
    reference_low: float
    retracement: float
    start: date
    end: date


@dataclass(frozen=True)
class Signal:
    kind: str
    pivot: float
    pivot_source: str
    reference_low: float
    chase_reference: float
    signal_date: date
    base_type: int | None = None
    base_start: date | None = None
    base_end: date | None = None


@dataclass(frozen=True)
class Sizing:
    entry: float | None
    max_entry: float | None
    stop: float | None = None
    risk_per_share: float | None = None
    shares: int = 0
    binding_constraint: str | None = None
    risk_eur: float = 0.0
    value_eur: float = 0.0
    reason: str | None = None


def _number(value: float | None) -> float | None:
    return float(value) if pd.notna(value) and math.isfinite(value) else None


def _lag(series: pd.Series, days: int = 0) -> float | None:
    return _number(series.iloc[-1 - days]) if len(series) > days else None


def _valid_prices(*values: float | None) -> bool:
    return all(_number(value) is not None and value > 0 for value in values)


def _valid_volumes(values: pd.Series) -> bool:
    return bool((values.ge(0) & values.lt(math.inf)).fillna(False).all())


def average_true_range(daily: pd.DataFrame, days: int) -> pd.Series:
    previous = daily["Close"].shift()
    high, low = daily["High"], daily["Low"]
    true_range = pd.concat([high - low, (high - previous).abs(), (low - previous).abs()], axis=1)
    tr = true_range.max(axis=1, skipna=False).where(high.ge(low))
    tr = tr.where(tr.abs().lt(math.inf))
    # Wilder's recursion starts at the simple mean of the first full window.
    # A missing bar restarts the warmup instead of carrying the old average forward.
    result = pd.Series(float("nan"), index=tr.index)
    for _, segment in tr.dropna().groupby(tr.isna().cumsum()):
        if len(segment) >= days:
            seed = segment.iloc[days - 1 :].copy()
            seed.iloc[0] = segment.iloc[:days].mean()
            result.loc[seed.index] = seed.ewm(alpha=1 / days, adjust=False).mean()
    return result


def regime(benchmark: pd.Series, breadth: float | None, cfg: dict) -> str:
    settings = cfg["regime"]
    close, average = _lag(benchmark), _lag(ind.sma(benchmark, settings["index_sma_days"]))
    if not _valid_prices(close, average):
        return "MISSING_DATA"
    if close < average:
        return "RISK_OFF"
    if close == average:
        return "HALF"
    if _number(breadth) is None or not 0 <= breadth <= 1:
        return "MISSING_DATA"
    return "FULL" if breadth > settings["breadth_threshold"] else "HALF"


def momentum(daily: pd.DataFrame, benchmark: pd.Series, cfg: dict) -> dict:
    settings = cfg["technical"]
    result = dict.fromkeys(
        [
            "rs_12_1",
            "sector_return",
            "trend_template",
            "near_high",
            "rs_line_ok",
            "above_sma200",
            "adx_ok",
            "adv_value",
            "atr",
        ]
    )
    if daily.empty:
        return result
    close = daily["Close"]
    price = _lag(close)
    if not _valid_prices(price):
        return result

    benchmark = benchmark.loc[: daily.index[-1]]
    start, end = settings["rs_lookback_days"], settings["rs_skip_days"]
    stock_start, stock_end = _lag(close, start), _lag(close, end)
    market_start, market_end = _lag(benchmark, start), _lag(benchmark, end)
    # A missing session in either feed must not shift one of the two comparison dates.
    matching_sessions = min(len(close), len(benchmark)) > max(start, end) and all(
        close.index[-1 - days] == benchmark.index[-1 - days] for days in (0, start, end)
    )
    if matching_sessions and _valid_prices(stock_start, stock_end, market_start, market_end):
        result["rs_12_1"] = _number((stock_end / stock_start) / (market_end / market_start) - 1)

    sector_base = _lag(close, settings["sector_return_days"])
    if _valid_prices(sector_base):
        result["sector_return"] = _number(price / sector_base - 1)

    long = ind.sma(close, settings["trend_long_days"])
    short_now = _lag(ind.sma(close, settings["trend_short_days"]))
    long_now, long_ago = _lag(long), _lag(long, settings["trend_slope_days"])
    if _valid_prices(long_now):
        result["above_sma200"] = price > long_now
    if _valid_prices(short_now, long_now, long_ago):
        result["trend_template"] = price > short_now > long_now and long_now > long_ago

    high = _lag(daily["High"].rolling(settings["near_high_days"]).max())
    if _valid_prices(high):
        result["near_high"] = price >= settings["near_high_fraction"] * high

    valid_market = benchmark.where(benchmark.gt(0) & benchmark.lt(math.inf)).reindex(close.index)
    # Keep a missing last observation of a trading week missing.
    rs = (
        (close / valid_market)
        .resample("W-FRI")
        .apply(lambda week: week.iloc[-1] if len(week) else float("nan"))
    )
    last_day = daily.index[-1].date()
    if last_day < last_week_session(last_day):
        rs = rs.iloc[:-1]
    line, avg = _lag(rs), _lag(ind.sma(rs, settings["rs_line_sma_weeks"]))
    if _valid_prices(line, avg):
        result["rs_line_ok"] = line > avg

    adx_period = settings["adx_period"]
    if len(daily) >= 2 * adx_period:
        dmi = ind.dmi(daily["High"], daily["Low"], close, adx_period)
        adx, prior_adx = _lag(dmi["adx"]), _lag(dmi["adx"], 1)
        plus_di, minus_di = _lag(dmi["plus_di"]), _lag(dmi["minus_di"])
        if None not in (adx, prior_adx, plus_di, minus_di):
            result["adx_ok"] = prior_adx < adx < minus_di < plus_di

    dollar_volume = (close * daily["Volume"].where(daily["Volume"].ge(0))).shift()
    result["adv_value"] = _lag(dollar_volume.rolling(cfg["universe"]["adv_days"]).mean())
    result["atr"] = _lag(average_true_range(daily, settings["atr_days"]))
    return result


def _base(daily: pd.DataFrame, atr: pd.Series, pos: int, technical: dict) -> Base | None:
    settings = technical["base"]
    start = max(0, pos - settings["max_lookback_days"])
    history = daily.iloc[start:pos]
    if history.empty or history["High"].isna().any():
        return None
    peak = start + int(history["High"].to_numpy().argmax())
    base = daily.iloc[peak:pos]
    duration = len(base)
    if duration < min(settings["type1"]["min_days"], settings["type2"]["min_days"]):
        return None

    start = max(0, peak - settings["prior_advance_max_days"])
    advance = daily.iloc[start : peak + 1]
    if advance["Low"].isna().any() or base["Low"].isna().any():
        return None
    trough = start + int(advance["Low"].to_numpy().argmin())
    low, pivot = _number(daily["Low"].iloc[trough]), _number(daily["High"].iloc[peak])
    if not _valid_prices(low, pivot) or pivot <= low:
        return None
    if pivot / low - 1 < settings["prior_advance_min_pct"]:
        return None

    vol_days = technical["volume_avg_days"]
    before = daily["Volume"].iloc[max(0, trough - vol_days) : trough]
    advance_vol = daily["Volume"].iloc[trough : peak + 1]
    if len(before) < vol_days or not (_valid_volumes(before) and _valid_volumes(advance_vol)):
        return None
    prior_average = _number(before.mean())
    if not _valid_prices(prior_average):
        return None
    if advance_vol.mean() < settings["prior_advance_volume_multiple"] * prior_average:
        return None

    retracement = (pivot - base["Low"].min()) / (pivot - low)
    if not math.isfinite(retracement):
        return None
    # Type 2 takes precedence where the allowed durations overlap.
    base_type = next(
        (
            n
            for n in (2, 1)
            if settings[f"type{n}"]["min_days"] <= duration <= settings[f"type{n}"]["max_days"]
            and retracement <= settings[f"type{n}"]["max_retracement"]
        ),
        None,
    )
    third = duration // 3
    if base_type is None or not third:
        return None
    first, last = base.iloc[:third], base.iloc[-third:]
    first_atr, last_atr = _number(atr.iloc[peak + third - 1]), _number(atr.iloc[pos - 1])
    if first_atr is None or last_atr is None or last_atr >= first_atr:
        return None
    if not (_valid_volumes(first["Volume"]) and _valid_volumes(last["Volume"])):
        return None
    if not last["Volume"].mean() < first["Volume"].mean():
        return None
    reference_low = _number(last["Low"].min())
    if not _valid_prices(reference_low):
        return None
    return Base(
        base_type,
        pivot,
        reference_low,
        float(retracement),
        base.index[0].date(),
        base.index[-1].date(),
    )


def detect_base(daily: pd.DataFrame, cfg: dict) -> Base | None:
    """Assess consolidation up to the session before the last daily bar."""
    technical = cfg["technical"]
    return _base(
        daily, average_true_range(daily, technical["base"]["atr_days"]), len(daily) - 1, technical
    )


def _fallback(daily: pd.DataFrame, technical: dict) -> pd.DataFrame:
    weeks = ind.weekly(daily)
    upper, lower = ind.donchian(weeks["High"], weeks["Low"], technical["donchian_entry_weeks"])
    # A date uses bands from complete weeks before its own W-FRI bucket.
    week_ends = daily.index.to_period("W-FRI").end_time.normalize()
    bands = pd.DataFrame({"upper": upper, "lower": lower}).reindex(week_ends)
    return bands.set_axis(daily.index)


def _breakout(
    daily: pd.DataFrame,
    pos: int,
    technical: dict,
    atr: pd.Series,
    fallback: pd.DataFrame,
) -> Signal | None:
    price = _number(daily["Close"].iloc[pos])
    base = _base(daily, atr, pos, technical)
    if base is not None:
        pivot, reference_low = base.pivot, base.reference_low
    elif technical["pivot_fallback"] == "donchian_10w":
        pivot, reference_low = map(_number, fallback.iloc[pos])
    else:
        return None
    if not _valid_prices(price, pivot, reference_low):
        return None
    if not pivot < price <= pivot * (1 + technical["max_chase_pct"]):
        return None
    return Signal(
        "BREAKOUT",
        pivot,
        "base" if base else "donchian",
        reference_low,
        pivot,
        daily.index[pos].date(),
        base.type if base else None,
        base.start if base else None,
        base.end if base else None,
    )


def _post_earnings(
    daily: pd.DataFrame,
    vol_avg: pd.Series,
    reaction: date,
    settings: dict,
) -> Signal | None:
    pos = daily.index.get_indexer([pd.Timestamp(reaction)])[0]
    if pos < 1 or len(daily) - 1 - pos > settings["max_days_after"]:
        return None
    opening, high, low, close, volume = map(
        _number, daily.iloc[pos][["Open", "High", "Low", "Close", "Volume"]]
    )
    previous_close, average = _number(daily["Close"].iloc[pos - 1]), _number(vol_avg.iloc[pos])
    if not _valid_prices(opening, high, low, close, volume, previous_close, average):
        return None
    if high <= low or opening < previous_close * (1 + settings["min_gap_pct"]):
        return None
    if volume < settings["volume_multiple"] * average or close < (high + low) / 2:
        return None
    lows = daily["Low"].iloc[pos + 1 :]
    if not (lows.gt(low) & lows.lt(math.inf)).fillna(False).all():
        return None
    return Signal("POST_EARNINGS", close, "earnings", low, close, daily.index[-1].date())


def _follow_up(
    daily: pd.DataFrame,
    ratios: pd.Series,
    breakout: Signal,
    pos: int,
    settings: dict,
) -> Signal | None:
    today = len(daily) - 1
    price = _lag(daily["Close"])
    if not _valid_prices(price):
        return None
    last_retest = min(today, pos + settings["window_days"])
    zone = daily.iloc[pos + 1 : last_retest + 1]
    low_in_zone = zone["Low"].le(breakout.pivot * (1 + settings["zone_above_pivot"]))
    close_in_zone = zone["Close"].ge(breakout.pivot * (1 - settings["zone_below_pivot"]))
    retests = zone["Low"][low_in_zone & close_in_zone & ratios.reindex(zone.index).lt(1)]
    if retests.empty:
        return None
    low = _number(retests.iloc[-1])
    if not _valid_prices(low):
        return None
    day = daily.index[-1]
    if retests.index[-1] == day:
        kind = "PULLBACK"
    else:
        highs = daily["High"].iloc[pos:today]
        if not (highs.gt(0) & highs.lt(math.inf)).fillna(False).all():
            return None
        if not (price > highs.max() and ratios.iloc[today] >= 1):
            return None
        kind = "RESTART"
    return replace(breakout, kind=kind, reference_low=low, signal_date=day.date())


def entry_signal(daily: pd.DataFrame, cfg: dict, reaction: date | None = None) -> Signal | None:
    """Find a setup at the last close using only that session and earlier bars."""
    if daily.empty:
        return None
    technical = cfg["technical"]
    volume = daily["Volume"].where(daily["Volume"].ge(0) & daily["Volume"].lt(math.inf))
    vol_avg = volume.shift().rolling(technical["volume_avg_days"]).mean()
    if reaction is not None:
        earnings = _post_earnings(daily, vol_avg, reaction, technical["post_earnings"])
        if earnings:
            return earnings

    ratios = volume / vol_avg.where(vol_avg.gt(0))
    if _lag(ratios) is None:
        return None
    setup_days = ratios.ge(technical["breakout_volume_multiple"]).to_numpy().nonzero()[0]
    if not len(setup_days):
        return None
    atr = average_true_range(daily, technical["base"]["atr_days"])
    fallback = _fallback(daily, technical)
    today = len(daily) - 1
    current = None
    for pos in reversed(setup_days):
        breakout = _breakout(daily, pos, technical, atr, fallback)
        if breakout is None:
            continue
        if pos == today:
            current = breakout
            continue
        follow_up = _follow_up(daily, ratios, breakout, pos, technical["pullback"])
        return (
            current if current and (follow_up is None or follow_up.kind != "RESTART") else follow_up
        )
    return current


def trade_size(
    signal: Signal,
    entry: float | None,
    atr: float | None,
    adv_value: float | None,
    market_cap: float | None,
    industry: str | None,
    usd_per_eur: float | None,
    cfg: dict,
    *,
    opening_known: bool = True,
) -> Sizing:
    """Size an opening fill, or preview using the reference close capped at the entry limit."""
    risk = cfg["risk"]
    max_entry = _number(signal.chase_reference * (1 + cfg["technical"]["max_chase_pct"]))
    base = Sizing(_number(entry), max_entry)
    if not _valid_prices(entry, max_entry):
        return replace(base, reason="MISSING_DATA")
    if entry > max_entry:
        if opening_known:
            return replace(base, reason="SKIPPED_CHASE")
        entry = max_entry
        base = replace(base, entry=entry)
    if not _valid_prices(atr, signal.reference_low):
        return replace(base, reason="MISSING_DATA")
    stop_rules = risk["stop"]
    raw_stop = signal.reference_low * (1 - stop_rules["buffer_pct"])
    stop = min(raw_stop, entry - stop_rules["min_atr_multiple"] * atr)
    per_share = entry - stop
    base = replace(base, stop=_number(stop), risk_per_share=_number(per_share))
    if not _valid_prices(stop, per_share) or per_share / entry > stop_rules["max_distance_pct"]:
        return replace(base, reason="STOP_TOO_WIDE")

    high_risk_industries = {item.casefold() for item in risk["high_risk_industries"]}
    cap_known = _valid_prices(market_cap)
    high_risk = (
        atr / entry >= risk["high_risk_atr_pct"]
        or (cap_known and market_cap < risk["high_risk_max_market_cap"])
        or (bool(industry) and industry.strip().casefold() in high_risk_industries)
    )
    if not _valid_prices(usd_per_eur, adv_value) or (
        not high_risk and (not industry or not industry.strip() or not cap_known)
    ):
        return replace(base, reason="MISSING_DATA")
    gap = risk["gap_assumption_high_risk" if high_risk else "gap_assumption_default"]
    equity, entry_eur, risk_eur = risk["equity_eur"], entry / usd_per_eur, per_share / usd_per_eur
    if not _valid_prices(entry_eur, risk_eur):
        return replace(base, reason="MISSING_DATA")
    caps = {
        "risk": math.floor(equity * risk["risk_per_trade"] / risk_eur),
        "weight": math.floor(equity * risk["max_weight"] / entry_eur),
        "gap": math.floor(equity * risk["max_gap_loss"] / (entry_eur * gap)),
        "liquidity": math.floor(adv_value * cfg["universe"]["max_position_pct_of_adv"] / entry),
    }
    binding = min(caps, key=caps.__getitem__)
    shares = caps[binding]
    return replace(
        base,
        shares=shares,
        binding_constraint=binding,
        risk_eur=shares * risk_eur,
        value_eur=shares * entry_eur,
        reason=None if shares else "NO_SIZE",
    )
