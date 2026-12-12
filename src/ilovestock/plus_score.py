"""iGrowth+ fundamental metrics, elimination rules and weighted scorecard."""

import math
from dataclasses import dataclass
from enum import StrEnum


class CriterionStatus(StrEnum):
    PASS = "PASS"
    PARTIAL = "PARTIAL"
    FAIL = "FAIL"
    NA = "NOT_APPLICABLE"
    MISSING = "MISSING_DATA"


NA = CriterionStatus.NA


@dataclass(frozen=True)
class Check:
    code: str
    status: CriterionStatus
    reason: str
    value: float | int | str | None = None


@dataclass(frozen=True)
class ScoredCriterion:
    id: str
    status: CriterionStatus
    points: int
    max: int
    values: dict
    reason: str = ""


@dataclass(frozen=True)
class Scorecard:
    score: float
    tier: str
    missing_points: int
    blocks: dict[str, int]
    criteria: list[ScoredCriterion]


def _safe(v):
    if isinstance(v, float) and not math.isfinite(v):
        return "+inf" if v > 0 else "-inf" if v < 0 else None
    return v


def _ratio(num, denom):
    if num is None or denom is None:
        return None
    return num / denom if denom > 0 else NA


def _delta(a, b):
    return None if a is None or b is None else NA if NA in (a, b) else a - b


def _yoy(cur, base, eps_cfg: dict | None = None):
    """Year-over-year growth. EPS (with eps_cfg) needs a positive base above the floor."""
    floor = eps_cfg["growth"]["eps_min_base"] if eps_cfg else 0
    if base is not None and (base <= 0 or base < floor):
        return NA
    if eps_cfg and cur is not None and cur <= 0:
        return NA
    if cur is None or base is None:
        return None
    return (cur - base) / base


