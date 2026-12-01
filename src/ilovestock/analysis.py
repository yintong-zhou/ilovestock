"""One ticker end to end: data -> criteria -> trade plan -> verdict. Shared by CLI and API."""

import logging
from collections.abc import Callable
from datetime import date

import pandas as pd

from ilovestock.config import Config
from ilovestock.course import selection as course_selection
from ilovestock.course import technical_and_plan
from ilovestock.models import CriterionResult, Fundamentals, TickerAnalysis, Verdict
from ilovestock.providers.base import BENCHMARK, MarketDataProvider
from ilovestock.quality import quality
from ilovestock.rules.earnings import earnings, post_earnings
from ilovestock.rules.fundamental import fundamental
from ilovestock.rules.technical import technical
from ilovestock.rules.trade_plan import trade_plan
from ilovestock.rules.verdict import verdict

logger = logging.getLogger(__name__)
# progress(text, done, total): what is running and how far; total 0 = not known yet
Progress = Callable[[str, int, int], None]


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
    course: dict | None = None,
) -> TickerAnalysis:
    try:
        daily = provider.history(ticker)
        fund = provider.fundamentals(ticker)
    except Exception as e:  # unofficial sources: report per ticker, keep going
        logger.warning("Data error", exc_info=True, extra={"ticker": ticker})
        return TickerAnalysis(ticker, Verdict.NO_BUY, [f"Data error: {e}"], error=str(e))

    try:
        if course is None:
            fund_results, earn = fundamental_checks(fund, daily, cfg, today)
            next_source = fund.sources.get("next_earnings", "")
            tech_results = technical(daily, bench_close) + [
                post_earnings(fund.last_earnings, fund.last_earnings_amc, daily, next_source)
            ]
            plan = trade_plan(daily, cfg)
        else:
            fund_results, earn = course_selection(fund, daily, cfg, today, course)
            tech_results, plan = technical_and_plan(daily, bench_close, cfg, course)
        v, reasons = verdict(fund_results, tech_results, earn, plan, allow_missing)
        q = quality(fund)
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
    )


def analyze_many(
    tickers: list[str],
    provider: MarketDataProvider,
    cfg: Config,
    today: date,
    allow_missing: bool = False,
    progress: Progress | None = None,
    *,
    course: dict | None = None,
) -> list[TickerAnalysis]:
    """Fetch the benchmark once, then analyze each ticker.

    Only a benchmark failure raises: each ticker's errors are reported in its result.
    """
    n = len(tickers)
    if progress:
        progress("Loading the S&P 500 benchmark", 0, n)
    bench = provider.history(BENCHMARK)["Close"]
    results = []
    for i, t in enumerate(tickers):
        if progress:
            progress(f"Analyzing {t} ({i + 1} of {n})", i, n)
        results.append(analyze(t, provider, bench, cfg, today, allow_missing, course=course))
    return results
