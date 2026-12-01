"""Independent settings for the selectable strategy profiles."""

import math
import os
import tomllib
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ilovestock.config import CONFIG_PATH, ConfigError


class Profile(StrEnum):
    CURRENT = "current"
    BASELINE = "baseline_course"
    IMPROVED = "improved"


LABELS = {
    Profile.CURRENT: "Current 3Q",
    Profile.BASELINE: "3Q Course (YoY)",
    Profile.IMPROVED: "3Q+",
}

DEFAULTS = """
default_profile = "current"
sec_user_agent = ""

[baseline_course.fundamental]
sales_growth_min = 0.20
eps_growth_min = 0.15
roe_min = 0.15
institutional_own_max = 0.80
institutional_transactions_min = 0
dividend_yield_must_be_zero = true
market_cap_classes = ["micro", "small", "mid"]

[baseline_course.technical]
rs_line_sma_weeks = 52
donchian_entry_weeks = 10
adx_period = 18
adx_rising_lookback_days = 1
sma_days = 200
earnings_blackout_days = 10
breakout_requires_volume_expansion = true

[baseline_course.technical.base]
advance_lookback_days = 65
atr_days = 10
require_contraction = true
type1 = {max_retracement = 0.50, min_days = 20, max_days = 65}
type2 = {max_retracement = 0.38, min_days = 5, max_days = 21}

[baseline_course.risk]
risk_per_trade = 0.01
max_weight = 0.10
trail_weeks = 10
first_partial_r = 1.0
second_partial_r = 3.0

[improved.universe]
sample_per_band = 25
adv_days = 50
min_price = 5.0
min_adv_value = 5000000.0
min_market_cap = 300000000.0
min_micro_market_cap = 50000000.0
min_quarters_history = 8
allow_micro_caps = false
exclude_types = ["ETF", "FUND", "SPAC_PRE_MERGER", "PREFERRED", "WARRANT"]
max_position_pct_of_adv = 0.01

[improved.knockout]
max_net_debt_to_ebitda = 3.0
min_cash_runway_years = 2.0
max_share_dilution_yoy = 0.10

[improved.growth]
mode = "yoy"
sequential_min_consecutive = 4
eps_min_base = 0.05
sales_min = 0.20
eps_min = 0.20

[improved.scoring]
weights_version = "1.0"
tiers = {primary = 70, secondary = 55}
max_missing_points = 20
allow_secondary_when_primary_empty = true
revisions_lookback_days = 60
insider_lookback_days = 180
sector_min_members = 15
valuation_expensive_percentile = 0.80
default_tax_rate = 0.21
maximum_tax_rate = 0.35
roic_full = 0.15
roic_partial = 0.10
roe_fallback = 0.15
leverage_fallback = 1.5
gross_margin_min_change = -0.01
cash_conversion_min = 0.8
max_quality_dilution = 0.03
insider_ownership_min = 0.05
institutional_ownership_max = 0.80
peg_full = 1.5
peg_partial = 2.0
rule_of_40_min = 40
rs_full = 0.75
rs_partial = 0.60
sector_top_fraction = 0.3333333333333333

[improved.scoring.reverse_dcf]
discount_rate = 0.10
terminal_growth = 0.03
years = 10
mature_fcf_margin = 0.15
max_implied_growth_full = 0.20
max_implied_growth_partial = 0.30
search_min = -0.5
search_max = 1.0
tolerance = 0.0001

[improved.scoring.points]
G-01 = [8, 4]
G-02 = [8, 6, 3]
G-03 = [6, 3, 3]
G-04 = [5, 3, 2]
G-05 = [3, 2, 1]
Q-01 = [6, 3]
Q-02 = [5]
Q-03 = [5]
Q-04 = [5]
Q-05 = [4, 2]
Q-06 = [3]
Q-07 = [2]
V-01 = [6]
V-02 = [6, 3]
V-03 = [4]
V-04 = [4, 2]
M-01 = [6, 3]
M-02 = [5]
M-03 = [4]
M-04 = [3]
M-05 = [2]

[improved.regime]
index_sma_days = 200
breadth_threshold = 0.50

[improved.technical]
require_rs_line_above_sma = true
rs_line_sma_weeks = 52
require_close_above_sma200 = true
trend_short_days = 50
trend_long_days = 200
trend_slope_days = 21
rs_skip_days = 21
rs_lookback_days = 252
sector_return_days = 126
near_high_days = 252
near_high_fraction = 0.75
atr_days = 14
use_adx_filter = false
adx_period = 18
volume_avg_days = 50
breakout_volume_multiple = 1.5
max_chase_pct = 0.05
pivot_fallback = "donchian_10w"
donchian_entry_weeks = 10
earnings_blackout_days = 10
unknown_earnings_block_after_days = 80

[improved.technical.base]
atr_days = 10
prior_advance_min_pct = 0.30
prior_advance_max_days = 65
prior_advance_volume_multiple = 1.2
max_lookback_days = 65
type1 = {max_retracement = 0.50, min_days = 20, max_days = 65}
type2 = {max_retracement = 0.38, min_days = 5, max_days = 21}

[improved.technical.pullback]
window_days = 10
zone_above_pivot = 0.03
zone_below_pivot = 0.03

[improved.technical.post_earnings]
max_days_after = 3
min_gap_pct = 0.04
volume_multiple = 2.0

[improved.risk]
equity_eur = 20000.0
risk_per_trade = 0.0075
max_weight = 0.10
max_gap_loss = 0.025
gap_assumption_default = 0.25
gap_assumption_high_risk = 0.40
high_risk_atr_pct = 0.06
high_risk_industries = ["BIOTECHNOLOGY"]
high_risk_max_market_cap = 300000000.0
stop = {buffer_pct = 0.005, min_atr_multiple = 1.0, max_distance_pct = 0.15}
"""

