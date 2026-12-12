"""Shared iGrowth+ evaluation for Analysis and Screener."""

import logging
import math
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Protocol

import pandas as pd

from ilovestock.analysis import Progress, close_bars
from ilovestock.market_calendar import NY, last_closed_session, market_now, session_close, sessions
from ilovestock.models import Bar, Quality, Verdict
from ilovestock.plus_score import (
    NA,
    Check,
    CriterionStatus,
    Scorecard,
    acceleration,
    check,
    fundamental_metrics,
    knockouts,
    score,
    yahoo_metrics,
)
from ilovestock.plus_signals import (
    EarningsReaction,
    Signal,
    Sizing,
    Timing,
    detect_base,
    entry_signal,
    entry_timing,
    index_vs_sma,
    momentum,
    post_earnings_reaction,
    regime,
    trade_size,
)
from ilovestock.providers.base import BENCHMARK, DataError
from ilovestock.providers.edgar import DilutedShares, Quarter, consecutive_quarters
from ilovestock.providers.plus import Snapshot
from ilovestock.quality import scores

logger = logging.getLogger(__name__)
_MARKET_INDEXES = {BENCHMARK: "S&P 500", "^DJI": "Dow Jones", "^IXIC": "Nasdaq Composite"}


class Sources(Protocol):
    @property
    def use_sec(self) -> bool: ...

    def history(self, ticker: str) -> pd.DataFrame: ...

    def sample(
        self,
        per_band: int,
        allow_micro: bool,
        as_of: date,
        *,
        check_progress: Callable[[], None] | None = None,
    ) -> dict[str, str]: ...

    def snapshot(self, ticker: str, as_of: date, *, cutoff: datetime | None) -> Snapshot: ...

    def quarters(self, ticker: str, cutoff: date) -> list[Quarter]: ...

    def diluted_shares(
        self, ticker: str, cutoff: date, period_end: date | None
    ) -> DilutedShares | None: ...


@dataclass(frozen=True)
class ChartBase:
    type: int
    pivot: float
    start: date
    end: date


@dataclass
class PlusResult:
    ticker: str
    price: float | None = None
    sector: str | None = None
    industry: str | None = None
    market_cap: float | None = None
    universe: list[Check] = field(default_factory=list)
    knockouts: list[Check] = field(default_factory=list)
    scorecard: Scorecard | None = None
    rs_percentile: float | None = None
    signal: Signal | None = None
    timing: Timing | None = None
    sizing: Sizing | None = None
    entry_reasons: list[str] = field(default_factory=list)
    candidate: bool = False
    bars: list[Bar] = field(default_factory=list)
    base: ChartBase | None = None
    error: str | None = None
    snapshot_observed_at: datetime | None = None
    sec_dilution: DilutedShares | None = None
    verdict: Verdict | None = None
    sec_rules: list[str] = field(default_factory=list)  # auto: rules scored on SEC EDGAR values
    sec_quarter: date | None = None  # the latest quarter of those values


@dataclass(frozen=True)
class DataGap:
    """A rule whose data is missing for most stocks: a source outage, not one stock's gap."""

    rule: str
    missing: int
    checked: int


MIN_GAP_STOCKS = 5  # fewer stocks say nothing about the source


def data_gaps(rows: Iterable[PlusResult]) -> list[DataGap]:
    checked, missing = Counter(), Counter()
    for row in rows:
        rules = [(c.code.removesuffix("_MISSING_DATA"), c.status) for c in row.universe]
        rules += [(c.code.removesuffix("_MISSING_DATA"), c.status) for c in row.knockouts]
        rules += [(c.id, c.status) for c in row.scorecard.criteria] if row.scorecard else []
        for rule, status in rules:
            checked[rule] += 1
            missing[rule] += status == CriterionStatus.MISSING
    return [
        DataGap(rule, missing[rule], checked[rule])
        for rule in sorted(checked)
        if checked[rule] >= MIN_GAP_STOCKS and 2 * missing[rule] > checked[rule]
    ]


@dataclass(frozen=True)
class PlusRun:
    as_of: date
    weights_version: str
    regime: str | None
    breadth: float | None
    universe_size: int
    liquid_count: int | None
    coverage_errors: list[str]
    sample: dict[str, str]
    results: list[PlusResult]
    shortlist: list[str]
    signal_cutoff: datetime | None = None
    fundamentals_source: str = "sec"
    indexes_above_sma: dict[str, bool | None] = field(default_factory=dict)
    sample_prefilter: bool | None = None  # screens only: the Finviz prefilter of this sample
    data_gaps: list[DataGap] = field(default_factory=list)


