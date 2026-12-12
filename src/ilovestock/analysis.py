"""One ticker end to end: data -> criteria -> trade plan -> verdict. Shared by CLI and API."""

import logging
import math
from collections.abc import Callable
from datetime import date

import pandas as pd

from ilovestock import market_calendar
from ilovestock.config import Config
from ilovestock.models import Bar, CriterionResult, Fundamentals, TickerAnalysis, Verdict
from ilovestock.providers.base import BENCHMARK, DataError, MarketDataProvider
from ilovestock.quality import quality
from ilovestock.rules.earnings import earnings, post_earnings
from ilovestock.rules.fundamental import fundamental
from ilovestock.rules.technical import technical
from ilovestock.rules.trade_plan import trade_plan
from ilovestock.rules.verdict import verdict

logger = logging.getLogger(__name__)
# progress(text, done, total): what is running and how far; total 0 = not known yet
Progress = Callable[[str, int, int], None]


def checked_fundamentals(provider: MarketDataProvider, ticker: str) -> Fundamentals:
    fund = provider.fundamentals(ticker)
    if fund.note:
        raise DataError(fund.note)
    return fund


def _require_close(close: pd.Series, ticker: str, expected: date) -> None:
    if close.empty:
        raise DataError(f"{ticker}: no closing price for {expected}")
    latest = close.index[-1].date()
    if latest != expected:
        raise DataError(f"{ticker}: latest closing price is from {latest}, expected {expected}")
    if not math.isfinite(close.iloc[-1]) or close.iloc[-1] <= 0:
        raise DataError(f"{ticker}: invalid closing price for {expected}")


def close_bars(daily: pd.DataFrame, limit: int) -> list[Bar]:
    closes = daily["Close"].dropna()
    return [
        Bar(day.date(), float(close))
        for day, close in closes.iloc[-limit:].items()
        if math.isfinite(close)
    ]


def fundamental_checks(
    fund: Fundamentals, daily: pd.DataFrame, cfg: Config, today: date
) -> tuple[list[CriterionResult], CriterionResult]:
    """Fundamental + next-earnings criteria: same judgment for analyze and screen."""
    source = fund.sources.get("next_earnings", "")
    return fundamental(fund, daily, cfg), earnings(fund.next_earnings, today, source)


def analyze(
    ticker: str,
    provider: MarketDataProvider,
    bench_close: pd.Series,
    cfg: Config,
    today: date,
    allow_missing: bool = False,
    *,
    expected_session: date | None = None,
) -> TickerAnalysis:
    try:
        expected = expected_session or market_calendar.last_closed_session(
            market_calendar.market_now()
        )
        daily = provider.history(ticker)
        _require_close(daily["Close"], ticker, expected)
        _require_close(bench_close, BENCHMARK, expected)
        fund = checked_fundamentals(provider, ticker)
    except Exception as e:  # unofficial sources: report per ticker, keep going
        logger.warning("Data error", exc_info=True, extra={"ticker": ticker})
        return TickerAnalysis(ticker, Verdict.NO_BUY, [f"Data error: {e}"], error=str(e))

    try:
        fund_results, earn = fundamental_checks(fund, daily, cfg, today)
        last_source = fund.sources.get("last_earnings", "")
        tech_results = technical(daily, bench_close) + [
            post_earnings(fund.last_earnings, fund.last_earnings_amc, daily, last_source)
        ]
        plan = trade_plan(daily, cfg)
        v, reasons = verdict(fund_results, tech_results, earn, plan, allow_missing)
        q = quality(fund)
        bars = close_bars(daily, 130)
    except Exception as e:  # malformed data: this ticker fails, not the benchmark or the run
        logger.error("Analysis error", exc_info=True, extra={"ticker": ticker})
        msg = f"{type(e).__name__}: {e}"
        return TickerAnalysis(ticker, Verdict.NO_BUY, [f"Analysis error: {msg}"], error=msg)
    return TickerAnalysis(
        ticker=ticker,
        verdict=v,
        reasons=reasons,
        fundamental=fund_results,
        technical=tech_results,
        earnings=earn,
        plan=plan,
        data_date=daily.index[-1].date(),
        price=round(float(daily["Close"].iloc[-1]), 2),
        fundamentals_date=fund.fetched,
        quality=q,
        bars=bars,
    )


def analyze_many(
    tickers: list[str],
    provider: MarketDataProvider,
    cfg: Config,
    today: date,
    allow_missing: bool = False,
    progress: Progress | None = None,
) -> list[TickerAnalysis]:
    """Fetch the benchmark once, then analyze each ticker.

    Only a benchmark failure raises: each ticker's errors are reported in its result.
    """
    n = len(tickers)
    if progress:
        progress("Loading the S&P 500 benchmark", 0, n)
    expected = market_calendar.last_closed_session(market_calendar.market_now())
    bench = provider.history(BENCHMARK)["Close"]
    _require_close(bench, BENCHMARK, expected)
    results = []
    for i, t in enumerate(tickers):
        if progress:
            progress(f"Analyzing {t} ({i + 1} of {n})", i, n)
        results.append(
            analyze(t, provider, bench, cfg, today, allow_missing, expected_session=expected)
        )
    return results