_DEFAULT_VALUES = tomllib.loads(DEFAULTS)


@dataclass(frozen=True)
class StrategySettings:
    default_profile: Profile
    sec_user_agent: str
    _overrides: dict

    def resolve(self, requested: Profile | None) -> Profile:
        return requested or self.default_profile

    def parameters(self, profile: Profile) -> dict:
        """Validate only the active strategy's parameters."""
        if profile == Profile.CURRENT:
            return {}
        values = deepcopy(_DEFAULT_VALUES[profile])
        overrides = self._overrides.get(profile, {})
        if not isinstance(overrides, dict):
            raise ConfigError(f"Invalid strategy setting: {profile}")
        _merge(values, overrides, f"{profile}.")
        _validate_method(values)
        if profile == Profile.IMPROVED:
            _validate_improved(values)
        else:
            _validate_baseline(values)
        return values

    @property
    def improved(self) -> dict:
        return self.parameters(Profile.IMPROVED)


def _merge(defaults: dict, settings: dict, parent: str = "") -> None:
    for key, value in settings.items():
        name = f"{parent}{key}"
        if key not in defaults:
            raise ConfigError(f"Unknown strategy setting: {name}")
        model = defaults[key]
        if isinstance(model, dict) and isinstance(value, dict):
            _merge(model, value, f"{name}.")
            continue
        if type(model) is float:
            valid = type(value) in (float, int) and math.isfinite(value)
        elif isinstance(model, list):
            numbers = type(model[0]) is int
            valid = isinstance(value, list) and all(type(x) is type(model[0]) for x in value)
            if valid and numbers:
                valid = len(value) == len(model) and all(0 <= x <= value[0] for x in value)
        else:
            valid = type(model) is type(value)
        if not valid:
            raise ConfigError(f"Invalid strategy setting: {name}")
        defaults[key] = value


def load_strategies(path: Path | None = None) -> StrategySettings:
    """Read the strategy catalog and defer validating rules until a profile runs."""
    path = path or CONFIG_PATH.with_name("strategies.toml")
    overrides = {}
    if path.exists():
        try:
            overrides = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{path}: {exc}") from exc
    for key in overrides:
        if key not in _DEFAULT_VALUES:
            raise ConfigError(f"Unknown strategy setting: {key}")
    try:
        profile = Profile(overrides.get("default_profile", _DEFAULT_VALUES["default_profile"]))
    except ValueError as exc:
        raise ConfigError("Invalid default_profile") from exc
    agent = os.environ.get(
        "ILOVESTOCK_SEC_USER_AGENT",
        overrides.get("sec_user_agent", _DEFAULT_VALUES["sec_user_agent"]),
    )
    return StrategySettings(profile, agent.strip() if isinstance(agent, str) else "", overrides)