@dataclass
class _Stock:
    row: PlusResult
    daily: pd.DataFrame
    metrics: dict
    snapshot: object
    eligible: bool
    period_end: date | None = None  # latest quarter behind the score


def split_aligned(quarter: Quarter, splits: pd.Series) -> dict[str, float]:
    values = dict(quarter.values)
    for key in ("eps_diluted", "shares_diluted_weighted", "shares_outstanding"):
        if key not in values:
            continue
        end = quarter.field_period_ends.get(key, quarter.period_end)
        published = quarter.field_available_dates.get(key, quarter.available_date)
        if splits.empty or splits.isna().any() or splits.index[0].date() > end:
            values.pop(key)
            continue
        subsequent = splits.loc[splits.index > pd.Timestamp(end)]
        if (subsequent < 0).any() or not subsequent.map(math.isfinite).all():
            values.pop(key)
            continue
        if key != "shares_outstanding" and subsequent.loc[: pd.Timestamp(published)].ne(0).any():
            # The filing may already use the post-split basis for weighted shares and EPS.
            values.pop(key)
            continue
        ratio = float(subsequent[subsequent > 0].prod())
        values[key] = values[key] / ratio if key == "eps_diluted" else values[key] * ratio
    return values


def _is_positive(value):
    return value is not None and value != NA and math.isfinite(value) and value > 0


def _reported_dilution(evidence: DilutedShares, limit: float) -> float | None:
    prior = evidence.year_ago_shares
    half_step = evidence.share_precision / 2
    if prior is None or prior <= half_step:
        return None
    difference = evidence.shares - prior
    if half_step:
        lower = (difference - 2 * half_step) / (prior + half_step)
        upper = (difference + 2 * half_step) / (prior - half_step)
        if lower <= limit < upper:
            return None
    return difference / prior


# Yahoo's year-over-year values that auto mode takes from SEC EDGAR, and the rules they score.
_SEC_FILLS = {
    "sales_growth_latest": ("sales_growth", "G-01"),
    "eps_growth_latest": ("eps_growth", "G-02"),
    "dilution_yoy": ("dilution_yoy", "Q-06"),
}


def _fill_from_sec(
    source, ticker, session, raw, price, cfg, metrics, quarter_end
) -> tuple[list[str], date | None, date | None]:
    """Auto mode: Yahoo's missing year-over-year values from SEC EDGAR filings.

    Only filings available before the session count, as in SEC mode. Every growth rule must
    compare the same pair of quarters:
    - same latest quarter: EDGAR fills only the values Yahoo lacks;
    - a later EDGAR quarter (or none on Yahoo): Yahoo's are older, so all three come from EDGAR;
    - a later Yahoo quarter (results out, filing not yet available): nothing is filled.

    Returns the rules filled, their EDGAR quarter and the quarter behind the score.
    """
    if all(metrics[key] is not None for key in _SEC_FILLS):
        return [], None, quarter_end
    try:
        filed = source.quarters(ticker, session)
    except (DataError, OSError):
        logger.warning(
            "iGrowth+ SEC EDGAR fallback unavailable", exc_info=True, extra={"ticker": ticker}
        )
        return [], None, quarter_end
    quarters = consecutive_quarters([q for q in filed if q.available_date < session])
    if not quarters:
        return [], None, quarter_end
    latest = quarters[0].period_end
    # Yahoo may date a 52/53-week quarter at the month end: within a week is the same quarter.
    gap = None if quarter_end is None else (latest - quarter_end).days
    if gap is not None and gap < -7:
        return [], None, quarter_end
    newer = gap is None or gap > 7
    splits = raw.get("Stock Splits", pd.Series(dtype=float))
    sec = fundamental_metrics([split_aligned(q, splits) for q in quarters], price, cfg)
    values = {
        key: sec[name][0] if isinstance(sec[name], list) else sec[name]
        for key, (name, _) in _SEC_FILLS.items()
    }
    if not newer:
        values = {key: value for key, value in values.items() if metrics[key] is None}
    rules = [rule for key, (_, rule) in _SEC_FILLS.items() if values.get(key) is not None]
    if not rules:
        return [], None, quarter_end
    metrics.update(values)  # a later quarter also replaces Yahoo's older values
    return rules, latest, latest if newer else quarter_end


