"""The one config file with the caps, prices and rule filter (#30)."""

from pathlib import Path

import pytest

from bids.assess.config import Caps, ConfigError, Price, load_settings


def test_the_committed_defaults_load() -> None:
    settings = load_settings()

    assert settings.caps == Caps(max_notices=200, max_cost_gbp=2.0)
    assert settings.rule_filter.cpv_prefixes == ("72", "48")
    assert "AI" in settings.rule_filter.team_words
    assert settings.sample_turned_down == 10
    assert settings.fetch.pace_seconds == 10
    assert settings.fetch.window_hours == 6
    assert settings.fetch.retries == 3
    assert settings.split_seed == 42


@pytest.mark.parametrize("value", ['"42"', "true", "1.5"])
def test_split_seed_must_be_an_integer(tmp_path: Path, value: str) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(
        "[caps]\nmax_notices = 5\nmax_cost_gbp = 0.5\n"
        '[rule_filter]\ncpv_prefixes = ["72"]\nteam_words = ["AI"]\n'
        "[labelling]\nsample_turned_down = 10\n"
        f"[split]\nseed = {value}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="seed"):
        load_settings(path)


def test_split_seed_can_be_configured(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(
        "[caps]\nmax_notices = 5\nmax_cost_gbp = 0.5\n"
        '[rule_filter]\ncpv_prefixes = ["72"]\nteam_words = ["AI"]\n'
        "[labelling]\nsample_turned_down = 10\n"
        "[split]\nseed = 123\n",
        encoding="utf-8",
    )
    assert load_settings(path).split_seed == 123


@pytest.mark.parametrize("value", ["-1", "true", '"10"', "1.5"])
def test_sample_size_must_be_a_nonnegative_integer(tmp_path: Path, value: str) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(
        "[caps]\nmax_notices = 5\nmax_cost_gbp = 0.5\n"
        '[rule_filter]\ncpv_prefixes = ["72"]\nteam_words = ["AI"]\n'
        f"[labelling]\nsample_turned_down = {value}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="sample_turned_down"):
        load_settings(path)


def test_sample_size_can_be_configured_to_zero(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(
        "[caps]\nmax_notices = 5\nmax_cost_gbp = 0.5\n"
        '[rule_filter]\ncpv_prefixes = ["72"]\nteam_words = ["AI"]\n'
        "[labelling]\nsample_turned_down = 0\n",
        encoding="utf-8",
    )
    assert load_settings(path).sample_turned_down == 0


def test_a_price_turns_tokens_into_pounds() -> None:
    price = Price(input_per_million_gbp=0.20, output_per_million_gbp=0.80)

    assert price.cost(tokens_in=1_000_000, tokens_out=500_000) == pytest.approx(0.60)


def test_a_deployment_with_no_price_cannot_run(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(
        "[caps]\nmax_notices = 5\nmax_cost_gbp = 0.5\n"
        '[rule_filter]\ncpv_prefixes = ["72"]\nteam_words = ["AI"]\n'
        "[labelling]\nsample_turned_down = 10\n"
        "[prices.priced]\ninput_per_million_gbp = 0.2\noutput_per_million_gbp = 0.8\n",
        encoding="utf-8",
    )
    settings = load_settings(path)

    assert settings.price_for("priced") == Price(0.2, 0.8)
    with pytest.raises(ConfigError, match='no price for deployment "unpriced"'):
        settings.price_for("unpriced")


def test_a_config_file_missing_a_setting_names_it(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text("[caps]\nmax_notices = 5\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="max_cost_gbp"):
        load_settings(path)


@pytest.mark.parametrize("pace", ["nan", "inf", "-1"])
def test_fetch_pace_must_be_finite_and_non_negative(tmp_path: Path, pace: str) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(
        "[caps]\nmax_notices = 5\nmax_cost_gbp = 0.5\n"
        '[rule_filter]\ncpv_prefixes = ["72"]\nteam_words = ["AI"]\n'
        "[labelling]\nsample_turned_down = 10\n"
        f"[fetch]\npace_seconds = {pace}\nwindow_hours = 6\nretries = 3\n"
        "retry_wait_seconds = 10\nrate_limit_wait_seconds = 60\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="pace_seconds"):
        load_settings(path)
