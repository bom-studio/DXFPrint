"""Window-plot PDF export from original DXF (no entity copy)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from src.common.file_utils import ensure_dir, stem_from_path
from src.common.json_io import load_detection_result
from src.common.models import DetectionResult, PrintOptions, SheetStatus
from src.dxf_pipeline.pdf_merge import merge_pdf_files
from src.dxf_pipeline.plot_backends import get_plot_backend
from src.dxf_pipeline.plot_backends.base import WindowPlotResult
from src.dxf_pipeline.sheet_ordering import sort_sheets_reading_order

logger = logging.getLogger("dxf_pdf_splitter")


def plot_windows_from_detection(
    source_dxf_path: Path,
    detection_result: DetectionResult,
    output_dir: Path,
    options: PrintOptions | None = None,
) -> WindowPlotResult:
    """Plot each final selected sheet bbox as an A3 PDF window from the original DXF."""
    options = options or PrintOptions()
    source_path = Path(source_dxf_path).resolve()
    output_dir = ensure_dir(output_dir / "print")
    stem = stem_from_path(source_path)

    selected = sort_sheets_reading_order(
        [s for s in detection_result.sheets if s.status == SheetStatus.SELECTED and s.is_final],
        log=True,
    )
    if not selected:
        logger.warning("[plot] No final selected sheets to plot")
        return WindowPlotResult(output_dir=output_dir, backend=options.backend)

    backend = get_plot_backend(options.backend)
    if options.backend == "autocad" and not backend.is_available():
        logger.warning("[plot] AutoCAD not available; falling back to manual guide backend")
        backend = get_plot_backend("manual")

    result = backend.plot_sheets(source_path, selected, output_dir, stem, options)
    result.output_dir = output_dir

    if options.backend == "autocad" and result.sheets:
        existing = [s.pdf_path for s in result.sheets if s.pdf_path.is_file()]
        if len(existing) < len(result.sheets):
            logger.warning(
                "[plot] Only %d/%d PDFs created by AutoCAD; generating manual guide too",
                len(existing),
                len(result.sheets),
            )
            from src.dxf_pipeline.plot_backends.manual import ManualPlotBackend

            guide_result = ManualPlotBackend().plot_sheets(
                source_path, selected, output_dir, stem, options
            )
            result.guide_path = guide_result.guide_path

    if options.merge_pdf and result.sheets:
        pdf_paths = [s.pdf_path for s in result.sheets if s.pdf_path.is_file()]
        if pdf_paths:
            merged_path = output_dir / f"{stem}_all_sheets_A3.pdf"
            try:
                merge_pdf_files(pdf_paths, merged_path)
                result.merged_pdf_path = merged_path
                logger.info("[plot] Merged PDF saved: %s", merged_path)
            except Exception as exc:
                logger.error("[plot] PDF merge failed: %s", exc)

    manifest_path = output_dir / "plot_manifest.json"
    manifest = {
        "source": str(source_path),
        "backend": result.backend,
        "paper_size": options.paper_size,
        "plot_device": options.plot_device,
        "sheet_count": len(result.sheets),
        "merged_pdf": str(result.merged_pdf_path) if result.merged_pdf_path else None,
        "guide_path": str(result.guide_path) if result.guide_path else None,
        "sheets": [
            {
                "sheet_no": s.export_no,
                "candidate_id": s.candidate_id,
                "bbox": [s.bbox.x1, s.bbox.y1, s.bbox.x2, s.bbox.y2],
                "pdf_path": str(s.pdf_path),
            }
            for s in result.sheets
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("[plot] Manifest: %s", manifest_path)

    return result


def plot_windows_from_json(
    source_dxf_path: Path,
    detection_json: Path,
    output_dir: Path,
    options: PrintOptions | None = None,
) -> WindowPlotResult:
    detection = load_detection_result(detection_json)
    return plot_windows_from_detection(source_dxf_path, detection, output_dir, options)