def _snapshot_metrics(snapshot, m, cfg, *, yahoo: bool):
    s = cfg["scoring"]
    own, trans = snapshot.institutional_ownership, snapshot.institutional_change
    if (
        own is not None
        and own >= s["institutional_ownership_max"]
        or trans is not None
        and trans <= 0
    ):
        inst_ok = False
    else:
        inst_ok = True if own is not None and trans is not None else None
    insider = snapshot.insider_ownership
    insider_ok = (
        True
        if (insider is not None and insider >= s["insider_ownership_min"])
        or snapshot.insider_net_buy is True
        else False
        if insider is not None and snapshot.insider_net_buy is False
        else None
    )
    f1, f2, growth = snapshot.eps_fy1, snapshot.eps_fy2, snapshot.long_term_growth
    peg = None
    if f1 is not None:
        if f1 <= 0:
            peg = NA
        else:
            if growth is None and f2 is not None:
                growth = (f2 - f1) / f1
            if growth is not None:
                peg = m["price"] / f1 / (growth * 100) if growth > 0 else NA
    revision_days = s["revisions_lookback_days"]
    revision_buckets = getattr(snapshot, "revision_trends", {})
    rev = revision_buckets.get(revision_days)
    if rev is None:
        rev = (snapshot.rev_fy1, snapshot.rev_fy2) if revision_days == 60 else (None, None)
    m.update(
        rev_fy1=rev[0],
        rev_fy2=rev[1],
        institutional_ok=inst_ok,
        insider_ok=insider_ok,
        peg=peg,
    )
    if yahoo:
        m.update(insider_ownership=insider, institutional_ownership=own)
    else:
        m.update(
            sales_acceleration=acceleration(m["sales_growth"]),
            eps_acceleration=acceleration(m["eps_growth"]),
        )


