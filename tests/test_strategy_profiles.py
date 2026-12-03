import pytest

from ilovestock.config import ConfigError


def test_default_and_explicit_profiles(tmp_path):
    from ilovestock.strategy_config import Profile, load_strategies

    path = tmp_path / "strategies.toml"
    assert load_strategies(path).resolve(None) == (Profile.CURRENT, None)
    path.write_text('default_profile = "baseline_course"\n', encoding="utf-8")
    settings = load_strategies(path)
    assert settings.resolve(None) == (Profile.CURRENT, "yoy")
    assert settings.resolve(Profile.BASELINE, "qoq") == (Profile.CURRENT, "qoq")
    assert settings.resolve(Profile.IMPROVED) == (Profile.IMPROVED, None)


@pytest.mark.parametrize(
    "override",
    [
        "improved = []",
        "[improved.scoring.tiers]\nprimary = 40",
        "[improved.risk]\nrisk_per_trade = 0.20",
        "[improved.scoring]\nunknown = 3",
        "[improved.scoring.reverse_dcf]\nterminal_growth = 0.20",
        "[improved.universe]\nsample_prefilter = true\n"
        '[improved.growth]\nmode = "sequential_strict"',
    ],
)
def test_invalid_strategy_configuration(tmp_path, override):
    from ilovestock.strategy_config import Profile, load_strategies

    path = tmp_path / "strategies.toml"
    path.write_text(override, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_strategies(path).parameters(Profile.IMPROVED)


@pytest.mark.parametrize("override", ['default_profile = "undefined"', "[improved.risk"])
def test_catalog_rejects_invalid_default_or_toml(tmp_path, override):
    from ilovestock.strategy_config import load_strategies

    path = tmp_path / "strategies.toml"
    path.write_text(override, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_strategies(path)


def test_legacy_baseline_rules_are_accepted_by_the_catalog(tmp_path):
    from ilovestock.strategy_config import Profile, load_strategies

    path = tmp_path / "strategies.toml"
    path.write_text(
        'default_profile = "baseline_course"\n'
        "[baseline_course.technical]\nsma_days = 0\n"
        "[improved.risk]\nequity_eur = 30000\n",
        encoding="utf-8",
    )
    settings = load_strategies(path)
    assert settings.resolve(None) == (Profile.CURRENT, "yoy")
    assert settings.improved["risk"]["equity_eur"] == 30_000


@pytest.mark.parametrize(
    ("sales_points", "legacy_bonus", "expected_version"),
    [(8, 3, "1.1"), (7, 4, "1.0")],
)
def test_legacy_default_weights_upgrade_without_relabeling_custom_weights(
    tmp_path, sales_points, legacy_bonus, expected_version
):
    from ilovestock.strategy_config import load_strategies

    path = tmp_path / "strategies.toml"
    path.write_text(
        '[improved.scoring]\nweights_version = "1.0"\n'
        "[improved.scoring.points]\n"
        f"G-01 = [{sales_points}, 4]\nG-05 = [{legacy_bonus}, 2, 1]\n",
        encoding="utf-8",
    )
    scoring = load_strategies(path).improved["scoring"]
    assert scoring["points"]["M-06"] == [legacy_bonus]
    assert scoring["weights_version"] == expected_version
