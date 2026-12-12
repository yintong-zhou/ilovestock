"""Daily disk cache in front of any MarketDataProvider (yfinance is rate-limited)."""

import dataclasses
import json
import math
import os
import uuid
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from ilovestock import market_calendar
from ilovestock.models import Fundamentals
from ilovestock.providers.base import HISTORY_PERIOD, MarketDataProvider

DEFAULT_CACHE_DIR = Path.home() / ".cache" / "ilovestock"


def session_tag(now: datetime) -> str:
    """New York date, with '-open' before the close: prices cached intraday lack today's bar,
    so they are refetched once the session closes."""
    return f"{now:%Y-%m-%d}" + ("-open" if now < market_calendar.session_close(now.date()) else "")


def _replace(path: Path, write) -> None:
    """Write next to the target, then swap: readers never see a half-written file."""
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")  # one per write, not per process
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _has_current_close(prices: pd.DataFrame, expected: date) -> bool:
    if prices.empty or not isinstance(prices.index, pd.DatetimeIndex) or "Close" not in prices:
        return False
    close = pd.to_numeric(prices["Close"].iloc[-1], errors="coerce")
    return prices.index[-1].date() == expected and math.isfinite(close) and close > 0


class CachedProvider:
    """Files are keyed by day: data is re-downloaded once per day.

    ponytail: old files are never pruned; add cleanup if the folder grows too much.
    """

    def __init__(self, inner: MarketDataProvider, cache_dir: Path = DEFAULT_CACHE_DIR):
        self.inner = inner
        self.dir = cache_dir

    def _path(self, ticker: str, kind: str, ext: str, tag: str | None = None) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        return self.dir / f"{tag or market_calendar.market_now().date()}_{ticker}_{kind}.{ext}"

    def history(self, ticker: str, period: str = HISTORY_PERIOD) -> pd.DataFrame:
        # own file per period: the screen's 1 year must never stand in for analyze's 2
        kind = "history" if period == HISTORY_PERIOD else f"history{period}"
        now = market_calendar.market_now()
        expected = market_calendar.last_closed_session(now)
        path = self._path(ticker, kind, "csv", session_tag(now))
        try:
            cached = pd.read_csv(path, index_col=0, parse_dates=True)
            if _has_current_close(cached, expected):
                return cached
        except (OSError, ValueError):
            pass
        df = self.inner.history(ticker, period)
        if _has_current_close(df, expected):
            _replace(path, df.to_csv)
        return df

    def fundamentals(self, ticker: str) -> Fundamentals:
        path = self._path(ticker, "fundamentals", "json")
        if path.exists():
            try:
                raw = json.loads(path.read_text())
                for k in ("next_earnings", "last_earnings", "fetched"):
                    if raw.get(k):
                        raw[k] = date.fromisoformat(raw[k])
                raw["quarter_ends"] = [date.fromisoformat(end) for end in raw["quarter_ends"]]
                return Fundamentals(**raw)
            except (ValueError, KeyError, TypeError):  # corrupt or older format: refetch
                pass
        f = self.inner.fundamentals(ticker)
        if not f.note:  # a failed fetch (e.g. Finviz 429) is retried, not kept for the day
            _replace(path, lambda p: p.write_text(json.dumps(dataclasses.asdict(f), default=str)))
        return f
