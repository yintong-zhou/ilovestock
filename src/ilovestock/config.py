"""Config: built-in defaults < TOML file < CLI options."""

import dataclasses
import json
import math
import os
import re
import threading
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

CONFIG_PATH = Path.home() / ".config" / "ilovestock" / "config.toml"
MAX_RISK_PCT = 2.0  # method: above 2% per trade destroys the account
MAX_POSITION_PCT = 10.0  # method: a single stock is always at most 10% of the portfolio
MAX_SCREEN_CANDIDATES = 500  # a screen this large takes about 25 minutes
ENTRY_MODES = ("breakout", "pullback", "restart")
GROWTH_BASES = ("qoq", "yoy")
PLUS_SOURCES = ("yahoo", "auto", "sec")
_lock = threading.Lock()  # web routes run in a thread pool: two tabs may save at once

TEMPLATE = """\
# ilovestock config. CLI options override these values.

[portfolio]
capital = 20000          # equity portfolio capital
risk_pct = 1.0           # max loss per trade (%); above 2 -> rejected
max_position_pct = 10    # max weight per stock (%); above 10 -> rejected

[plan]
r_multiple = 3           # take profit in R; below 2 -> trade discarded
entry_mode = "breakout"  # breakout | pullback | restart

[fundamental]
growth_basis = "qoq"     # qoq (Yahoo, vs last quarter: the method) | yoy (Finviz, vs a year ago)
sales_growth_min = 20
eps_growth_min = 15
roe_min = 15
institutional_own_max = 80

[market_cap]             # band upper bounds, millions USD (Finviz bands)
nano_max = 50
micro_max = 300
small_max = 2000
mid_max = 10000
large_max = 200000

[screener]               # Finviz candidates checked one by one, a few seconds each; 1 to 500
max_candidates = 100
max_candidates_large = 200  # with large and giant caps (--include-large)

[network]                # Finviz and Yahoo use these in order; SEC EDGAR always direct
# If every proxy fails, the request goes direct: Finviz/Yahoo then see your IP.
proxies = []             # e.g. ["http://user:pass@host:8080"]
sec_contact_email = ""  # iGrowth+ uses this to identify SEC EDGAR requests
# iGrowth+ fundamentals: "yahoo", "sec" (SEC EDGAR filings) or "auto" (Yahoo, then SEC EDGAR
# for each quarterly value Yahoo lacks). "sec" and "auto" need sec_contact_email.
plus_source = "yahoo"
"""
DEFAULTS: dict[str, dict] = tomllib.loads(TEMPLATE)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    capital: float
    risk_pct: float
    max_position_pct: float
    r_multiple: float
    entry_mode: str
    growth_basis: str
    sales_growth_min: float
    eps_growth_min: float
    roe_min: float
    institutional_own_max: float
    nano_max: float
    micro_max: float
    small_max: float
    mid_max: float
    large_max: float
    max_candidates: int
    max_candidates_large: int
    proxies: tuple[str, ...] = ()
    sec_contact_email: str = ""
    plus_source: str = "yahoo"

    def __post_init__(self):
        if not isinstance(self.proxies, list | tuple) or not all(
            isinstance(p, str) for p in self.proxies
        ):
            raise ConfigError("proxies must be a list of URLs")
        proxies = tuple(p.strip() for p in self.proxies if p.strip())
        for i, p in enumerate(proxies, 1):
            try:
                url = urlsplit(p)
                ok = url.scheme in ("http", "https") and bool(url.hostname)
                url.port  # noqa: B018 - raises on a bad port
            except ValueError:
                ok = False
            if not ok:  # the entry may hold a password: name it by position only
                raise ConfigError(
                    f"proxies entry {i}: must be an http:// or https:// URL with a host"
                )
        object.__setattr__(self, "proxies", proxies)
        for f in dataclasses.fields(self):
            if f.name == "proxies":
                continue
            v = getattr(self, f.name)
            if f.type is str:
                ok = isinstance(v, str)
            elif f.type is bool:
                ok = type(v) is bool
            else:  # NaN/inf would slip past every range check below
                ok = type(v) in (int, float) and math.isfinite(v)
            if not ok:
                raise ConfigError(f"{f.name}: invalid value {v!r}")
        email = self.sec_contact_email.strip()
        if email and (
            not email.isascii()
            or not email.isprintable()
            or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
        ):
            raise ConfigError("Enter a valid SEC EDGAR contact email")
        object.__setattr__(self, "sec_contact_email", email)
        if self.capital <= 0:
            raise ConfigError("capital must be > 0")
        if not 0 < self.risk_pct <= MAX_RISK_PCT:
            raise ConfigError(
                f"risk_pct {self.risk_pct} rejected: must be > 0 and <= {MAX_RISK_PCT}"
            )
        if not 0 < self.max_position_pct <= MAX_POSITION_PCT:
            raise ConfigError(
                f"max_position_pct {self.max_position_pct} rejected: must be > 0 and "
                f"<= {MAX_POSITION_PCT}"
            )
        for k in ("sales_growth_min", "eps_growth_min", "roe_min"):
            if getattr(self, k) < 0:
                raise ConfigError(f"{k} must be >= 0: the method looks for growth")
        if not 0 < self.institutional_own_max <= 100:
            raise ConfigError("institutional_own_max must be between 0 and 100")
        if self.r_multiple <= 0:
            raise ConfigError("r_multiple must be > 0")
        if self.entry_mode not in ENTRY_MODES:
            raise ConfigError(f"entry_mode must be one of {ENTRY_MODES}")
        if self.growth_basis not in GROWTH_BASES:
            raise ConfigError(f"growth_basis must be one of {GROWTH_BASES}")
        if self.plus_source not in PLUS_SOURCES:
            raise ConfigError(f"plus_source must be one of {PLUS_SOURCES}")
        bands = (self.nano_max, self.micro_max, self.small_max, self.mid_max, self.large_max)
        if not 0 < bands[0] < bands[1] < bands[2] < bands[3] < bands[4]:
            raise ConfigError("market cap bands must be > 0 and increasing (nano < ... < large)")
        for k in ("max_candidates", "max_candidates_large"):
            v = getattr(self, k)
            if v != int(v) or not 1 <= v <= MAX_SCREEN_CANDIDATES:
                raise ConfigError(f"{k} must be a whole number from 1 to {MAX_SCREEN_CANDIDATES}")


