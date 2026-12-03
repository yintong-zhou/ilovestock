"""Positions explicitly entered by the user."""

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from ilovestock import inputs
from ilovestock.history import _locked
from ilovestock.providers.cache import _replace


class PositionExists(ValueError):
    pass


@dataclass(frozen=True)
class Position:
    ticker: str
    shares: float
    average_price: float

    def __post_init__(self):
        object.__setattr__(self, "ticker", inputs.normalize(self.ticker))
        for label, value in (("Shares", self.shares), ("Average price", self.average_price)):
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{label} must be a positive number")


def _read(path: Path) -> dict[str, Position]:
    if not path.exists():
        return {}
    positions = [Position(**row) for row in json.loads(path.read_text(encoding="utf-8"))]
    return {position.ticker: position for position in positions}


def read(path: Path) -> list[Position]:
    with _locked(path, label="portfolio"):
        return list(_read(path).values())


def _write(path: Path, positions: dict[str, Position]) -> list[Position]:
    rows = list(positions.values())
    payload = json.dumps([asdict(row) for row in rows], indent=2, allow_nan=False)
    _replace(path, lambda tmp: tmp.write_text(payload + "\n", encoding="utf-8"))
    return rows


def save(path: Path, position: Position, *, edit: bool = False) -> list[Position]:
    ticker = position.ticker
    with _locked(path, label="portfolio"):
        positions = _read(path)
        if ticker in positions:
            if not edit:
                raise PositionExists(f"{ticker} is already in your portfolio. Edit its position.")
        elif edit:
            raise KeyError(ticker)
        positions[ticker] = position
        return _write(path, positions)


def remove(path: Path, ticker: str) -> list[Position]:
    ticker = inputs.normalize(ticker)
    with _locked(path, label="portfolio"):
        positions = _read(path)
        if positions.pop(ticker, None) is None:
            return list(positions.values())
        return _write(path, positions)
