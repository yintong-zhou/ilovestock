"""Market data for iGrowth+, with a separate cache."""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from itertools import islice
from pathlib import Path
from threading import Lock

import pandas as pd
import yfinance as yf

from ilovestock.market_calendar import session_close, sessions
from ilovestock.providers import finviz, proxies
from ilovestock.providers.base import HISTORY_PERIOD, DataError
from ilovestock.providers.cache import _replace
from ilovestock.providers.edgar import DilutedShares, EdgarProvider, Quarter
from ilovestock.providers.yahoo import COLUMNS, MARKET_TZ, _num, drop_partial_bar, session_end
from ilovestock.screener import GROWTH_OVER, ROE_OVER, _over

logger = logging.getLogger(__name__)
_OHLC = COLUMNS[:4]
_HISTORY_COLUMNS = [*COLUMNS, "Stock Splits"]
_CACHE_LOCK = Lock()
_SAMPLE_LOCK = Lock()
_US_EXCHANGES = {
    "NMS",
    "NGM",
    "NCM",
    "NYQ",
    "ASE",
    "PCX",
    "BTS",
    "NASDAQGS",
    "NASDAQGM",
    "NASDAQCM",
    "NYSE",
    "NYSE AMERICAN",
    "NYSE ARCA",
    "CBOE US",
}
_EXCLUDED_TYPES = {"MUTUALFUND": "FUND", "ETF": "ETF", "FUND": "FUND"}
_PERIODS = ("0y", "+1y")
_REVISION_DAYS = (7, 30, 60, 90)
# Covers 252 sessions and 52 completed weeks, and reaches the year-ago quarter that the
# Yahoo split check needs even while the latest report is about five months old.
_YAHOO_HISTORY_MONTHS = 18
_SEC_HISTORY_MONTHS = 24
_SCREENER = "https://finviz.com/screener.ashx?v=111&f=geo_usa,cap_{}{}&o=-marketcap"


@dataclass(frozen=True)
class Snapshot:
    sector: str | None = None
    industry: str | None = None
    instrument_type: str | None = None
    us_listing: bool | None = None
    next_earnings: date | None = None
    last_earnings: date | None = None
    last_earnings_after_close: bool | None = None
    insider_ownership: float | None = None
    institutional_ownership: float | None = None
    institutional_change: float | None = None
    rev_fy1: float | None = None
    rev_fy2: float | None = None
    eps_fy1: float | None = None
    eps_fy2: float | None = None
    long_term_growth: float | None = None
    insider_net_buy: bool | None = None
    observed_at: datetime | None = None
    revision_trends: dict[int, tuple[float | None, float | None]] = field(default_factory=dict)
    yahoo_financials: dict[str, float] = field(default_factory=dict)
    quarter_end: date | None = None
    year_ago_quarter_end: date | None = None


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz=MARKET_TZ)


def _symbol(ticker: str) -> str:
    ticker = ticker.upper().replace(".", "-")
    if not re.fullmatch(r"[A-Z0-9^=-]{1,20}", ticker):
        raise DataError(f"Unsupported symbol {ticker!r}")
    return ticker


def _text(value) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _date(value) -> date | None:
    if isinstance(value, datetime) and not pd.isna(value):
        return value.date()
    if isinstance(value, date) and not pd.isna(value):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, save) -> None:
    try:
        with _CACHE_LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            _replace(path, save)
    except OSError:
        logger.warning("Could not save iGrowth+ provider cache", exc_info=True)


def _write_json(path: Path, data: dict) -> None:
    _write(
        path,
        lambda tmp: tmp.write_text(
            json.dumps(data, default=str, allow_nan=False), encoding="utf-8"
        ),
    )


def _load_snapshot(path: Path, as_of: date) -> Snapshot | None:
    values = _json(path)
    try:
        timestamp = datetime.fromisoformat(values["observed_at"])
        if not timestamp.tzinfo or pd.Timestamp(timestamp).tz_convert(MARKET_TZ).date() != as_of:
            return None
        if not _text(values.get("instrument_type")) or type(values.get("us_listing")) is not bool:
            return None
        values["observed_at"] = timestamp
        for key in ("eps_beat", "revenue_beat", "report_period_end"):
            values.pop(key, None)  # Snapshots written before the post-earnings score.
        for key in ("next_earnings", "last_earnings", "quarter_end", "year_ago_quarter_end"):
            values[key] = _date(values.get(key))
        values["revision_trends"] = {
            int(k): tuple(v) for k, v in values.get("revision_trends", {}).items()
        }
        return Snapshot(**values)
    except (KeyError, TypeError, ValueError):
        return None


