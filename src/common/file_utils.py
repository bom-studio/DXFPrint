"""File and path utilities."""

from __future__ import annotations

from pathlib import Path


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def debug_output_path(output_dir: Path, stem: str, suffix: str) -> Path:
    return ensure_dir(output_dir / "debug") / f"{stem}{suffix}"


def detection_result_path(output_dir: Path) -> Path:
    return output_dir / "detection_result.json"


def stem_from_path(path: Path) -> str:
    return path.stem