def load(path: Path | None = None, overrides: dict | None = None) -> Config:
    """Defaults, then file values, then non-None overrides. Unknown keys are errors."""
    path = path or CONFIG_PATH
    values = {k: v for section in DEFAULTS.values() for k, v in section.items()}
    if path.exists():
        try:
            file = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: invalid TOML: {e}") from e
        for section, items in file.items():
            if section not in DEFAULTS or not isinstance(items, dict):
                raise ConfigError(f"{path}: unknown section [{section}]")
            for k, v in items.items():
                if (section, k) == ("network", "plus_use_sec") and type(v) is bool:
                    k, v = "plus_source", "sec" if v else "yahoo"  # before "auto" existed
                if k not in DEFAULTS[section]:
                    raise ConfigError(f"{path}: unknown key {section}.{k}")
                values[k] = v
    for k, v in (overrides or {}).items():
        if v is not None:
            values[k] = v
    return Config(**values)


def save(cfg: Config, path: Path | None = None) -> None:
    """Write through a temp file: a crash mid-write never leaves a half config."""
    path = path or CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with _lock:
        tmp.write_text(dump(cfg), encoding="utf-8")
        os.replace(tmp, path)


def dump(cfg: Config) -> str:
    """Effective config as TOML."""
    flat = dataclasses.asdict(cfg)
    lines = []
    for section, keys in DEFAULTS.items():
        lines.append(f"[{section}]")
        lines += [f"{k} = {_toml(flat[k])}" for k in keys]
        lines.append("")
    return "\n".join(lines)


def _toml(value) -> str:
    """A JSON string is a valid TOML basic string: quotes and backslashes stay escaped."""
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return repr(value)