def _classification(info: dict) -> tuple[str | None, bool | None]:
    exchange = _text(info.get("exchange")) or _text(info.get("fullExchangeName"))
    listed = exchange.upper() in _US_EXCHANGES if exchange is not None else None
    kind = (_text(info.get("quoteType")) or "").upper()
    if kind in _EXCLUDED_TYPES:
        return _EXCLUDED_TYPES[kind], listed
    if kind in {"INDEX", "FUTURE", "OPTION", "CURRENCY", "CRYPTOCURRENCY"}:
        return kind, listed
    if kind != "EQUITY":
        return None, listed

    industry = (_text(info.get("industry")) or "").casefold()
    name = (_text(info.get("longName")) or _text(info.get("shortName")) or "").casefold()
    if industry == "shell companies":
        return "SPAC_PRE_MERGER", listed
    if re.search(r"\b(preferred (?:stock|shares|securities)|preference shares)\b", name):
        return "PREFERRED", listed
    if re.search(r"\bwarrants?\b", name):
        return "WARRANT", listed
    return (kind if industry else None), listed


def _percent(quote: dict, key: str, *, ownership: bool = True) -> float | None:
    value = quote.get(key)
    if not isinstance(value, str) or not value.strip().endswith("%"):
        return None
    percent = _num(value.strip()[:-1])
    # Reported institutional holdings can exceed 100% in an aggregated feed.
    if percent is None or (ownership and percent < 0) or (key == "Insider Own" and percent > 100):
        return None
    return percent / 100


def _yahoo_financials(info: dict) -> dict[str, float]:
    fields = {
        "market_cap": "marketCap",
        "roe": "returnOnEquity",
        "ev_sales": "enterpriseToRevenue",
    }
    if info.get("financialCurrency") == "USD":
        fields.update(
            cash="totalCash",
            debt="totalDebt",
            ebitda="ebitda",
            cfo="operatingCashflow",
            fcf="freeCashflow",
        )
    return {
        key: value for key, name in fields.items() if (value := _num(info.get(name))) is not None
    }


def _year_over_year(statement) -> tuple[dict[str, float], date | None, date | None]:
    """Revenue, EPS and diluted shares: latest quarter and the same quarter a year earlier.

    Also returns both quarter ends: the latest one ties an earnings reaction to the score.
    """
    if not isinstance(statement, pd.DataFrame) or statement.empty:
        return {}, None, None
    statement = statement.set_axis(pd.to_datetime(statement.columns, errors="coerce"), axis=1)
    ends = sorted((end for end in statement.columns if not pd.isna(end)), reverse=True)
    # 52/53-week fiscal years put the year-ago quarter between 364 and 371 days back.
    prior = next((end for end in ends[1:] if 350 <= (ends[0] - end).days <= 380), None)
    if prior is None:
        return {}, ends[0].date() if ends else None, None
    values = {}
    for key, names in (
        ("revenue", ("Total Revenue",)),
        ("eps", ("Diluted EPS", "Basic EPS")),
        ("shares", ("Diluted Average Shares", "Basic Average Shares")),
    ):
        for name in names:
            latest, year_ago = (
                _num(statement.at[name, end]) if name in statement.index else None
                for end in (ends[0], prior)
            )
            if latest is not None and year_ago is not None:
                values |= {f"{key}_latest": latest, f"{key}_year_ago": year_ago}
                break
    return values, ends[0].date(), prior.date()


def _raw_number(item: dict, key: str) -> float | None:
    value = item.get(key)
    return _num(value.get("raw")) if isinstance(value, dict) else None


