"""DWG TrueView plot backend (limited automation)."""

from __future__ import annotations

import logging
from pathlib import Path

from src.common.models import PrintOptions, SheetCandidate
from src.dxf_pipeline.plot_backends.base import PlotBackend, WindowPlotResult
from src.dxf_pipeline.plot_backends.manual import ManualPlotBackend

logger = logging.getLogger("dxf_pdf_splitter")


class TrueViewPlotBackend(PlotBackend):
    """DWG TrueView does not expose a stable Plot COM API like full AutoCAD."""

    name = "trueview"

    @staticmethod
    def is_available() -> bool:
        return False

    def plot_sheets(
        self,
        source_dxf: Path,
        sheets: list[SheetCandidate],
        output_dir: Path,
        stem: str,
        options: PrintOptions,
    ) -> WindowPlotResult:
        logger.warning(
            "[plot] DWG TrueView COM plot automation is not supported. "
            "Generating manual window plot guide instead."
        )
        result = ManualPlotBackend().plot_sheets(source_dxf, sheets, output_dir, stem, options)
        result.backend = self.name
        result.message = (
            "DWG TrueView automated window plot is not available. "
            "Use window_plot_guide.txt for manual plotting in TrueView."
        )
        return result
