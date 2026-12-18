"""Champion/challenger model promotion gate and one-command rollback."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from src.models.artifacts import verify_manifest


def decide_promotion(
    *,
    challenger_mae: float,
    champion_mae: float,
    seasonal_baseline_mae: float,
) -> tuple[bool, str]:
    """Promote only if challenger beats BOTH current champion AND seasonal baseline."""
    if challenger_mae >= seasonal_baseline_mae:
        return (
            False,
            f"Rejected: challenger MAE ({challenger_mae:.3f}) does not beat "
            f"seasonal baseline ({seasonal_baseline_mae:.3f}).",
        )
    if challenger_mae >= champion_mae:
        return (
            False,
            f"Rejected: challenger MAE ({challenger_mae:.3f}) does not beat "
            f"current champion ({champion_mae:.3f}).",
        )
    return (
        True,
        f"Promoted: challenger MAE ({challenger_mae:.3f}) beats champion ({champion_mae:.3f}) "
        f"and seasonal baseline ({seasonal_baseline_mae:.3f}).",
    )


def backup_manifest_before_promotion(
    manifest_path: Path = Path("models/manifest.json"),
    backup_path: Path = Path("models/previous_manifest.json"),
    signing_key: str | None = None,
) -> None:
    """Save a verified copy of the current manifest before promoting a challenger."""
    if manifest_path.is_file():
        verify_manifest(manifest_path, signing_key=signing_key)
        backup_path.write_text(manifest_path.read_text(encoding="utf-8"), encoding="utf-8")


def rollback_model(
    manifest_path: Path = Path("models/manifest.json"),
    backup_path: Path = Path("models/previous_manifest.json"),
    signing_key: str | None = None,
) -> dict[str, Any]:
    """One-command rollback to the previous verified manifest."""
    if not backup_path.is_file():
        raise FileNotFoundError(f"No previous manifest backup found at {backup_path}")
    prev = verify_manifest(backup_path, signing_key=signing_key)
    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(prev, indent=2), encoding="utf-8")
    os.replace(tmp, manifest_path)
    return {"rolled_back_to": prev.get("version"), "status": "ok"}