def _validate_method(settings: dict) -> None:
    risk = settings["risk"]
    if not (0 < risk["risk_per_trade"] <= 0.02 and 0 < risk["max_weight"] <= 0.10):
        raise ConfigError("Risk per trade must be up to 2% and weight up to 10%")
    technical = settings["technical"]
    if any(
        value < 1
        for key, value in technical.items()
        if type(value) is int and key not in ("earnings_blackout_days", "rs_skip_days")
    ):
        raise ConfigError("Indicator windows must be positive")
    for key in ("type1", "type2"):
        rule = technical["base"][key]
        if not (1 <= rule["min_days"] <= rule["max_days"] and 0 < rule["max_retracement"] <= 1):
            raise ConfigError("Invalid base duration or retracement")


def _validate_baseline(baseline: dict) -> None:
    risk, base = baseline["risk"], baseline["technical"]["base"]
    if not (
        base["atr_days"] > 0
        and base["advance_lookback_days"] > 0
        and risk["trail_weeks"] > 0
        and 0 < risk["first_partial_r"] < risk["second_partial_r"]
        and risk["second_partial_r"] >= 2
    ):
        raise ConfigError("Invalid strategy periods, levels, or partial exits")


def _validate_improved(improved: dict) -> None:
    scoring = improved["scoring"]
    dcf = scoring["reverse_dcf"]
    if not 0 <= scoring["tiers"]["secondary"] <= scoring["tiers"]["primary"] <= 100:
        raise ConfigError("3Q+ tier thresholds must be ordered between 0 and 100")
    if (
        sum(weight[0] for weight in scoring["points"].values()) != 100
        or not 0 <= scoring["max_missing_points"] < 100
        or any(any(x <= 0 for x in weight) for weight in scoring["points"].values())
        or any(
            sum(scoring["points"][key][1:]) != scoring["points"][key][0]
            for key in ("G-03", "G-04", "G-05")
        )
    ):
        raise ConfigError("Invalid 3Q+ score weights or missing-data limit")
    if not (
        -1 < dcf["search_min"] < dcf["search_max"]
        and 0 <= dcf["terminal_growth"] < dcf["discount_rate"] < 1
        and 0 < dcf["mature_fcf_margin"] <= 1
        and 0 < dcf["tolerance"] < 1
        and 1 <= dcf["years"] <= 100
    ):
        raise ConfigError("Invalid reverse DCF parameters")
    universe = improved["universe"]
    if not 1 <= universe["sample_per_band"] <= 100 or universe["min_quarters_history"] < 1:
        raise ConfigError("Invalid 3Q+ sample size or quarter history")
    if not (
        universe["adv_days"] > 0
        and 0 < universe["max_position_pct_of_adv"] <= 1
        and universe["min_price"] > 0
        and universe["min_adv_value"] > 0
        and 0 < universe["min_micro_market_cap"] <= universe["min_market_cap"]
    ):
        raise ConfigError("Invalid 3Q+ universe limits")
    if improved["growth"]["mode"] not in ("yoy", "sequential_strict"):
        raise ConfigError("Invalid 3Q+ growth mode")
    if improved["growth"]["sequential_min_consecutive"] < 1:
        raise ConfigError("Sequential growth needs at least one comparison")
    risk = improved["risk"]
    stop = risk["stop"]
    if not (
        risk["equity_eur"] > 0
        and 0 < risk["max_gap_loss"] <= 1
        and 0 < risk["gap_assumption_default"] <= risk["gap_assumption_high_risk"] <= 1
        and 0 <= stop["buffer_pct"] < 1
        and 0 < stop["min_atr_multiple"]
        and 0 < stop["max_distance_pct"] < 1
    ):
        raise ConfigError("Invalid 3Q+ risk or stop limits")
    if not (
        improved["regime"]["index_sma_days"] > 0
        and 0 <= improved["regime"]["breadth_threshold"] <= 1
        and 0 <= improved["technical"]["rs_skip_days"] < improved["technical"]["rs_lookback_days"]
        and improved["technical"]["base"]["atr_days"] > 0
        and scoring["sector_min_members"] > 0
        and 0 < scoring["sector_top_fraction"] <= 1
    ):
        raise ConfigError("Invalid strategy periods, levels, or partial exits")
