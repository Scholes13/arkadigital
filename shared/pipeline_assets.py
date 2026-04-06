from __future__ import annotations

import os
import shutil
from pathlib import Path

from shared.config import settings


def persist_asset(
    source_path: str,
    *,
    run_id: int,
    stage: str,
    filename: str | None = None,
) -> str:
    if not source_path or not os.path.exists(source_path):
        raise FileNotFoundError(f"Pipeline asset source not found: {source_path}")

    root = Path(settings.PIPELINE_SHARED_ROOT)
    target_dir = root / f"run_{run_id}" / stage
    target_dir.mkdir(parents=True, exist_ok=True)

    source = Path(source_path)
    target = target_dir / (filename or source.name)

    if source.resolve() == target.resolve():
        return str(target)

    shutil.copy2(source, target)
    return str(target)
