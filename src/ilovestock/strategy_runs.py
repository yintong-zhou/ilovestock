"""Local snapshots of opt-in strategy runs."""

import json
import logging
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from ilovestock.models import Verdict
from ilovestock.strategy_config import Profile

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ArchivedEvaluation:
    verdict: Verdict | None
    price: float | None = None
    entry: float | None = None
    stop: float | None = None
    target: float | None = None
    tier: str | None = None
    score: float | None = None
    timing_phase: str | None = None
    timing_score: float | None = None
    signal: str | None = None
    exclusion: str | None = None
    entry_reason: str | None = None
    criteria: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class ArchivedAnalysis:
    id: str
    ticker: str
    profile: Profile
    analyzed_at: str
    outcome: str
    evaluation: ArchivedEvaluation | None = None


def _analysis_snapshots(directory: Path, *, clearing: bool = False):
    for path in directory.glob("*.json"):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:  # an analysis may be cleared while the list is loading
            continue
        except OSError:
            if clearing:
                raise
            logger.warning("Could not open strategy snapshot %s", path, exc_info=True)
            continue
        except ValueError:
            logger.warning("Could not read strategy snapshot %s", path, exc_info=True)
            continue
        if not isinstance(run, dict):
            continue
        # Older web snapshots used data_date for analysis and screened_on for screens.
        operation = run.get("operation")
        if operation is None and "data_date" in run and "screened_on" not in run:
            operation = "analyze"
        if operation == "analyze" and run.get("profile") in (Profile.BASELINE, Profile.IMPROVED):
            yield path, run


def clear_analyses(directory: Path) -> None:
    for path, _ in _analysis_snapshots(directory, clearing=True):
        path.unlink(missing_ok=True)


def _evaluation(row: dict, profile: Profile) -> ArchivedEvaluation:
    verdict = row.get("verdict")
    if profile == Profile.IMPROVED:
        card = row.get("scorecard") or {}
        signal = row.get("signal") or {}
        timing = row.get("timing") or {}
        sizing = row.get("sizing") or {}
        rejected = next(
            (
                rule["reason"]
                for rule in [*(row.get("universe") or []), *(row.get("knockouts") or [])]
                if rule.get("status") in ("FAIL", "MISSING_DATA") and rule.get("reason")
            ),
            None,
        )
        return ArchivedEvaluation(
            verdict=Verdict.BUY
            if verdict == Verdict.BUY or (verdict is None and row.get("candidate") is True)
            else Verdict.NO_BUY,
            price=row.get("price"),
            entry=sizing.get("max_entry"),
            stop=sizing.get("stop"),
            tier=card.get("tier"),
            score=card.get("score"),
            timing_phase=timing.get("phase"),
            timing_score=timing.get("score"),
            signal=signal.get("kind"),
            exclusion=rejected,
            entry_reason=next(iter(row.get("entry_reasons") or []), None),
        )
    plan = row.get("plan") or {}
    earnings = row.get("earnings")
    criteria = [
        *(row.get("fundamental") or []),
        *([earnings] if earnings else []),
        *(row.get("technical") or []),
    ]
    return ArchivedEvaluation(
        verdict=Verdict(verdict) if verdict in tuple(Verdict) else None,
        price=row.get("price"),
        entry=plan.get("entry"),
        stop=plan.get("stop"),
        target=plan.get("target"),
        criteria=criteria,
    )


def _safe_evaluation(path: Path, row: dict, profile: Profile) -> ArchivedEvaluation | None:
    try:
        return _evaluation(row, profile)
    except (AttributeError, TypeError, ValueError):  # one odd snapshot must not hide the others
        logger.warning("Could not read the evaluation in %s", path, exc_info=True)
        return None


def read_analyses(directory: Path, *, evaluation: bool = False) -> list[ArchivedAnalysis]:
    """Read the recorded strategy for each ticker in analysis snapshots."""
    analyses = []
    for path, run in _analysis_snapshots(directory):
        profile = Profile(run["profile"])
        analyzed_at = run.get("generated_at")
        if not isinstance(analyzed_at, str):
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
                ArchivedAnalysis(
                    f"{path.stem}-{i}",
                    ticker,
                    profile,
                    analyzed_at,
                    outcome,
                    _safe_evaluation(path, row, profile)
                    if evaluation and not row.get("error")
                    else None,
                )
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