def _stock(
    source: Sources,
    ticker: str,
    benchmark: pd.Series | None,
    session: date,
    observed: date,
    cutoff: datetime,
    cfg: dict,
    *,
    allow_late_quote: bool = False,
    fill_from_sec: bool = False,
) -> _Stock:
    stamp = pd.Timestamp(session)
    raw = source.history(ticker).loc[:stamp]
    if benchmark is None and stamp not in raw.index:
        # Yahoo can publish the daily bar after the close: value the stock at the session before.
        stamp = sessions(session - timedelta(days=10), session - timedelta(days=1))[-1]
    if stamp not in raw.index or not _is_positive(float(raw.loc[stamp, "Close"])):
        raise DataError("No closing price for the selected session")
    price = float(raw.loc[stamp, "Close"])
    u = cfg["universe"]
    row = PlusResult(ticker, price)
    daily, m = raw, {}
    if benchmark is not None:
        daily = raw.reindex(benchmark.index[benchmark.index >= raw.index[0]])
        m = momentum(daily, benchmark, cfg)
        adv = m["adv_value"]
        row.universe = [
            check("U-02", price, price >= u["min_price"], f"Price ≥ {u['min_price']:g} USD"),
            check(
                "U-03",
                adv,
                adv is not None and adv >= u["min_adv_value"],
                f"Average daily value ≥ {u['min_adv_value']:,.0f} USD",
            ),
        ]
        if any(rule.status == CriterionStatus.FAIL for rule in row.universe):
            return _Stock(row, daily, m, None, False)

    yahoo = not source.use_sec
    allow_late_quote = allow_late_quote and not yahoo
    snapshot = source.snapshot(ticker, observed, cutoff=cutoff)
    if allow_late_quote and (snapshot.instrument_type is None or snapshot.us_listing is None):
        snapshot = source.snapshot(ticker, observed, cutoff=None)
    if (
        snapshot.observed_at is None
        or snapshot.observed_at.tzinfo is None
        or (not yahoo and snapshot.observed_at > cutoff and not allow_late_quote)
    ):
        snapshot = Snapshot()
    row.snapshot_observed_at = snapshot.observed_at
    row.sector = snapshot.sector
    row.industry = snapshot.industry
    instrument = snapshot.instrument_type
    listing = snapshot.us_listing
    excluded = instrument in u["exclude_types"] or listing is False
    classification_reason = (
        "Yahoo listing or security type unavailable"
        if not excluded and (instrument is None or listing is None)
        else "US-listed eligible common stock"
    )
    row.universe.insert(
        0,
        check(
            "U-01",
            instrument if instrument and listing is not None else "Excluded" if excluded else None,
            not excluded and instrument in ("EQUITY", "STOCK", "COMMON_STOCK"),
            classification_reason,
        ),
    )
    if row.universe[0].status != CriterionStatus.PASS:
        return _Stock(row, daily, m, snapshot, False)

    if yahoo:
        splits = raw.get("Stock Splits", pd.Series(dtype=float))
        year_ago = snapshot.year_ago_quarter_end
        split_free = (
            year_ago is not None
            and not splits.empty
            and not splits.isna().any()
            and splits.index[0].date() <= year_ago
            and not splits.loc[pd.Timestamp(year_ago) :].ne(0).any()
        )
        metrics = yahoo_metrics(snapshot.yahoo_financials, cfg, split_free=split_free)
        history_check = Check("U-05", NA, "Quarter history is required only with SEC EDGAR")
        period_end = snapshot.quarter_end
        if fill_from_sec:
            row.sec_rules, row.sec_quarter, period_end = _fill_from_sec(
                source, ticker, session, raw, price, cfg, metrics, period_end
            )
    else:
        # Companyfacts records only a filing date. Same-day disclosures may be after the close.
        quarters = consecutive_quarters(
            [q for q in source.quarters(ticker, session) if q.available_date < session]
        )
        raw_splits = raw.get("Stock Splits", pd.Series(dtype=float))
        metrics = fundamental_metrics([split_aligned(q, raw_splits) for q in quarters], price, cfg)
        period_end = quarters[0].period_end if quarters else None
        history_check = check(
            "U-05",
            len(quarters),
            len(quarters) >= u["min_quarters_history"],
            f"At least {u['min_quarters_history']} consecutive available quarters",
        )
    cap_floor = u["min_micro_market_cap"] if u["allow_micro_caps"] else u["min_market_cap"]
    cap = metrics["market_cap"]
    row.market_cap = cap
    row.universe += [
        check(
            "U-04",
            cap,
            cap is not None and cap >= cap_floor,
            f"Capitalization ≥ {cap_floor:,.0f} USD",
        ),
        history_check,
    ]
    m.update(metrics, price=price)
    eligible = not _has_failed(row.universe)
    if eligible:
        dilution = m["dilution_yoy"]
        if yahoo and dilution in (None, NA):
            evidence = source.diluted_shares(ticker, session, period_end)
            row.sec_dilution = evidence
            if evidence is not None:
                dilution = _reported_dilution(evidence, cfg["knockout"]["max_share_dilution_yoy"])
        row.knockouts = knockouts(m | {"dilution_yoy": dilution}, cfg)
        _snapshot_metrics(snapshot, m, cfg, yahoo=yahoo)
    return _Stock(row, daily, m, snapshot, eligible, period_end)


def _percentile(value, peers) -> float | None:
    values = [v for v in peers if v is not None and v != NA]
    if value is None or value == NA or not values:
        return None
    return (sum(v < value for v in values) + 0.5 * sum(v == value for v in values)) / len(values)


def _tie_break(stocks: list[_Stock]) -> dict[str, float]:
    """Quality of growth, as in Picking: rank percentiles of ROIC and 1-year margin change.

    Yahoo data has no ROIC and no margin change: ROE stands in, like in Q-01's fallback.
    """

    def number(value):
        return value if isinstance(value, int | float) and math.isfinite(value) else None

    quality = []
    for stock in stocks:
        m = stock.metrics
        roic = number(m.get("roic"))
        quality.append(
            Quality(
                roic if roic is not None else number(m.get("roe")),
                None,
                None,
                number(m.get("operating_margin_change")),
            )
        )
    return {s.row.ticker: q for s, q in zip(stocks, scores(quality), strict=True)}


def _valuation_rank(stock: _Stock, peers: list[_Stock], cfg: dict) -> None:
    row, m = stock.row, stock.metrics
    s = cfg["scoring"]
    peer_rows = [p for p in peers if row.sector and p.row.sector == row.sector]
    minimum = s["sector_min_members"]
    if not row.sector:
        counts = Counter(p.row.sector for p in peers)
        unknown = counts.pop(None, 0) + counts.pop("", 0)
        # A missing classification could belong to any known sector or a sector of its own.
        if max(counts.values(), default=0) + unknown < minimum:
            peer_rows = peers
    elif len(peer_rows) < minimum:
        peer_rows = peers
    multiple = "ev_ebit" if m["ev_ebit"] not in (None, NA) else "ev_sales"
    m["valuation_percentile"] = _percentile(
        m[multiple], (peer.metrics[multiple] for peer in peer_rows)
    )


