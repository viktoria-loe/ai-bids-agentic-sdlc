"""Caps, prices and the rule filter's settings, from the one config file (#30)."""

import math
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import cast


class ConfigError(ValueError):
    """A setting that is missing or wrong, named in the message."""


def judge_deployment_from_environment() -> str:
    deployment = os.environ.get("BIDS_JUDGE_DEPLOYMENT", "").strip()
    if not deployment:
        raise ConfigError("set BIDS_JUDGE_DEPLOYMENT or pass --no-judge")
    return deployment


@dataclass(frozen=True, slots=True)
class Caps:
    max_notices: int
    max_cost_gbp: float


@dataclass(frozen=True, slots=True)
class Price:
    input_per_million_gbp: float
    output_per_million_gbp: float

    def cost(self, *, tokens_in: int, tokens_out: int) -> float:
        """Pounds for one call's tokens."""
        return (
            tokens_in * self.input_per_million_gbp + tokens_out * self.output_per_million_gbp
        ) / 1_000_000


@dataclass(frozen=True, slots=True)
class RuleFilterSettings:
    cpv_prefixes: tuple[str, ...]
    team_words: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FetchSettings:
    pace_seconds: float
    window_hours: int
    retries: int
    retry_wait_seconds: float
    rate_limit_wait_seconds: float


def _default_fetch() -> FetchSettings:
    text = files("bids.assess").joinpath("defaults.toml").read_text(encoding="utf-8")
    return _fetch(_table(tomllib.loads(text), "fetch"))


def _default_split_seed() -> int:
    text = files("bids.assess").joinpath("defaults.toml").read_text(encoding="utf-8")
    return _int(_table(tomllib.loads(text), "split"), "seed")


@dataclass(frozen=True, slots=True)
class Settings:
    caps: Caps
    rule_filter: RuleFilterSettings
    prices: Mapping[str, Price] = field(default_factory=dict[str, Price])
    sample_turned_down: int = 10
    fetch: FetchSettings = field(default_factory=_default_fetch)
    split_seed: int = field(default_factory=_default_split_seed)

    def price_for(self, deployment: str) -> Price:
        try:
            return self.prices[deployment]
        except KeyError:
            raise ConfigError(
                f'no price for deployment "{deployment}": add [prices.{deployment}] '
                "to src/bids/assess/defaults.toml"
            ) from None


def load_settings(path: Path | None = None) -> Settings:
    """Read the config file; the committed defaults when no path is given."""
    if path is None:
        text = files("bids.assess").joinpath("defaults.toml").read_text(encoding="utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    data: dict[str, object] = tomllib.loads(text)
    caps_table = _table(data, "caps")
    caps = Caps(
        max_notices=_int(caps_table, "max_notices"),
        max_cost_gbp=_number(caps_table, "max_cost_gbp"),
    )
    rules = _table(data, "rule_filter")
    labelling = _table(data, "labelling")
    sample_turned_down = _int(labelling, "sample_turned_down")
    if sample_turned_down < 0:
        raise ConfigError('"sample_turned_down" must be non-negative')
    prices = _table(data, "prices", required=False)
    fetch = _fetch(_table(data, "fetch")) if "fetch" in data else _default_fetch()
    return Settings(
        caps=caps,
        fetch=fetch,
        split_seed=_int(_table(data, "split"), "seed")
        if "split" in data
        else _default_split_seed(),
        rule_filter=RuleFilterSettings(
            cpv_prefixes=_texts(rules, "cpv_prefixes"),
            team_words=_texts(rules, "team_words"),
        ),
        sample_turned_down=sample_turned_down,
        prices={
            name: Price(
                input_per_million_gbp=_number(table, "input_per_million_gbp"),
                output_per_million_gbp=_number(table, "output_per_million_gbp"),
            )
            for name, table in ((name, _table(prices, name)) for name in prices)
        },
    )


def _fetch(table: Mapping[str, object]) -> FetchSettings:
    result = FetchSettings(
        pace_seconds=_number(table, "pace_seconds"),
        window_hours=_int(table, "window_hours"),
        retries=_int(table, "retries"),
        retry_wait_seconds=_number(table, "retry_wait_seconds"),
        rate_limit_wait_seconds=_number(table, "rate_limit_wait_seconds"),
    )
    for name in ("pace_seconds", "retry_wait_seconds", "rate_limit_wait_seconds"):
        value = getattr(result, name)
        if not math.isfinite(value) or value < 0:
            raise ConfigError(f'"{name}" must be finite and non-negative')
    if result.window_hours <= 0:
        raise ConfigError('"window_hours" must be positive')
    if result.retries < 0:
        raise ConfigError('"retries" must be non-negative')
    return result


def _table(data: Mapping[str, object], name: str, *, required: bool = True) -> dict[str, object]:
    value = data.get(name)
    if value is None and not required:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"missing table [{name}]")
    return cast("dict[str, object]", value)


def _int(data: Mapping[str, object], name: str) -> int:
    value = data.get(name)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise ConfigError(f'"{name}" must be a whole number')


def _number(data: Mapping[str, object], name: str) -> float:
    value = data.get(name)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    raise ConfigError(f'"{name}" must be a number')


def _texts(data: Mapping[str, object], name: str) -> tuple[str, ...]:
    value = data.get(name)
    if isinstance(value, list):
        items = cast("list[object]", value)
        texts = tuple(item for item in items if isinstance(item, str))
        if len(texts) == len(items):
            return texts
    raise ConfigError(f'"{name}" must be a list of text')