def implied_growth(cap: float, base: float, d: dict) -> float:
    discount = 1 + d["discount_rate"]
    years = d["years"]
    terminal = (1 + d["terminal_growth"]) / (d["discount_rate"] - d["terminal_growth"])

    def present(growth):
        factor = (1 + growth) / discount
        return base * (sum(factor**i for i in range(1, years + 1)) + terminal * factor**years)

    lo, hi = d["search_min"], d["search_max"]
    if not present(lo) <= cap <= present(hi):
        return math.inf
    while hi - lo > d["tolerance"]:
        mid = (lo + hi) / 2
        if mid in (lo, hi):
            break
        if present(mid) < cap:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def fundamental_metrics(quarters: list[dict], price: float, cfg: dict) -> dict:
    """Quarters are consecutive, split-aligned and eligible at the evaluation cutoff."""

    def q(field, k):
        return quarters[k].get(field) if k < len(quarters) else None

    def total(field, offset=0):
        values = [q(field, k) for k in range(offset, offset + 4)]
        return None if None in values else sum(values)

    def yoy(field, k, is_eps=False):
        return _yoy(q(field, k), q(field, k + 4), cfg if is_eps else None)

    def sequential(field, is_eps=False):
        seq = [q(field, k) for k in range(cfg["growth"]["sequential_min_consecutive"] + 1)]
        if None in seq:
            return None
        if is_eps and min(seq) <= 0:
            return NA
        return all(a > b for a, b in zip(seq, seq[1:], strict=False))

    def invested(k):
        debt, cash, equity = (
            q(f, k) for f in ("total_debt", "cash_and_short_term_investments", "total_equity")
        )
        return None if None in (debt, cash, equity) else debt + equity - cash

    def fcf(offset):
        return _delta(total("cfo", offset), total("capex", offset))

    revenue, prior_revenue = total("revenue"), total("revenue", 4)
    ebit, cfo = total("operating_income"), total("cfo")
    curr_fcf = fcf(0)
    cash, debt = q("cash_and_short_term_investments", 0), q("total_debt", 0)
    own_equity = (q("total_equity", 0), q("total_equity", 4))
    ic = (invested(0), invested(4))
    average_capital = None if None in ic else sum(ic) / 2
    average_equity = None if None in own_equity else sum(own_equity) / 2
    tax = _ratio(total("income_tax_expense"), total("pretax_income"))
    s = cfg["scoring"]
    tax = s["default_tax_rate"] if tax in (None, NA) else min(s["maximum_tax_rate"], max(0, tax))
    dep = total("depreciation_amortization")
    ebitda = None if None in (ebit, dep) else ebit + dep
    net_debt = _delta(debt, cash)
    leverage = None
    if None not in (ebitda, net_debt):
        leverage = net_debt / ebitda if ebitda > 0 else (0 if net_debt <= 0 else math.inf)
    leverage_upper = None
    if leverage is None:
        # Reported liabilities and unrestricted cash bound net debt without estimating a component.
        debt_upper = debt if debt is not None else q("debt_upper_bound", 0)
        cash_lower = cash if cash is not None else q("cash_lower_bound", 0)
        if ebitda is None and ebit is not None:
            parts = [q("depreciation_amortization", k) for k in range(4)]
            parts = [
                value if value is not None else q("depreciation_amortization_lower_bound", k)
                for k, value in enumerate(parts)
            ]
            if all(part is not None and part >= 0 for part in parts):
                ebitda = ebit + sum(parts)
        if debt_upper is not None and cash_lower is not None and min(debt_upper, cash_lower) >= 0:
            net_upper = debt_upper - cash_lower
            if ebitda is not None and ebitda > 0 and net_upper > 0:
                leverage_upper = net_upper / ebitda
            elif net_upper <= 0 and ebitda is not None:
                leverage_upper = 0.0
    fcf_margin = _ratio(curr_fcf, revenue)
    sales_ratio = _ratio(revenue, prior_revenue)
    cur_shares, prev_shares = q("shares_diluted_weighted", 0), q("shares_diluted_weighted", 4)
    diluted = _ratio(_delta(cur_shares, prev_shares), prev_shares)
    shares = q("shares_outstanding", 0)
    cap = price * shares if shares is not None and shares > 0 else None
    ev = None if None in (cap, net_debt) else cap + net_debt
    if ev is not None:
        ev += sum(q(f, 0) or 0 for f in ("noncontrolling_interest", "preferred_equity"))
    roic = _ratio(None if ebit is None else ebit * (1 - tax), average_capital)
    net_income = total("net_income")
    dcf, dcf_method = None, None
    if curr_fcf is not None and cap is not None:
        d = s["reverse_dcf"]
        if curr_fcf > 0:
            dcf, dcf_method = implied_growth(cap, curr_fcf, d), "fcf"
        elif revenue is not None and revenue > 0:
            dcf = implied_growth(cap, revenue * d["mature_fcf_margin"], d)
            dcf_method = "revenue_based"
        elif revenue is not None:
            dcf = NA
    runway = None
    if cfo is not None:
        runway = NA if cfo >= 0 else _ratio(cash, -curr_fcf) if curr_fcf is not None else None
    return {
        "sales_growth": [yoy("revenue", k) for k in range(3)],
        "eps_growth": [yoy("eps_diluted", k, True) for k in range(3)],
        "sales_sequential": sequential("revenue"),
        "eps_sequential": sequential("eps_diluted", True),
        "market_cap": cap,
        "nd_ebitda": leverage,
        "nd_ebitda_upper_bound": leverage_upper,
        "cfo": cfo,
        "cash_runway_years": runway,
        "dilution_yoy": diluted,
        "roic": roic,
        "roe": _ratio(net_income, average_equity),
        "gross_margin_change": _delta(
            _ratio(total("gross_profit"), revenue), _ratio(total("gross_profit", 4), prior_revenue)
        ),
        "operating_margin_change": _delta(
            _ratio(ebit, revenue), _ratio(total("operating_income", 4), prior_revenue)
        ),
        "cash_conversion": _ratio(cfo, net_income),
        "fcf": curr_fcf,
        "prior_fcf": fcf(4),
        "ev_sales": _ratio(ev, revenue),
        "ev_ebit": _ratio(ev, ebit),
        "rule_of_40": (sales_ratio - 1 + fcf_margin) * 100
        if sales_ratio not in (None, NA) and fcf_margin not in (None, NA)
        else NA
        if NA in (sales_ratio, fcf_margin)
        else None,
        "implied_growth": dcf,
        "dcf_method": dcf_method,
    }


def yahoo_metrics(financials: dict[str, float], cfg: dict, *, split_free: bool) -> dict:
    """Metrics from Yahoo's quote data and its latest quarter against the year-ago quarter.

    Yahoo may or may not restate EPS and shares for a later split, so a split since the
    year-ago quarter leaves both comparisons unknown.
    """
    cap = financials.get("market_cap")
    eps, eps_base, shares, shares_base = (
        financials.get(key) if split_free else None
        for key in ("eps_latest", "eps_year_ago", "shares_latest", "shares_year_ago")
    )
    cash, debt, ebitda = (financials.get(key) for key in ("cash", "debt", "ebitda"))
    cfo, fcf = (financials.get(key) for key in ("cfo", "fcf"))
    net_debt = _delta(debt, cash)
    leverage = None
    if None not in (net_debt, ebitda):
        leverage = net_debt / ebitda if ebitda > 0 else (0 if net_debt <= 0 else math.inf)
    return {
        "market_cap": cap if cap is not None and cap > 0 else None,
        "nd_ebitda": leverage,
        "cfo": cfo,
        "cash_runway_years": cash / -fcf
        if cash is not None and fcf is not None and fcf < 0
        else None,
        # Revenue needs no split check.
        "sales_growth_latest": _yoy(
            financials.get("revenue_latest"), financials.get("revenue_year_ago")
        ),
        "eps_growth_latest": _yoy(eps, eps_base, cfg),
        "dilution_yoy": _ratio(_delta(shares, shares_base), shares_base),
        "roe": financials.get("roe"),
        "fcf": fcf,
        "ev_ebit": None,
        "ev_sales": financials.get("ev_sales"),
    }


