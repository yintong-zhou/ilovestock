"""yfinance provider: prices, quarterly financials, next earnings date. Unofficial source."""

import logging
import math
from datetime import date, time

import pandas as pd
import yfinance as yf

from ilovestock import market_calendar
from ilovestock.models import Fundamentals
from ilovestock.providers import proxies
from ilovestock.providers.base import HISTORY_PERIOD, DataError

COLUMNS = ["Open", "High", "Low", "Close", "Volume", "Dividends"]
MARKET_TZ = "America/New_York"
logger = logging.getLogger(__name__)


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _row(stmt: pd.DataFrame, *names: str) -> list[float | None]:
    """First existing row among names, most recent quarter first."""
    for name in names:
        if name in stmt.index:
            return [_num(v) for v in stmt.loc[name]]
    return []


def earnings_dates(
    events: pd.DataFrame, calendar: dict, observed: pd.Timestamp
) -> tuple[date | None, date | None, bool | None]:
    """Use actual reported EPS to identify the last release, separately from future dates."""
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
            day = timestamp.date()
            is_session = len(market_calendar.sessions(day, day)) > 0
            close = market_calendar.session_close(day) if is_session else None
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
        if not isinstance(item, (str, date)):
            continue
        announced = pd.to_datetime(item, errors="coerce")
        if not pd.isna(announced):
            day = announced.date()
            if day >= observed.date() and day != last_date:
                upcoming.add(day)
    return min(upcoming, default=None), last_date, after_close


def session_end(metadata: dict) -> pd.Timestamp | None:
    """Today's regular close from Yahoo (13:00 on early-close days), New York time."""
    end = ((metadata or {}).get("currentTradingPeriod") or {}).get("regular", {}).get("end")
    if end is None:
        return None
    # yfinance 1.7 gives a tz-aware Timestamp; the raw Yahoo API gives epoch seconds
    ts = pd.Timestamp(end, unit="s") if isinstance(end, int | float) else pd.Timestamp(end)
    return (ts if ts.tzinfo else ts.tz_localize("UTC")).tz_convert(MARKET_TZ)


def drop_partial_bar(
    df: pd.DataFrame, now: pd.Timestamp, close: pd.Timestamp | None = None
) -> pd.DataFrame:
    """Drop today's bar while the session is still open: the method uses end-of-day data.

    `now` is New York time; `close` is today's session end when Yahoo gives it.
    """
    if not len(df) or df.index[-1].date() != now.date():
        return df
    if close is not None and close.date() == now.date():
        still_open = now < close
    else:
        still_open = now < market_calendar.session_close(now.date())
    return df.iloc[:-1] if still_open else df


class YahooProvider:
    def history(self, ticker: str, period: str = HISTORY_PERIOD) -> pd.DataFrame:
        t = yf.Ticker(ticker)
        df = proxies.call_yahoo(
            lambda: t.history(period=period, auto_adjust=True), pd.DataFrame(), ticker=ticker
        )
        if df.empty:
            raise DataError(f"{ticker}: no prices from Yahoo")
        # thresholds and the S&P 500 benchmark are in USD: other currencies would mix units
        meta = t.history_metadata or {}
        currency = meta.get("currency")
        if currency != "USD":
            raise DataError(f"{ticker}: quoted in {currency or 'unknown currency'}, not USD")
        df = df.dropna(subset=["Open", "High", "Low", "Close"])  # incomplete rows = missing data
        df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
        df = drop_partial_bar(df, pd.Timestamp(market_calendar.market_now()), session_end(meta))
        if df.empty:
            raise DataError(f"{ticker}: no complete daily bar from Yahoo")
        return df.reindex(columns=COLUMNS)

    def fundamentals(self, ticker: str) -> Fundamentals:
        t = yf.Ticker(ticker)
        stmt = proxies.call_yahoo(lambda: t.quarterly_income_stmt, pd.DataFrame(), ticker=ticker)
        ends = pd.to_datetime(stmt.columns, errors="coerce")
        stmt = stmt.loc[:, ~ends.isna()].set_axis(ends.dropna().normalize(), axis=1)
        stmt = stmt.loc[:, ~stmt.columns.duplicated()].sort_index(axis=1, ascending=False)
        info = proxies.call_yahoo(lambda: t.info, {}, ticker=ticker) or {}
        roe = _num(info.get("returnOnEquity"))
        inst = _num(info.get("heldPercentInstitutions"))
        calendar = proxies.call_yahoo(lambda: t.calendar, {}, ticker=ticker)
        try:
            events = proxies.call_yahoo(lambda: t.get_earnings_dates(limit=8), None, ticker=ticker)
        except Exception:
            logger.warning(
                "Yahoo earnings history unavailable", exc_info=True, extra={"ticker": ticker}
            )
            events = None
        next_report, last, after_close = earnings_dates(
            events if isinstance(events, pd.DataFrame) else pd.DataFrame(),
            calendar or {},
            pd.Timestamp(market_calendar.market_now()),
        )
        return Fundamentals(
            sales=_row(stmt, "Total Revenue", "Operating Revenue"),  # Yahoo omits Total at times
            eps=_row(stmt, "Diluted EPS", "Basic EPS"),
            operating_income=_row(stmt, "Operating Income"),
            roe_pct=None if roe is None else roe * 100,
            market_cap=_num(info.get("marketCap")),
            next_earnings=next_report,
            last_earnings=last,
            last_earnings_amc=after_close,
            inst_own_pct=None if inst is None else inst * 100,
            quarter_ends=list(stmt.columns.date),
        )
