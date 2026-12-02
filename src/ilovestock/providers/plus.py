"""Market data for iGrowth+, with a separate cache."""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from itertools import islice
from pathlib import Path
from threading import Lock

import pandas as pd
import yfinance as yf

from ilovestock.market_calendar import session_close, sessions
from ilovestock.providers import finviz, proxies
from ilovestock.providers.base import HISTORY_PERIOD, DataError
from ilovestock.providers.cache import _replace
from ilovestock.providers.edgar import EdgarProvider, Quarter
from ilovestock.providers.yahoo import COLUMNS, MARKET_TZ, _num, drop_partial_bar, session_end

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
_SCREENER = "https://finviz.com/screener.ashx?v=111&f=geo_usa,cap_{}&o=-marketcap"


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
    eps_beat: bool | None = None
    revenue_beat: bool | None = None
    insider_net_buy: bool | None = None
    report_period_end: date | None = None
    observed_at: datetime | None = None
    revision_trends: dict[int, tuple[float | None, float | None]] = field(default_factory=dict)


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
        for key in ("next_earnings", "last_earnings", "report_period_end"):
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


def _earnings_dates(events: pd.DataFrame, calendar: dict, observed: pd.Timestamp) -> tuple:
    upcoming = set()
    reported = []
    for timestamp, event in events.iterrows():
        if not isinstance(timestamp, pd.Timestamp) or pd.isna(timestamp):
            continue
        actual = _num(event.get("Reported EPS"))
        if timestamp.tzinfo is None:
            if actual is not None and timestamp.date() < observed.date():
                reported.append((timestamp, None, actual, _num(event.get("EPS Estimate"))))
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
                if 0 < timestamp.hour < 9
                else None
            )
            reported.append((timestamp, after_close, actual, _num(event.get("EPS Estimate"))))
    reported.sort(key=lambda row: (row[0].date(), row[0].time()))
    last, after_close, actual, estimate = reported[-1] if reported else (None, None, None, None)
    last_date = last.date() if last is not None else None
    for item in calendar.get("Earnings Date") or []:
        announced = _date(item)
        if announced is not None and announced >= observed.date() and announced != last_date:
            upcoming.add(announced)
    return min(upcoming, default=None), last_date, after_close, actual, estimate


def _reported_period(history: pd.DataFrame, actual, estimate, last: date) -> date | None:
    periods = [
        _date(period)
        for period, rec in history.iterrows()
        if _num(rec.get("epsActual")) == actual and _num(rec.get("epsEstimate")) == estimate
    ]
    if len(periods) != 1 or periods[0] is None or not 0 < (last - periods[0]).days <= 120:
        return None
    return periods[0]


def _scheduled_close(day: date) -> datetime | None:
    return session_close(day) if len(sessions(day, day)) else None


def _last_closed_session(now: pd.Timestamp) -> date:
    calendar = sessions(now.date() - timedelta(days=10), now.date())
    last_day = calendar[-1].date()
    return last_day if session_close(last_day) <= now else calendar[-2].date()


class PlusSources:
    def __init__(self, user_agent: str, cache_dir: Path):
        self.dir = cache_dir
        self.edgar = EdgarProvider(user_agent, cache_dir / "edgar")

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
        path = self.dir / "samples" / f"{as_of}_{per_band}_{allow_micro}.json" if as_of else None
        with _SAMPLE_LOCK:
            cached = _json(path) if path else {}
            if cached and all(isinstance(t, str) and b in bands for t, b in cached.items()):
                return cached
            selected = {}
            for band in bands:
                if check_progress:
                    check_progress()
                for ticker, _ in islice(finviz.screener_rows(_SCREENER.format(band)), per_band):
                    if check_progress:
                        check_progress()
                    selected.setdefault(ticker, band)
            if path and selected:
                _write_json(path, selected)
            return selected

    def history(self, ticker: str) -> pd.DataFrame:
        symbol = _symbol(ticker)
        now = _now()
        close = _scheduled_close(now.date())
        intraday = "-open" if close is not None and now < close else ""
        path = self.dir / "history" / f"{now:%Y-%m-%d}{intraday}_{symbol}.csv"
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
            lambda: quote.history(period=HISTORY_PERIOD, auto_adjust=False, actions=True),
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
        return self.edgar.quarters(ticker, cutoff)

    def _vintage_dir(self, symbol: str, day: date) -> Path:
        return self.dir / "snapshots" / day.isoformat() / symbol

    def _cached_snapshot(self, symbol: str, day: date, cutoff: datetime) -> Snapshot | None:
        directory = self._vintage_dir(symbol, day)
        legacy = self.dir / "snapshots" / f"{day}_{symbol}.json"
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
        """Return the latest validated observation available by the equity signal close.

        Raw dated access can also capture a live observation for future runs. Historical
        requests and post-close evidence cannot seed the past with a present-day quote.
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
        estimates = None
        next_report = last = timing = period = beat = None
        finviz_quote = {}
        if instrument_type == "EQUITY" and listed:
            finviz_quote = (
                fetch("Finviz ownership", lambda: finviz.get_stock(ticker), yahoo=False) or {}
            )
            estimates = fetch("Yahoo estimates", quote.get_earnings_estimate)
            calendar = fetch("Yahoo calendar", lambda: quote.calendar) or {}
            events = fetch("Yahoo earnings dates", lambda: quote.get_earnings_dates(limit=8))
            next_report, last, timing, actual, estimate = _earnings_dates(
                events if events is not None else pd.DataFrame(), calendar, _now()
            )
            if last is not None and actual is not None and estimate is not None:
                report_history = fetch("Yahoo earnings history", quote.get_earnings_history)
                if report_history is not None:
                    period = _reported_period(report_history, actual, estimate, last)
                    beat = actual > estimate if period is not None else None

        observed_at = _now().to_pydatetime()
        if observed_at.date() != as_of:
            return Snapshot(), False
        eps1, eps2, growth, trend = _estimates(
            quote, estimates if estimates is not None else pd.DataFrame(), info, as_of
        )
        revision1, revision2 = trend.get(60, (None, None))
        result = Snapshot(
            **classification,
            next_earnings=next_report,
            last_earnings=last,
            last_earnings_after_close=timing,
            insider_ownership=_percent(finviz_quote, "Insider Own"),
            institutional_ownership=_percent(finviz_quote, "Inst Own"),
            institutional_change=_percent(finviz_quote, "Inst Trans", ownership=False),
            eps_fy1=eps1,
            eps_fy2=eps2,
            long_term_growth=growth,
            rev_fy1=revision1,
            rev_fy2=revision2,
            revision_trends=trend,
            report_period_end=period,
            eps_beat=beat,
            observed_at=observed_at,
        )
        return result, healthy