def _earnings(stock: _Stock, session: date, benchmark: pd.Series, cfg: dict) -> str | None:
    meta = stock.snapshot
    t = cfg["technical"]
    next_report = meta.next_earnings
    if next_report and next_report >= session:
        days = len(sessions(session + timedelta(days=1), next_report))
        return "EARNINGS_BLACKOUT" if days <= t["earnings_blackout_days"] else None
    last = meta.last_earnings
    if last is None or last > session or pd.Timestamp(last) < benchmark.index[0]:
        return "EARNINGS_CALENDAR_MISSING_DATA"
    age = (benchmark.index > pd.Timestamp(last)).sum()
    return "EARNINGS_DATE_STALE" if age > t["unknown_earnings_block_after_days"] else None


def _reaction(stock: _Stock, cfg: dict) -> EarningsReaction | None:
    meta = stock.snapshot
    last = meta.last_earnings
    if (
        not last
        or meta.last_earnings_after_close is None
        or pd.Timestamp(last) < stock.daily.index[0]
        # The score must already include the reported quarter (strategy-plus.md 7.4).
        or stock.period_end is None
        or not 0 < (last - stock.period_end).days <= 120
    ):
        return None
    since = stock.daily.index.searchsorted(
        pd.Timestamp(last), side="right" if meta.last_earnings_after_close else "left"
    )
    if since >= len(stock.daily):
        return None
    return post_earnings_reaction(stock.daily, cfg, stock.daily.index[since].date())


def _has_failed(rules: list[Check]) -> bool:
    return any(r.status in (CriterionStatus.FAIL, CriterionStatus.MISSING) for r in rules)


def _prepare_entries(
    stock: _Stock,
    state: str,
    session: date,
    benchmark: pd.Series,
    cfg: dict,
    reaction: EarningsReaction | None,
):
    row, m = stock.row, stock.metrics
    earnings = _earnings(stock, session, benchmark, cfg)
    signal = entry_signal(stock.daily, cfg, reaction)
    row.timing = entry_timing(stock.daily, m, cfg, state, earnings, signal)
    tier = row.scorecard.tier
    if tier not in ("PRIMARY", "SECONDARY"):
        row.entry_reasons.append(tier)
        return
    t = cfg["technical"]
    if state in ("RISK_OFF", "MISSING_DATA"):
        row.entry_reasons.append("RISK_OFF" if state == "RISK_OFF" else "REGIME_MISSING_DATA")
    for enabled, metric, reason in (
        (t["require_rs_line_above_sma"], "rs_line_ok", "RELATIVE_STRENGTH"),
        (t["require_close_above_sma200"], "above_sma200", "SMA_TREND"),
        (t["use_adx_filter"], "adx_ok", "ADX_FILTER"),
    ):
        if enabled and m[metric] is not True:
            row.entry_reasons.append(reason + ("_MISSING_DATA" if m[metric] is None else ""))
    if earnings:
        row.entry_reasons.append(earnings)
    row.signal = signal
    if row.signal is None:
        last_volumes = stock.daily["Volume"].iloc[-t["volume_avg_days"] - 1 :]
        missing = len(last_volumes) <= t["volume_avg_days"] or last_volumes.isna().any()
        row.entry_reasons.append("SIGNAL_MISSING_DATA" if missing else "NO_ENTRY_SIGNAL")


def _fx(source: Sources, session: date) -> float | None:
    try:
        bars = source.history("EURUSD=X")
        # A Forex bar on the equity signal date can finish later than the XNYS close.
        eligible = bars.loc[bars.index < pd.Timestamp(session), "Close"].dropna()
        if (
            not eligible.empty
            and eligible.index[-1]
            >= sessions(session - timedelta(days=10), session - timedelta(days=1))[-1]
        ):
            value = float(eligible.iloc[-1])
            return value if math.isfinite(value) and value > 0 else None
    except Exception:
        logger.warning("iGrowth+ exchange rate unavailable", exc_info=True)
    return None