def _estimates(ticker, estimates: pd.DataFrame, info: dict, as_of: date) -> tuple:
    # yfinance 1.7 exposes the revision values but omits their fiscal end dates from
    # the DataFrame. Read the labelled source rows populated by get_earnings_estimate.
    payload = getattr(getattr(ticker, "_analysis", None), "_earnings_trend", None) or []
    by_period = {item.get("period"): item for item in payload if isinstance(item, dict)}
    averages = []
    for period in _PERIODS:
        row = estimates.loc[period] if period in estimates.index else pd.Series(dtype=float)
        currency = _text(row.get("currency")) or info.get("financialCurrency")
        analyst_count = _num(row.get("numberOfAnalysts"))
        fiscal_end = _date(by_period.get(period, {}).get("endDate"))
        same_year = fiscal_end is None or fiscal_end >= as_of
        has_analysts = analyst_count is not None and analyst_count > 0
        averages.append(
            _num(row.get("avg")) if currency == "USD" and same_year and has_analysts else None
        )

    trend = {}
    current_fiscal_end = _date(by_period.get("0y", {}).get("endDate"))
    # A full retail fiscal year can be 52 weeks. Do not compare relative
    # horizons across its earliest potentially different fiscal year.
    boundary = current_fiscal_end - timedelta(weeks=52) if current_fiscal_end else None
    for days in _REVISION_DAYS:
        if boundary is None or as_of - timedelta(days=days) <= boundary:
            continue
        revisions = []
        for period, average in zip(_PERIODS, averages, strict=True):
            item = by_period.get(period, {})
            end = _date(item.get("endDate"))
            data = item.get("epsTrend")
            revision = None
            if average is not None and end and end >= as_of and isinstance(data, dict):
                previous = _raw_number(data, f"{days}daysAgo")
                current = _raw_number(data, "current")
                if current is not None and previous not in (None, 0):
                    revision = _num(current / previous - 1)
            revisions.append(revision)
        if revisions != [None, None]:
            trend[days] = tuple(revisions)
    growth = _raw_number(by_period.get("+5y", {}), "growth")
    return averages[0], averages[1], growth, trend


def _earnings_dates(
    events: pd.DataFrame, calendar: dict, observed: pd.Timestamp
) -> tuple[date | None, date | None, bool | None]:
    upcoming = set()
    reported = []
    for timestamp, event in events.iterrows():
        if not isinstance(timestamp, pd.Timestamp) or pd.isna(timestamp):
            continue
        actual = _num(event.get("Reported EPS"))
        if timestamp.tzinfo is None:
            if actual is not None and timestamp.date() < observed.date():
                reported.append((timestamp, None))
            elif actual is None and timestamp.date() >= observed.date():
                upcoming.add(timestamp.date())
            continue
        timestamp = timestamp.tz_convert(MARKET_TZ)
        if timestamp > observed and actual is None:
            upcoming.add(timestamp.date())
        elif timestamp <= observed and actual is not None:
            close = _scheduled_close(timestamp.date())
            after_close = (
                True
                if close is not None and timestamp >= close
                else False
                if time(0) < timestamp.time() < time(9, 30)
                else None
            )
            reported.append((timestamp, after_close))
    reported.sort(key=lambda row: (row[0].date(), row[0].time()))
    last, after_close = reported[-1] if reported else (None, None)
    last_date = last.date() if last is not None else None
    for item in calendar.get("Earnings Date") or []:
        announced = _date(item)
        if announced is not None and announced >= observed.date() and announced != last_date:
            upcoming.add(announced)
    return min(upcoming, default=None), last_date, after_close


def _scheduled_close(day: date) -> datetime | None:
    return session_close(day) if len(sessions(day, day)) else None


def _last_closed_session(now: pd.Timestamp) -> date:
    calendar = sessions(now.date() - timedelta(days=10), now.date())
    last_day = calendar[-1].date()
    return last_day if session_close(last_day) <= now else calendar[-2].date()


