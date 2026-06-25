"""JSON read/write helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.common.models import DetectionResult


def save_json(data: dict[str, Any], path: Path, indent: int = 2) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent, ensure_ascii=False)
    return path


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_detection_result(result: DetectionResult, path: Path) -> Path:
    return save_json(result.to_dict(), path)


def load_detection_result(path: Path) -> DetectionResult:
    return DetectionResult.from_dict(load_json(path))
