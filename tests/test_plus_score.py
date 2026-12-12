import pytest

from ilovestock.strategy_config import load_strategies


@pytest.fixture
def cfg(tmp_path):
    return load_strategies(tmp_path / "strategies.toml").improved


def test_tiers_normalize_only_missing_points(cfg):
    from ilovestock.plus_score import tier_for

    assert tier_for(60, 10, cfg) == (66.67, "SECONDARY")
    assert tier_for(60, 25, cfg) == (80, "INSUFFICIENT_DATA")


def test_legacy_earnings_weight_moves_to_reaction(tmp_path):
    path = tmp_path / "strategies.toml"
    path.write_text("[improved.scoring.points]\nG-05 = [4, 2, 2]\nG-04 = [4, 2, 2]\n")
    points = load_strategies(path).improved["scoring"]["points"]
    assert "G-05" not in points
    assert points["M-06"] == [4]
    assert sum(weight[0] for weight in points.values()) == 100


def test_score_leaves_out_earnings_reaction_outside_the_window(cfg):
    from ilovestock.plus_score import score

    metrics = {"sales_growth": [0.2] * 3, "eps_growth": [0] * 3}
    card = score(metrics, cfg)
    assert {"G-05", "M-06"}.isdisjoint(rule.id for rule in card.criteria)
    assert sum(rule.max for rule in card.criteria) == 97


@pytest.mark.parametrize(
    "base, status", [(0.01, "NOT_APPLICABLE"), (-0.10, "NOT_APPLICABLE"), (0.40, "PASS")]
)
def test_only_valid_eps_bases_get_growth_points(cfg, base, status):
    from ilovestock.plus_score import fundamental_metrics, score

    values = [{"eps_diluted": x} for x in [0.52, 0.52, 0.52, 0.52, base, base, base, base]]
    rules = score(fundamental_metrics(values, 50, cfg), cfg).criteria
    result = next(r for r in rules if r.id == "G-02")
    assert result.status == status
    if status == "PASS":
        assert result.values["yoy_k0"] == pytest.approx(0.30)


def test_yoy_detects_growth_while_strict_sequential_detects_seasonality(cfg):
    from ilovestock.plus_score import fundamental_metrics, score

    quarters = [{"revenue": x} for x in [200, 135, 130, 125, 160, 108, 104, 100]]
    metrics = fundamental_metrics(quarters, 50, cfg)
    assert score(metrics, cfg).criteria[0].points == 8
    cfg["growth"]["mode"] = "sequential_strict"
    assert score(fundamental_metrics(quarters, 50, cfg), cfg).criteria[0].points == 0


def test_missing_ebitda_is_a_knockout(cfg):
    from ilovestock.plus_score import fundamental_metrics, knockouts

    values = [{"total_debt": 300, "cash_and_short_term_investments": 100}]
    rules = knockouts(fundamental_metrics(values, 50, cfg), cfg)
    assert rules[0].code == "KO-01_MISSING_DATA"


def test_reverse_dcf_inverts_discounted_cash_flows(cfg):
    from ilovestock.plus_score import implied_growth

    assert implied_growth(100 * (10 + 1.03 / 0.07), 100, cfg["scoring"]["reverse_dcf"]) == (
        pytest.approx(0.10, abs=0.0001)
    )


def test_inclusive_growth_and_dilution_thresholds(cfg):
    from ilovestock.plus_score import fundamental_metrics, knockouts, score

    quarters = [{"revenue": 120, "shares_diluted_weighted": 110}] * 4
    quarters += [{"revenue": 100, "shares_diluted_weighted": 100}] * 4
    metrics = fundamental_metrics(quarters, 50, cfg)
    assert knockouts(metrics, cfg)[-1].status == "PASS"
    assert score(metrics, cfg).criteria[0].points == 8


@pytest.mark.parametrize(
    ("rule", "inputs", "points", "status"),
    [
        ("G-01", {"sales_growth": [0.20, 0.21, 0.19]}, 4, "PARTIAL"),
        ("G-02", {"eps_growth": [0.21, 0.20, 0.12]}, 6, "PARTIAL"),
        ("G-03", {"sales_acceleration": 0.04, "eps_acceleration": -0.02}, 3, "PARTIAL"),
        ("G-04", {"rev_fy1": 0, "rev_fy2": 0.03}, 2, "PARTIAL"),
        ("Q-01", {"roic": 0.10}, 3, "PARTIAL"),
        ("Q-01", {"roe": 0.15, "nd_ebitda": 1.49}, 6, "PASS"),
        ("Q-02", {"gross_margin_change": -0.01}, 5, "PASS"),
        ("Q-03", {"operating_margin_change": 0}, 0, "FAIL"),
        ("Q-04", {"cash_conversion": "NOT_APPLICABLE"}, 0, "NOT_APPLICABLE"),
        ("Q-05", {"fcf": -100, "prior_fcf": -150}, 2, "PARTIAL"),
        ("Q-06", {"dilution_yoy": 0.03}, 3, "PASS"),
        ("Q-07", {"insider_ok": False}, 0, "FAIL"),
        ("V-01", {"valuation_percentile": 0.80}, 6, "PASS"),
        ("V-02", {"peg": 2.00}, 3, "PARTIAL"),
        ("V-03", {"rule_of_40": 40}, 4, "PASS"),
        ("V-04", {"implied_growth": 0.25}, 2, "PARTIAL"),
        ("M-01", {"rs_12_1_pctile": 0.60}, 3, "PARTIAL"),
        ("M-02", {"trend_template": False}, 0, "FAIL"),
        ("M-03", {"near_high": True}, 4, "PASS"),
        ("M-04", {"institutional_ok": None}, 0, "MISSING_DATA"),
        ("M-05", {"sector_ok": True}, 2, "PASS"),
    ],
)
def test_scorecard_thresholds_and_partial_credits(cfg, rule, inputs, points, status):
    from ilovestock.plus_score import score

    metrics = {"sales_growth": [0, 0, 0], "eps_growth": [0, 0, 0], **inputs}
    criterion = next(r for r in score(metrics, cfg).criteria if r.id == rule)
    assert (criterion.points, criterion.status) == (points, status)
    if status in ("MISSING_DATA", "NOT_APPLICABLE"):
        assert criterion.reason