def check(code: str, value, passed: bool, why: str) -> Check:
    if value is None:
        return Check(f"{code}_MISSING_DATA", CriterionStatus.MISSING, why)
    return Check(code, CriterionStatus.PASS if passed else CriterionStatus.FAIL, why, _safe(value))


def knockouts(metrics: dict, cfg: dict) -> list[Check]:
    k = cfg["knockout"]
    debt, cfo, runway, dilution = (
        metrics.get(f) for f in ("nd_ebitda", "cfo", "cash_runway_years", "dilution_yoy")
    )
    limit = k["max_net_debt_to_ebitda"]
    leverage = check(
        "KO-01", debt, debt is not None and debt <= limit, f"Net debt / EBITDA ≤ {limit:g}"
    )
    upper = metrics.get("nd_ebitda_upper_bound")
    if debt is None and upper is not None and upper <= limit:
        leverage = check(
            "KO-01", upper, True, f"Conservative upper bound for net debt / EBITDA ≤ {limit:g}"
        )
    return [
        leverage,
        Check("KO-02", CriterionStatus.NA, "Operating cash flow is nonnegative")
        if cfo is not None and cfo >= 0
        else check(
            "KO-02",
            runway,
            runway not in (None, NA) and runway >= k["min_cash_runway_years"],
            f"Cash runway ≥ {k['min_cash_runway_years']:g} years",
        ),
        check(
            "KO-03",
            dilution if dilution != NA else None,
            dilution not in (None, NA) and dilution <= k["max_share_dilution_yoy"],
            f"YoY diluted share growth ≤ {k['max_share_dilution_yoy']:.1%}",
        ),
    ]


def tier_for(points: int, missing: int, cfg: dict, *, maximum: int = 100) -> tuple[float, str]:
    s = cfg["scoring"]
    value = 100 * points / (maximum - missing) if missing < maximum else 0
    tier = (
        "INSUFFICIENT_DATA"
        if 100 * missing > s["max_missing_points"] * maximum
        else "PRIMARY"
        if value >= s["tiers"]["primary"]
        else "SECONDARY"
        if value >= s["tiers"]["secondary"]
        else "REJECT"
    )
    return round(value, 2), tier


