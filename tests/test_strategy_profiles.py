import pytest

from ilovestock.config import ConfigError


def test_default_and_explicit_profiles(tmp_path):
    from ilovestock.strategy_config import Profile, load_strategies

    path = tmp_path / "strategies.toml"
    assert load_strategies(path).resolve(None) == Profile.CURRENT
    path.write_text('default_profile = "baseline_course"\n', encoding="utf-8")
    settings = load_strategies(path)
    assert settings.resolve(None) == Profile.BASELINE
    assert settings.resolve(Profile.IMPROVED) == Profile.IMPROVED


@pytest.mark.parametrize(
    "override",
    [
        "improved = []",
        "[improved.scoring.tiers]\nprimary = 40",
        "[improved.risk]\nrisk_per_trade = 0.20",
        "[improved.scoring]\nunknown = 3",
        "[improved.scoring.reverse_dcf]\nterminal_growth = 0.20",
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


def test_invalid_baseline_rules_leave_improved_rules_available(tmp_path):
    from ilovestock.strategy_config import Profile, load_strategies

    path = tmp_path / "strategies.toml"
    path.write_text(
        'default_profile = "baseline_course"\n'
        "[baseline_course.technical]\nsma_days = 0\n"
        "[improved.risk]\nequity_eur = 30000\n",
        encoding="utf-8",
    )
    settings = load_strategies(path)
    assert settings.resolve(None) == Profile.BASELINE
    assert settings.improved["risk"]["equity_eur"] == 30_000
    with pytest.raises(ConfigError, match="Indicator windows"):
        settings.parameters(Profile.BASELINE)
