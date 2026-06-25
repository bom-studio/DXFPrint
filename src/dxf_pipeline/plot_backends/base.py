"""Plot backend protocol for window-plot PDF export."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.common.models import BBox, PrintOptions, SheetCandidate


@dataclass
class PlotSheetResult:
    export_no: int
    candidate_id: int
    pdf_path: Path
    bbox: BBox


@dataclass
class WindowPlotResult:
    sheets: list[PlotSheetResult] = field(default_factory=list)
    output_dir: Path | None = None
    merged_pdf_path: Path | None = None
    guide_path: Path | None = None
    backend: str = ""
    message: str = ""


class PlotBackend(ABC):
    name: str = "base"

    @abstractmethod
    def plot_sheets(
        self,
        source_dxf: Path,
        sheets: list[SheetCandidate],
        output_dir: Path,
        stem: str,
        options: PrintOptions,
    ) -> WindowPlotResult:
        raise NotImplementedError

    @staticmethod
    def is_available() -> bool:
        return True