def score(
    m: dict,
    cfg: dict,
    *,
    yahoo: bool = False,
    peer_ranks: bool = True,
    fundamentals_only: bool = False,
) -> Scorecard:
    s = cfg["scoring"]
    weights = s["points"]
    criteria = []

    def add(rule, values, evaluate, reason="", *, use_known=False):
        weight = weights[rule]
        points = evaluate(weight) if use_known or None not in values.values() else None
        if points is None:
            status = CriterionStatus.MISSING
            points = 0
            reason = reason or "Unavailable: " + ", ".join(
                k for k, v in values.items() if v is None
            )
        else:
            status = (
                CriterionStatus.NA
                if points == NA
                else CriterionStatus.PASS
                if points == weight[0]
                else CriterionStatus.PARTIAL
                if points
                else CriterionStatus.FAIL
            )
            if status == CriterionStatus.NA:
                reason, points = reason or "Metric is undefined for the reported values", 0
        criteria.append(
            ScoredCriterion(
                rule, status, points, weight[0], {k: _safe(v) for k, v in values.items()}, reason
            )
        )

    def level(rule, key, predicate, partial=None):
        v = m.get(key)
        add(
            rule,
            {key: v},
            lambda w: (
                NA if v == NA else w[0] if predicate(v) else w[1] if partial and partial(v) else 0
            ),
        )

    def growth(rule, series, minimum):
        if cfg["growth"]["mode"] == "sequential_strict":
            level(rule, f"{series}_sequential", bool)
            return
        k0, k1, k2 = m[f"{series}_growth"]

        def credit(w):
            if k0 is None:
                return None
            if k0 == NA:
                return NA
            if k0 < minimum:
                return 0
            high1, high2 = (None if v is None else v != NA and v >= minimum for v in (k1, k2))
            if series == "eps" and high1 is False:
                return w[2]
            if None in (high1, high2):
                return None
            if high1 and high2:
                return w[0]
            if series == "sales":
                return w[1] if high1 or high2 else 0
            return w[1]

        add(rule, {"yoy_k0": k0, "yoy_k1": k1, "yoy_k2": k2}, credit, use_known=True)

    def pair(rule, a, b, predicate):
        x, y = m.get(a), m.get(b)
        add(
            rule,
            {a: x, b: y},
            lambda w: (
                NA
                if x == y == NA
                else (w[1] if x != NA and predicate(x) else 0)
                + (w[2] if y != NA and predicate(y) else 0)
            ),
        )

    if yahoo:
        level("G-01", "sales_growth_latest", lambda v: v >= cfg["growth"]["sales_min"])
        level("G-02", "eps_growth_latest", lambda v: v >= cfg["growth"]["eps_min"])
    else:
        growth("G-01", "sales", cfg["growth"]["sales_min"])
        growth("G-02", "eps", cfg["growth"]["eps_min"])
        pair("G-03", "sales_acceleration", "eps_acceleration", lambda x: x > 0)
    pair("G-04", "rev_fy1", "rev_fy2", lambda x: x > 0)
    if m.get("roic") not in (None, NA):
        level("Q-01", "roic", lambda v: v >= s["roic_full"], lambda v: v >= s["roic_partial"])
    else:
        roe, debt = m.get("roe"), m.get("nd_ebitda")
        add(
            "Q-01",
            {"roe": roe, "nd_ebitda": debt},
            lambda w: (
                NA
                if roe == NA
                else w[0]
                if roe >= s["roe_fallback"] and debt < s["leverage_fallback"]
                else 0
            ),
        )
    if not yahoo:
        level("Q-02", "gross_margin_change", lambda v: v >= s["gross_margin_min_change"])
        level("Q-03", "operating_margin_change", lambda v: v > 0)
        level("Q-04", "cash_conversion", lambda v: v >= s["cash_conversion_min"])
    fcf, prior = m.get("fcf"), m.get("prior_fcf")
    if not yahoo and fcf is not None and fcf < 0:
        add("Q-05", {"fcf": fcf, "prior_fcf": prior}, lambda w: w[1] if fcf > prior else 0)
    else:
        level("Q-05", "fcf", lambda v: v > 0)
    level("Q-06", "dilution_yoy", lambda v: v <= s["max_quality_dilution"])
    if yahoo:
        level("Q-07", "insider_ownership", lambda v: v >= s["insider_ownership_min"])
    else:
        level("Q-07", "insider_ok", bool)
    if peer_ranks:
        level("V-01", "valuation_percentile", lambda v: v <= s["valuation_expensive_percentile"])
    level("V-02", "peg", lambda v: v <= s["peg_full"], lambda v: v <= s["peg_partial"])
    if not yahoo:
        level("V-03", "rule_of_40", lambda v: v >= s["rule_of_40_min"])
        d = s["reverse_dcf"]
        implied = m.get("implied_growth")
        add(
            "V-04",
            {"implied_growth": implied},
            lambda w: (
                NA
                if implied == NA
                else w[0]
                if implied <= d["max_implied_growth_full"]
                else w[1]
                if implied <= d["max_implied_growth_partial"]
                else 0
            ),
            m.get("dcf_method") or "",
        )
    if not fundamentals_only:
        if peer_ranks:
            level(
                "M-01",
                "rs_12_1_pctile",
                lambda v: v >= s["rs_full"],
                lambda v: v >= s["rs_partial"],
            )
        level("M-02", "trend_template", bool)
        level("M-03", "near_high", bool)
        if yahoo:
            level("M-04", "institutional_ownership", lambda v: v < s["institutional_ownership_max"])
        else:
            level("M-04", "institutional_ok", bool)
        if peer_ranks:
            level("M-05", "sector_ok", bool)
    # A bonus: a missed or absent reaction must not rank a stock below one with no recent report.
    reaction = m.get("earnings_reaction")
    if not fundamentals_only and reaction is not None and reaction.signal is not None:
        setup = cfg["technical"]["post_earnings"]
        add(
            "M-06",
            {
                "opening_gap_pct": reaction.opening_gap_pct,
                "volume_multiple": reaction.volume_multiple,
            },
            lambda w: w[0],
            f"Gap ≥ {setup['min_gap_pct']:.1%} and volume ≥ {setup['volume_multiple']:g}× average. "
            "The close must be in the upper half of the session range "
            "and the reaction low must hold.",
        )
    missing = sum(r.max for r in criteria if r.status == CriterionStatus.MISSING)
    maximum = sum(r.max for r in criteria)
    value, tier = tier_for(sum(r.points for r in criteria), missing, cfg, maximum=maximum)
    blocks = {
        block: sum(r.points for r in criteria if r.id.startswith(letter))
        for letter, block in (
            ("G", "growth"),
            ("Q", "quality"),
            ("V", "valuation"),
            ("M", "momentum"),
        )
        if not fundamentals_only or letter != "M"
    }
    return Scorecard(value, tier, missing, blocks, criteria)


def acceleration(growth_rates: list):
    return _delta(*growth_rates[:2])