@pytest.mark.parametrize(
    ("metric", "rates", "rule", "points", "status"),
    [
        ("eps_growth", ["NOT_APPLICABLE", None, None], "G-02", 0, "NOT_APPLICABLE"),
        ("eps_growth", [0.19, None, None], "G-02", 0, "FAIL"),
        ("eps_growth", [0.23, 0.19, None], "G-02", 3, "PARTIAL"),
        ("sales_growth", [0.19, None, 0.23], "G-01", 0, "FAIL"),
        ("sales_growth", [0.23, None, 0.23], "G-01", 0, "MISSING_DATA"),
    ],
)
def test_growth_uses_known_outcome_before_excluding_missing_points(
    cfg, metric, rates, rule, points, status
):
    from ilovestock.plus_score import score

    metrics = {"sales_growth": [0, 0, 0], "eps_growth": [0, 0, 0], metric: rates}
    criterion = next(r for r in score(metrics, cfg).criteria if r.id == rule)
    assert (criterion.points, criterion.status) == (points, status)
    assert criterion.values["yoy_k1"] == rates[1]


def test_invalid_eps_base_is_known_even_when_current_eps_is_missing(cfg):
    from ilovestock.plus_score import fundamental_metrics, score

    metrics = fundamental_metrics([{}, {}, {}, {}, {"eps_diluted": 0.01}], 50, cfg)
    criterion = next(r for r in score(metrics, cfg).criteria if r.id == "G-02")
    assert criterion.status == "NOT_APPLICABLE"


def test_yahoo_metrics_compare_only_split_free_quarters(cfg):
    from ilovestock.plus_score import NA, yahoo_metrics

    values = {
        "eps_latest": 0.66,
        "eps_year_ago": -2.42,
        "shares_latest": 23157811.0,
        "shares_year_ago": 21515092.0,
    }
    m = yahoo_metrics(values, cfg, split_free=True)
    assert m["eps_growth_latest"] == NA  # a loss in the base quarter
    assert m["dilution_yoy"] == pytest.approx(0.0764, abs=1e-4)
    m = yahoo_metrics(values, cfg, split_free=False)
    assert m["eps_growth_latest"] is None and m["dilution_yoy"] is None


def _bounded(debt_upper, cash_lower, da_floor):
    return [
        {
            "operating_income": 10,
            "depreciation_amortization_lower_bound": da_floor,
            "debt_upper_bound": debt_upper,
            "cash_lower_bound": cash_lower,
        }
        for _ in range(4)
    ]


@pytest.mark.parametrize(
    ("debt_upper", "cash_lower", "code"),
    [(100, 20, "KO-01"), (300, 20, "KO-01_MISSING_DATA"), (10, 50, "KO-01")],
    ids=["bound-within-limit", "bound-over-limit-stays-unknown", "net-cash"],
)
def test_ko01_passes_only_when_the_conservative_bound_is_within_the_limit(
    cfg, debt_upper, cash_lower, code
):
    from ilovestock.plus_score import CriterionStatus, fundamental_metrics, knockouts

    # EBITDA floor = 4 * (10 + 2) = 48; limit 3.0 -> net debt bound must be <= 144.
    metrics = fundamental_metrics(_bounded(debt_upper, cash_lower, 2), 50, cfg)
    assert metrics["nd_ebitda"] is None
    [ko01] = [r for r in knockouts(metrics, cfg) if r.code.startswith("KO-01")]
    assert ko01.code == code
    if code == "KO-01":
        assert ko01.status == CriterionStatus.PASS
        assert "upper bound" in ko01.reason


def test_exact_leverage_ignores_the_bound(cfg):
    from ilovestock.plus_score import fundamental_metrics, knockouts

    quarters = _bounded(10, 50, 2)
    for q in quarters:
        q.update(total_debt=500, cash_and_short_term_investments=0, depreciation_amortization=2)
    [ko01] = knockouts(fundamental_metrics(quarters, 50, cfg), cfg)[:1]
    assert ko01.code == "KO-01" and ko01.status.name == "FAIL", ko01
