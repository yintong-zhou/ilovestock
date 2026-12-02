"""Local snapshots of opt-in strategy runs."""

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from ilovestock.strategy_config import Profile

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ArchivedAnalysis:
    id: str
    ticker: str
    profile: Profile
    analyzed_at: str
    outcome: str


def read_analyses(directory: Path) -> list[ArchivedAnalysis]:
    """Read the recorded strategy for each ticker in analysis snapshots."""
    analyses = []
    for path in directory.glob("*.json"):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("Could not read strategy snapshot %s", path, exc_info=True)
            continue
        if not isinstance(run, dict):
            continue
        # Older web snapshots used data_date for analysis and screened_on for screens.
        operation = run.get("operation", "analyze" if "data_date" in run else None)
        profile = run.get("profile")
        analyzed_at = run.get("generated_at")
        if (
            operation != "analyze"
            or profile not in (Profile.BASELINE, Profile.IMPROVED)
            or not isinstance(analyzed_at, str)
        ):
            continue
        payload = run.get("improved") if profile == Profile.IMPROVED else run
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            continue
        for i, row in enumerate(results):
            if not isinstance(row, dict) or not isinstance(ticker := row.get("ticker"), str):
                continue
            if row.get("error"):
                outcome = "Data error"
            elif profile == Profile.IMPROVED:
                outcome = "Entry candidate" if row.get("candidate") is True else "No entry"
            else:
                verdict = row.get("verdict")
                outcome = verdict if isinstance(verdict, str) else "N/D"
            analyses.append(
                ArchivedAnalysis(f"{path.stem}-{i}", ticker, Profile(profile), analyzed_at, outcome)
            )
    return sorted(analyses, key=lambda row: row.analyzed_at, reverse=True)


def save_run(directory: Path, payload: dict, now: datetime) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{now:%Y-%m-%d_%H%M%S}-{payload['profile']}-{uuid4().hex}.json"
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=directory, encoding="utf-8", delete=False
        ) as file:
            temp = Path(file.name)
            json.dump(
                {"generated_at": now.isoformat(), **payload},
                file,
                default=str,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return path
