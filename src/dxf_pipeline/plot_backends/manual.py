"""Manual window-plot guide generator (no CAD automation)."""

from __future__ import annotations

import logging
from pathlib import Path

from src.common.models import PrintOptions, SheetCandidate
from src.dxf_pipeline.plot_backends.base import PlotBackend, PlotSheetResult, WindowPlotResult

logger = logging.getLogger("dxf_pdf_splitter")


class ManualPlotBackend(PlotBackend):
    name = "manual"

    def plot_sheets(
        self,
        source_dxf: Path,
        sheets: list[SheetCandidate],
        output_dir: Path,
        stem: str,
        options: PrintOptions,
    ) -> WindowPlotResult:
        output_dir.mkdir(parents=True, exist_ok=True)
        guide_path = output_dir / "window_plot_guide.txt"

        lines = [
            "DXF Window Plot Guide (Manual)",
            "=" * 60,
            f"Source DXF: {source_dxf.resolve()}",
            f"Plot device: {options.plot_device}",
            f"Paper size: {options.paper_size} (landscape)",
            f"Plot area: Window",
            f"Fit to paper: {options.fit_to_paper}",
            f"Center plot: {options.center_plot}",
            f"Lineweights: {options.lineweights}",
            "",
            "For each sheet below:",
            "  1. Open the source DXF in AutoCAD / DWG TrueView",
            "  2. Plot → Window → pick lower-left and upper-right corners",
            "  3. Paper: A3, Landscape",
            "  4. Scale: Fit to paper",
            "  5. Center the plot",
            "  6. Plot to file (PDF)",
            "",
        ]

        sheet_results: list[PlotSheetResult] = []
        for export_no, sheet in enumerate(sheets, start=1):
            bb = sheet.bbox
            pdf_name = f"{stem}_sheet_{export_no:02d}.pdf"
            rotation = _rotation_note(bb, options)
            lines.extend(
                [
                    f"Sheet {export_no:02d} (candidate #{sheet.id})",
                    f"  PDF output: {output_dir / pdf_name}",
                    f"  Window lower-left:  x={bb.x1:.4f}, y={bb.y1:.4f}",
                    f"  Window upper-right: x={bb.x2:.4f}, y={bb.y2:.4f}",
                    f"  Size: {bb.width:.2f} x {bb.height:.2f}",
                    f"  Plot rotation: {rotation}",
                    "",
                ]
            )
            sheet_results.append(
                PlotSheetResult(
                    export_no=export_no,
                    candidate_id=sheet.id,
                    pdf_path=output_dir / pdf_name,
                    bbox=bb,
                )
            )

        lines.append(f"Merged PDF (after all sheets): {output_dir / f'{stem}_all_sheets_A3.pdf'}")
        guide_path.write_text("\n".join(lines), encoding="utf-8")
        logger.info("[plot] Manual guide written: %s", guide_path)

        return WindowPlotResult(
            sheets=sheet_results,
            output_dir=output_dir,
            guide_path=guide_path,
            backend=self.name,
            message="Manual plot guide generated. Plot each window in CAD using the guide.",
        )


def _rotation_note(bb, options: PrintOptions) -> str:
    if bb.height > bb.width and options.rotate_portrait:
        return "90 degrees (portrait sheet on A3 landscape)"
    return "0 degrees"