def _index_breadth(
    source: Sources, benchmark: pd.Series, sma_days: int, progress: Progress | None
) -> dict[str, bool | None]:
    stamp = benchmark.index[-1]
    flags = {}
    for symbol, name in _MARKET_INDEXES.items():
        if progress:
            progress(f"Checking {name} benchmark", 0, 0)
        try:
            close = (
                benchmark if symbol == BENCHMARK else source.history(symbol)["Close"].loc[:stamp]
            )
            trend = index_vs_sma(close, sma_days) if stamp in close.index else None
        except Exception:
            logger.warning(
                "iGrowth+ index data unavailable", exc_info=True, extra={"ticker": symbol}
            )
            trend = None
        flags[name] = trend > 0 if trend is not None else None
    return flags


def run_plus(
    source: Sources,
    cfg: dict,
    now: datetime | None = None,
    *,
    tickers: list[str] | None = None,
    max_results: int = 20,
    progress: Progress | None = None,
    fill_from_sec: bool = False,
) -> PlusRun:
    """`fill_from_sec` (auto mode): with Yahoo, missing quarterly values come from SEC EDGAR."""
    fill_from_sec = fill_from_sec and not source.use_sec
    observed = (now or market_now()).astimezone(NY)
    last_day = observed.date()
    if observed < session_close(last_day):
        last_day -= timedelta(days=1)
    benchmark = None
    screening = tickers is None
    sample = {}
    if screening:

        def sample_progress() -> None:
            if progress:
                progress("Loading iGrowth+ sample", 0, 0)

        session = sessions(last_day - timedelta(days=10), last_day)[-1].date()
        u = cfg["universe"]
        sample_progress()
        sample = source.sample(
            u["sample_per_band"],
            u["allow_micro_caps"],
            session,
            check_progress=sample_progress if progress else None,
        )
        if not sample:
            raise DataError("The Finviz iGrowth+ sample is empty")
    else:
        if progress:
            progress("Loading iGrowth+ benchmark", 0, 0)
        benchmark = source.history(BENCHMARK)["Close"].loc[: pd.Timestamp(last_day)]
        if benchmark.empty:
            raise DataError("No completed US benchmark session")
        session = benchmark.index[-1].date()
        index_flags = _index_breadth(source, benchmark, cfg["regime"]["index_sma_days"], progress)
        index_coverage = [
            f"{name} data unavailable for {session}"
            for name, above in index_flags.items()
            if above is None
        ]
        breadth = (
            None
            if index_coverage
            else sum(flag is True for flag in index_flags.values()) / len(index_flags)
        )
        state = regime(benchmark, breadth, cfg)
    cutoff = session_close(session)
    # Live single runs on the latest session may classify with a newer quote (scorecard only).
    latest_live = now is None and not screening and session == last_closed_session(observed)
    requested = list(dict.fromkeys(tickers if tickers is not None else sample))
    coverage: list[str] = []
    stock_data: dict[str, _Stock] = {}
    rows: dict[str, PlusResult] = {}
    for i, ticker in enumerate(requested):
        if progress:
            progress(
                f"Checking {'fundamentals' if screening else 'iGrowth+ data'} "
                f"for {ticker} ({i + 1} of {len(requested)})",
                i,
                len(requested),
            )
        try:
            stock = _stock(
                source,
                ticker,
                benchmark,
                session,
                observed.date(),
                cutoff,
                cfg,
                allow_late_quote=latest_live,
                fill_from_sec=fill_from_sec,
            )
            stock_data[ticker] = stock
            rows[ticker] = stock.row
            if ticker in sample and any(r.code == "U-01_MISSING_DATA" for r in stock.row.universe):
                coverage.append(f"{ticker}: {stock.row.universe[0].reason}")
        except Exception as exc:
            logger.warning("iGrowth+ data unavailable", exc_info=True, extra={"ticker": ticker})
            rows[ticker] = PlusResult(ticker, error=str(exc))
            if ticker in sample:
                coverage.append(f"{ticker}: data retrieval failed")

    peers = [stock for stock in stock_data.values() if stock.eligible]
    eligible = [stock for stock in peers if not _has_failed(stock.row.knockouts)]
    source_name = "sec" if source.use_sec else "auto" if fill_from_sec else "yahoo"
    if benchmark is None:
        if progress:
            progress("Ranking fundamental results", len(requested), len(requested))
        for stock in eligible:
            _valuation_rank(stock, peers, cfg)  # among the stocks with data, not the whole sample
            stock.row.scorecard = score(
                stock.metrics, cfg, yahoo=not source.use_sec, fundamentals_only=True
            )
        quality = _tie_break(eligible)
        results = sorted(
            rows.values(),
            key=lambda row: (
                row.scorecard is None,
                -row.scorecard.score if row.scorecard else 0,
                -quality.get(row.ticker, 0),  # same score: the more profitable growth first
                row.ticker,
            ),
        )
        shortlist = [
            row.ticker
            for row in results
            if row.scorecard and row.scorecard.tier in ("PRIMARY", "SECONDARY")
        ][:max_results]
        return PlusRun(
            session,
            cfg["scoring"]["weights_version"],
            None,
            None,
            len(requested),
            None,
            coverage,
            sample,
            results,
            shortlist,
            cutoff,
            source_name,
            sample_prefilter=bool(cfg["universe"]["sample_prefilter"]),
            data_gaps=data_gaps(results),
        )

    if progress:
        progress("Scoring and checking entry setups", len(requested), len(requested))
    for stock in eligible:
        late_quote = source.use_sec and stock.row.snapshot_observed_at > cutoff
        reaction = None if late_quote else _reaction(stock, cfg)
        if reaction is not None:
            stock.metrics["earnings_reaction"] = reaction
        stock.row.scorecard = score(stock.metrics, cfg, yahoo=not source.use_sec, peer_ranks=False)
        if late_quote:
            stock.row.entry_reasons.append("QUOTE_OBSERVED_AFTER_CLOSE")
        else:
            _prepare_entries(stock, state, session, benchmark, cfg, reaction)
    next_session = sessions(session + timedelta(days=1), session + timedelta(days=10))[0].date()
    if progress:
        progress("Checking position sizes", len(requested), len(requested))
    fx = (
        _fx(source, session)
        if any(s.row.signal and not s.row.entry_reasons for s in eligible)
        else None
    )
    stale = observed >= datetime.combine(next_session, time(9, 30), NY)
    for stock in eligible:
        row, m = stock.row, stock.metrics
        if row.signal is not None:
            if stale:
                row.entry_reasons.append("SIGNAL_OPEN_ALREADY_PASSED")
            row.sizing = trade_size(
                row.signal,
                row.price,
                m["atr"],
                m["adv_value"],
                row.market_cap,
                row.industry,
                fx,
                cfg,
                opening_known=False,
            )
            if row.sizing.reason:
                row.entry_reasons.append(
                    "SIZING_MISSING_DATA"
                    if row.sizing.reason == "MISSING_DATA"
                    else row.sizing.reason
                )
        row.candidate = row.sizing is not None and row.sizing.shares > 0 and not row.entry_reasons

    primaries = [s.row for s in eligible if s.row.scorecard.tier == "PRIMARY"]
    primary_candidate = any(row.candidate for row in primaries)
    primary_unknown = any(
        any(code.endswith("_MISSING_DATA") for code in row.entry_reasons) for row in primaries
    )
    for stock in eligible:
        row = stock.row
        if row.scorecard.tier == "SECONDARY":
            if not cfg["scoring"]["allow_secondary_when_primary_empty"]:
                row.entry_reasons.append("SECONDARY_NOT_ENABLED")
            elif primary_candidate:
                row.entry_reasons.append("PRIMARY_SIGNAL_EXISTS")
            elif primary_unknown:
                row.entry_reasons.append("PRIMARY_SIGNAL_COVERAGE_MISSING_DATA")
            row.candidate = row.candidate and not row.entry_reasons
        if row.timing and row.timing.phase == "ENTRY" and not row.candidate:
            # ENTRY means a buy at the next opening: only a candidate can show it.
            row.timing = replace(row.timing, phase="EXPIRED" if stale else "BLOCKED")

    results = [rows[ticker] for ticker in requested]
    window = cfg["technical"]["base"]["max_lookback_days"] * 2
    for row in results:
        row.verdict = Verdict.BUY if row.candidate else Verdict.NO_BUY
        if stock := stock_data.get(row.ticker):
            base = detect_base(stock.daily, cfg)
            if base is not None:
                row.base = ChartBase(base.type, base.pivot, base.start, base.end)
            row.bars = close_bars(stock.daily, window)
    return PlusRun(
        session,
        cfg["scoring"]["weights_version"],
        state,
        breadth,
        len(requested),
        len(peers),
        index_coverage,
        {},
        results,
        [],
        cutoff,
        source_name,
        index_flags,
        data_gaps=data_gaps(results),
    )
