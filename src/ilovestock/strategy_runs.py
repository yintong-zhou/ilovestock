"""Local snapshots of opt-in strategy runs."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4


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
