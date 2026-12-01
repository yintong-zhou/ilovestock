"""Calendar and setup freshness for the course's weekly breakout."""

from csv import DictReader
from datetime import date, datetime

import pandas as pd
import pytest

from ilovestock.config import load
from ilovestock.course import technical_and_plan
from ilovestock.export import to_csv
from ilovestock.models import Status, TickerAnalysis, TradePlan, Verdict
from ilovestock.report import plan_lines
from ilovestock.strategy_config import Profile, load_strategies


@pytest.fixture
def prices():
    dates = pd.bdate_range("2024-03-01", "2024-04-04").drop(pd.Timestamp("2024-03-29"))
    close = pd.Series(100.0, index=dates)
    close.loc["2024-03-28"] = 104.0
    close.loc["2024-04-01":] = 106.0
    return pd.DataFrame(
        {"Open": close, "High": close + 1, "Low": close - 1, "Close": close, "Volume": 100.0}
    ), pd.Series(1000.0, index=dates)


@pytest.fixture
def config(tmp_path):
    settings = load_strategies(tmp_path / "strategies.toml").parameters(Profile.BASELINE)
    settings["technical"].update(
        donchian_entry_weeks=2, rs_line_sma_weeks=2, breakout_requires_volume_expansion=False
    )
    return load(tmp_path / "config.toml"), settings


def _status(rules, name):
    return next(rule.status for rule in rules if rule.name == name)


def test_good_friday_week_confirms_at_thursday_close(prices, config):
    daily, benchmark = prices
    rules, plan = technical_and_plan(
        daily.loc[:"2024-03-28"], benchmark.loc[:"2024-03-28"], *config
    )
    assert _status(rules, "Weekly Donchian breakout") == Status.PASS
    assert _status(rules, "Weekly relative strength") == Status.PASS
    assert plan is not None
    assert plan.entry == 104.0
    assert plan.setup_date == date(2024, 3, 28)
    assert plan.discarded is None
    assert "Setup session 2024-03-28" in plan_lines(plan)


def test_previous_week_setup_is_stale_on_a_later_trading_session(prices, config):
    daily, benchmark = prices
    rules, plan = technical_and_plan(
        daily.loc[:"2024-04-03"], benchmark.loc[:"2024-04-03"], *config
    )
    assert _status(rules, "Weekly Donchian breakout") == Status.FAIL
    assert plan is not None
    assert plan.entry == 104.0
    assert plan.setup_date == date(2024, 3, 28)
    assert "expired" in (plan.discarded or "").lower()


@pytest.mark.parametrize("missing", ["stock", "benchmark"])
def test_requires_both_bars_on_the_scheduled_weekly_close(prices, config, missing):
    daily, benchmark = prices
    if missing == "stock":
        daily = daily.loc[:"2024-03-21"]
    else:
        benchmark = benchmark.loc[:"2024-03-21"]
    rules, plan = technical_and_plan(
        daily.loc[:"2024-03-22"], benchmark.loc[:"2024-03-22"], *config
    )
    assert _status(rules, "Weekly Donchian breakout") == Status.ND
    assert _status(rules, "Weekly relative strength") == Status.ND
    assert plan is None


def test_csv_keeps_weekly_setup_and_daily_price_dates_separate():
    plan = TradePlan(entry=104, stop=99, setup_date=date(2024, 3, 28))
    result = TickerAnalysis("TEST", Verdict.NO_BUY, plan=plan, data_date=date(2024, 4, 3))
    now = datetime(2024, 4, 3, 21)
    row = next(DictReader(to_csv([result], now).splitlines()[3:]))
    assert row["setup_date"] == "2024-03-28"
    assert row["data_date"] == "2024-04-03"

    plan.setup_date = None
    legacy = next(DictReader(to_csv([result], now).splitlines()[3:]))
    assert "setup_date" not in legacy