def _history_months(rules: dict) -> int:
    t = rules["technical"]
    base = t["base"]
    setup_days = t["pullback"]["window_days"] + max(
        t["volume_avg_days"] + 1,
        5 * (t["donchian_entry_weeks"] + 1),
        base["max_lookback_days"] + base["prior_advance_max_days"] + base["atr_days"],
    )
    bars = max(
        rules["universe"]["adv_days"] + 1,
        rules["regime"]["index_sma_days"],
        t["trend_long_days"] + t["trend_slope_days"],
        t["trend_short_days"],
        t["near_high_days"],
        t["rs_lookback_days"] + 1,
        t["sector_return_days"] + 1,
        t["atr_days"] + 1,
        2 * t["adx_period"],
        setup_days,
    )
    # Allow a spare month for holiday sessions and the current incomplete week.
    return max(_YAHOO_HISTORY_MONTHS, (bars + 19) // 20 + 1, (t["rs_line_sma_weeks"] + 3) // 4 + 1)


PRICE_OVER = (1, 2, 3, 4, 5, 7, 10, 15, 20, 30, 40, 50)  # sh_price_o* options on Finviz
PEG_UNDER = (1, 2, 3)  # fa_peg_u* options on Finviz


def _pct(x: float) -> float:
    return round(x * 100, 6)  # 0.29 * 100 must not become 28.999...


def sample_filters(rules: dict | None) -> str:
    """Finviz filters of the sample ('' = off): the fundamental thresholds of the scorecard.

    Loosest bucket for each, like the Picking prefilter. Finviz has no ROIC filter: ROI stands in
    (Q-01 partial level). Not filtered: net debt/EBITDA, dilution, FCF (no Finviz equivalent).
    """
    if not (rules or {}).get("universe", {}).get("sample_prefilter"):
        return ""
    g, s, u = rules["growth"], rules["scoring"], rules["universe"]
    found = [
        ("fa_salesqoq_o", _over(GROWTH_OVER, _pct(g["sales_min"]))),
        ("fa_epsqoq_o", _over(GROWTH_OVER, _pct(g["eps_min"]))),
        ("fa_roi_o", _over(ROE_OVER, _pct(s["roic_partial"]))),
        ("fa_peg_u", min((x for x in PEG_UNDER if x >= s["peg_partial"]), default=None)),
        ("sh_price_o", _over(PRICE_OVER, u["min_price"])),
    ]
    return "".join(f",{code}{x:g}" for code, x in found if x is not None)


class PlusSources:
    def __init__(
        self,
        user_agent: str,
        cache_dir: Path,
        *,
        rules: dict | None = None,
        use_sec: bool | None = None,
    ):
        self.dir = cache_dir
        self._use_sec = bool(user_agent) if use_sec is None else use_sec
        self.edgar = None
        if self._use_sec or user_agent:
            try:
                self.edgar = EdgarProvider(user_agent, cache_dir / "edgar")
            except ValueError:
                if self._use_sec:
                    raise
                logger.warning("iGrowth+ KO-03 fallback requires a valid SEC EDGAR contact")
        self._months = _history_months(rules) if rules is not None else _YAHOO_HISTORY_MONTHS
        self._filters = sample_filters(rules)

    @property
    def use_sec(self) -> bool:
        return self._use_sec

    def sample(
        self,
        per_band: int,
        allow_micro: bool,
        as_of: date | None = None,
        *,
        check_progress: Callable[[], None] | None = None,
    ) -> dict[str, str]:
        """The highest-cap Finviz rows per class for the caller's current closed session."""
        bands = (["micro"] if allow_micro else []) + ["small", "mid", "large", "mega"]
        tag = self._filters.replace(",", "_")  # a filtered sample is another cache file
        name = f"{as_of}_{per_band}_{allow_micro}{tag}.json"
        path = self.dir / "samples" / name if as_of else None
        with _SAMPLE_LOCK:
            cached = _json(path) if path else {}
            if cached and all(isinstance(t, str) and b in bands for t, b in cached.items()):
                return cached
            selected = {}
            for band in bands:
                if check_progress:
                    check_progress()
                url = _SCREENER.format(band, self._filters)
                try:
                    for ticker, _ in islice(finviz.screener_rows(url), per_band):
                        if check_progress:
                            check_progress()
                        selected.setdefault(ticker, band)
                except finviz.FinvizError as exc:
                    # ponytail: a band with no match is normal when filtered, but Finviz raises the
                    # same error for a changed page; an all-empty sample still fails in run_plus.
                    if not self._filters or not str(exc).startswith("no rows"):
                        raise
                    logger.warning("No stock in the %s band matches the filters", band)
            if path and selected:
                _write_json(path, selected)
            return selected

    def history(self, ticker: str) -> pd.DataFrame:
        symbol = _symbol(ticker)
        now = _now()
        close = _scheduled_close(now.date())
        intraday = "-open" if close is not None and now < close else ""
        if self.use_sec and self._months <= _SEC_HISTORY_MONTHS:
            window, history_dir = {"period": HISTORY_PERIOD}, "history"
        else:
            start = pd.Timestamp(now.date()) - pd.DateOffset(months=self._months)
            window, history_dir = {"start": start.date().isoformat()}, f"history-{self._months}mo"
        path = self.dir / history_dir / f"{now:%Y-%m-%d}{intraday}_{symbol}.csv"
        try:
            cached = pd.read_csv(path, index_col=0, parse_dates=True)
            if (
                not cached.empty
                and isinstance(cached.index, pd.DatetimeIndex)
                and cached.index.is_monotonic_increasing
                and set(_HISTORY_COLUMNS).issubset(cached.columns)
            ):
                return cached
        except (OSError, ValueError):
            pass
        quote = yf.Ticker(symbol)
        daily = proxies.call_yahoo(
            lambda: quote.history(**window, auto_adjust=False, actions=True),
            pd.DataFrame(),
            ticker=ticker,
        )
        meta = quote.history_metadata or {}
        if daily.empty or not all(column in daily for column in _OHLC):
            raise DataError(f"{ticker}: no prices from Yahoo")
        if meta.get("currency") != "USD":
            raise DataError(f"{ticker}: Yahoo quote currency is not USD")
        daily = daily.dropna(subset=_OHLC).copy()
        daily.index = pd.DatetimeIndex(daily.index).tz_localize(None).normalize()
        daily = daily[~daily.index.duplicated(keep="last")].sort_index()
        provider_close = session_end(meta)
        if provider_close is not None and provider_close.date() == now.date():
            close = min(close, provider_close) if close is not None else provider_close
        daily = drop_partial_bar(daily, now, close).reindex(columns=_HISTORY_COLUMNS)
        if daily.empty:
            raise DataError(f"{ticker}: no complete daily bar from Yahoo")
        _write(path, daily.to_csv)
        return daily

    def quarters(self, ticker: str, cutoff: date) -> list[Quarter]:
        return self.edgar.quarters(ticker, cutoff) if self.edgar else []

    def diluted_shares(
        self, ticker: str, cutoff: date, period_end: date | None
    ) -> DilutedShares | None:
        if self.edgar is None:
            return None
        try:
            return self.edgar.diluted_shares(ticker, cutoff, period_end)
        except (DataError, OSError):
            logger.warning(
                "iGrowth+ SEC EDGAR KO-03 fallback unavailable",
                exc_info=True,
                extra={"ticker": ticker},
            )
            return None

    @property
    def _snapshot_dir(self) -> Path:
        # v2 adds the quarterly statement fields: older same-day files would hide them.
        return self.dir / ("snapshots" if self.use_sec else "yahoo-snapshots-v2")

    def _vintage_dir(self, symbol: str, day: date) -> Path:
        return self._snapshot_dir / day.isoformat() / symbol

    def _cached_snapshot(self, symbol: str, day: date, cutoff: datetime) -> Snapshot | None:
        directory = self._vintage_dir(symbol, day)
        legacy = self._snapshot_dir / f"{day}_{symbol}.json"
        snapshots = (_load_snapshot(path, day) for path in (legacy, *directory.glob("*.json")))
        return max(
            (s for s in snapshots if s is not None and s.observed_at <= cutoff),
            key=lambda s: s.observed_at,
            default=None,
        )

    def _capture_snapshot(
        self, ticker: str, symbol: str, now: pd.Timestamp, cached: Snapshot | None
    ) -> tuple[Snapshot, bool]:
        day = now.date()
        close = _scheduled_close(day)
        if cached is not None and (close is None or now < close or cached.observed_at >= close):
            return cached, True
        result, healthy = self._observe(ticker, symbol, day)
        if result.observed_at is None:
            return cached or Snapshot(), cached is not None
        valid = healthy and result.instrument_type is not None and result.us_listing is not None
        if valid:
            stamp = result.observed_at.strftime("%H%M%S%f%z")
            _write_json(self._vintage_dir(symbol, day) / f"{stamp}.json", asdict(result))
        return result, valid

    def snapshot(self, ticker: str, as_of: date, *, cutoff: datetime | None = None) -> Snapshot:
        """Return quote data for the current run or a cached historical observation.

        Yahoo live runs may use a quote observed after the last daily close.
        SEC and historical evaluations keep the signal-close cutoff.
        """
        now = _now()
        symbol = _symbol(ticker)
        if cutoff is None:
            cached = self._cached_snapshot(symbol, as_of, now)
            if as_of == now.date():
                return self._capture_snapshot(ticker, symbol, now, cached)[0]
            return cached or Snapshot()

        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError("iGrowth+ snapshot cutoff must be timezone aware")
        cutoff = pd.Timestamp(cutoff).tz_convert(MARKET_TZ)
        through = min(cutoff, now)
        day = cutoff.date()
        prior_session = sessions(day - timedelta(days=10), day - timedelta(days=1))[-1].date()
        lookup = min(as_of, day, through.date())
        chosen = None
        while lookup >= prior_session:
            chosen = self._cached_snapshot(symbol, lookup, through)
            if chosen is not None:
                break
            lookup -= timedelta(days=1)

        if as_of == now.date() and cutoff == session_close(_last_closed_session(now)):
            current = self._cached_snapshot(symbol, as_of, now)
            try:
                latest, valid = self._capture_snapshot(ticker, symbol, now, current)
            except DataError:
                return chosen or Snapshot()
            if (
                not self.use_sec
                and latest.instrument_type is not None
                and latest.us_listing is not None
            ):
                return latest
            if (
                valid
                and latest.observed_at is not None
                and latest.observed_at <= through
                and (chosen is None or latest.observed_at > chosen.observed_at)
            ):
                chosen = latest
        return chosen or Snapshot()

    def _observe(self, ticker: str, symbol: str, as_of: date) -> tuple[Snapshot, bool]:
        quote = yf.Ticker(symbol)
        healthy = True

        def fetch(label, read, yahoo=True):
            nonlocal healthy
            try:  # Finviz reads are proxied by finviz.get_stock itself
                return proxies.call_yahoo(read, None, ticker=ticker) if yahoo else read()
            except Exception:  # Provider failures are isolated to the affected fields.
                healthy = False
                logger.warning(
                    "iGrowth+ %s unavailable", label, exc_info=True, extra={"ticker": ticker}
                )
                return None

        info = fetch("Yahoo classification", lambda: quote.info) or {}
        if not info:
            raise DataError(f"{ticker}: Yahoo classification unavailable")
        instrument_type, listed = _classification(info)
        classification = {
            "sector": _text(info.get("sector")),
            "industry": _text(info.get("industry")),
            "instrument_type": instrument_type,
            "us_listing": listed,
        }
        estimates = statement = None
        next_report = last = timing = None
        finviz_quote = {}
        if instrument_type == "EQUITY" and listed:
            if self.use_sec:
                finviz_quote = (
                    fetch("Finviz ownership", lambda: finviz.get_stock(ticker), yahoo=False) or {}
                )
            else:
                statement = fetch("Yahoo quarterly income", lambda: quote.quarterly_income_stmt)
            estimates = fetch("Yahoo estimates", quote.get_earnings_estimate)
            calendar = fetch("Yahoo calendar", lambda: quote.calendar) or {}
            events = fetch("Yahoo earnings dates", lambda: quote.get_earnings_dates(limit=8))
            next_report, last, timing = _earnings_dates(
                events if events is not None else pd.DataFrame(), calendar, _now()
            )

        observed_at = _now().to_pydatetime()
        if observed_at.date() != as_of:
            return Snapshot(), False
        eps1, eps2, growth, trend = _estimates(
            quote, estimates if estimates is not None else pd.DataFrame(), info, as_of
        )
        revision1, revision2 = trend.get(60, (None, None))
        quarterly, quarter_end, year_ago = _year_over_year(statement)
        result = Snapshot(
            **classification,
            next_earnings=next_report,
            last_earnings=last,
            last_earnings_after_close=timing,
            insider_ownership=(
                _percent(finviz_quote, "Insider Own")
                if self.use_sec
                else _num(info.get("heldPercentInsiders"))
            ),
            institutional_ownership=(
                _percent(finviz_quote, "Inst Own")
                if self.use_sec
                else _num(info.get("heldPercentInstitutions"))
            ),
            institutional_change=_percent(finviz_quote, "Inst Trans", ownership=False),
            eps_fy1=eps1,
            eps_fy2=eps2,
            long_term_growth=growth,
            rev_fy1=revision1,
            rev_fy2=revision2,
            revision_trends=trend,
            observed_at=observed_at,
            yahoo_financials={} if self.use_sec else _yahoo_financials(info) | quarterly,
            quarter_end=quarter_end,
            year_ago_quarter_end=year_ago,
        )
        return result, healthy
