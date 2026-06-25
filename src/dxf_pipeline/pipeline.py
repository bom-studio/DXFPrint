"""Orchestrates DXF load, preview, frame detection, and PDF export."""

from __future__ import annotations

import logging
from pathlib import Path

from src.common.file_utils import debug_output_path, detection_result_path, stem_from_path
from src.common.json_io import load_detection_result, save_detection_result
from src.common.models import (
    DetectionOptions,
    DetectionResult,
    DxfSheetExportOptions,
    ExportOptions,
    LoadedDXF,
    PrintOptions,
    SheetStatus,
)
from src.dxf_pipeline.diagnostics import diagnose_dxf
from src.dxf_pipeline.dxf_loader import get_modelspace_entities, load_dxf_document
from src.dxf_pipeline.entity_assigner import AssignOptions, assign_entities_to_sheets
from src.dxf_pipeline.frame_detector import detect_frame_candidates
from src.dxf_pipeline.frame_filters import filter_frame_candidates
from src.dxf_pipeline.frame_normalize import log_detection_summary, normalize_final_selected_sheets
from src.dxf_pipeline.dxf_sheet_exporter import DxfSheetExportResult, export_selected_sheets_to_dxf
from src.dxf_pipeline.plot_backends.base import WindowPlotResult
from src.dxf_pipeline.window_plot_exporter import plot_windows_from_detection, plot_windows_from_json
from src.dxf_pipeline.pdf_exporter import ExportResult, export_sheets_to_pdf
from src.dxf_pipeline.preview_renderer import (
    render_detection_debug_preview,
    render_full_dxf_preview,
)

logger = logging.getLogger("dxf_pdf_splitter")


def run_diagnose(input_path: Path, output_dir: Path) -> LoadedDXF:
    """Load DXF, print diagnostics, and save full preview PNG."""
    loaded = diagnose_dxf(input_path)

    stem = stem_from_path(input_path)
    preview_path = debug_output_path(output_dir, f"{stem}_full_preview", ".png")
    render_full_dxf_preview(loaded, preview_path)

    return loaded


def run_detect_only(
    input_path: Path,
    output_dir: Path,
    options: DetectionOptions | None = None,
) -> DetectionResult:
    """Full detect-only pipeline: load, preview, detect, filter, save results."""
    options = options or DetectionOptions()
    output_dir.mkdir(parents=True, exist_ok=True)

    loaded = load_dxf_document(input_path)
    result = _detect_frames(loaded, input_path, output_dir, options)

    json_path = detection_result_path(output_dir)
    save_detection_result(result, json_path)
    logger.info("[pipeline] Saved detection result: %s", json_path)

    stem = stem_from_path(input_path)
    debug_path = debug_output_path(output_dir, f"{stem}_detected_frames", ".png")
    render_detection_debug_preview(loaded, result, debug_path)
    result.metadata["debug_preview_path"] = str(debug_path)

    return result


def _detect_frames(
    loaded: LoadedDXF,
    input_path: Path,
    output_dir: Path,
    options: DetectionOptions,
) -> DetectionResult:
    stem = stem_from_path(input_path)
    preview_path = debug_output_path(output_dir, f"{stem}_full_preview", ".png")
    render_full_dxf_preview(loaded, preview_path)

    entities = get_modelspace_entities(loaded)
    raw_candidates = detect_frame_candidates(entities, options, loaded.document)
    filtered = filter_frame_candidates(
        raw_candidates, loaded.overall_bbox, options, loaded.entity_infos
    )
    log_detection_summary(len(raw_candidates), filtered)

    return DetectionResult(
        source_path=input_path.resolve(),
        overall_bbox=loaded.overall_bbox,
        sheets=filtered,
        metadata={
            "dxf_version": loaded.dxf_version,
            "entity_count": loaded.entity_count,
            "entity_type_counts": loaded.entity_type_counts,
            "failed_bbox_count": loaded.failed_bbox_count,
            "units": loaded.units,
            "detection_options": options.to_dict(),
            "raw_candidate_count": len(raw_candidates),
            "selected_count": len([s for s in filtered if s.is_final]),
            "final_selected_count": len([s for s in filtered if s.is_final]),
            "removed_count": len([s for s in filtered if s.status.value == "removed"]),
            "preview_path": str(preview_path),
        },
    )


def run_export_only(
    input_path: Path,
    output_dir: Path,
    detection_json: Path,
    export_options: ExportOptions | None = None,
) -> ExportResult:
    """Load DXF + detection JSON, assign entities, export PDFs."""
    export_options = export_options or ExportOptions()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not detection_json.is_file():
        raise FileNotFoundError(f"Detection JSON not found: {detection_json}")

    loaded = load_dxf_document(input_path)
    detection = load_detection_result(detection_json)
    _ensure_final_sheets_normalized(detection)

    export_result = _assign_and_export(loaded, detection, output_dir, export_options)
    save_detection_result(detection, detection_json)
    return export_result


def run_full_pipeline(
    input_path: Path,
    output_dir: Path,
    detection_options: DetectionOptions | None = None,
    export_options: ExportOptions | None = None,
    *,
    save_detection: bool = True,
) -> tuple[DetectionResult, ExportResult]:
    """Detect frames, assign entities, and export PDFs."""
    detection_options = detection_options or DetectionOptions()
    export_options = export_options or ExportOptions()
    output_dir.mkdir(parents=True, exist_ok=True)

    loaded = load_dxf_document(input_path)
    detection = _detect_frames(loaded, input_path, output_dir, detection_options)

    if save_detection:
        json_path = detection_result_path(output_dir)
        save_detection_result(detection, json_path)
        logger.info("[pipeline] Saved detection result: %s", json_path)

        stem = stem_from_path(input_path)
        debug_path = debug_output_path(output_dir, f"{stem}_detected_frames", ".png")
        render_detection_debug_preview(loaded, detection, debug_path)

    export_result = _assign_and_export(loaded, detection, output_dir, export_options)

    if save_detection:
        save_detection_result(detection, detection_result_path(output_dir))

    return detection, export_result


def _ensure_final_sheets_normalized(detection: DetectionResult) -> None:
    """Re-normalize sheets from JSON so export count matches green overlay boxes."""
    overall_area = detection.overall_bbox.area if detection.overall_bbox else 0.0
    options = DetectionOptions()
    raw = len(detection.sheets)
    normalize_final_selected_sheets(detection.sheets, overall_area, options)
    log_detection_summary(raw, detection.sheets)


def _assign_and_export(
    loaded: LoadedDXF,
    detection: DetectionResult,
    output_dir: Path,
    export_options: ExportOptions,
) -> ExportResult:
    assign_opts = AssignOptions(
        overlap_threshold=export_options.overlap_threshold,
        include_frame=export_options.include_frame,
        strict_assign=export_options.strict_assign,
    )
    assignments = assign_entities_to_sheets(
        loaded.entity_infos,
        detection.sheets,
        assign_opts,
    )

    export_result = export_sheets_to_pdf(
        loaded,
        detection.sheets,
        output_dir,
        assignments,
        export_options,
    )

    detection.metadata["export"] = {
        "sheet_count": len(export_result.sheets),
        "paths": [str(s.pdf_path) for s in export_result.sheets],
        "merged_pdf_path": (
            str(export_result.merged_pdf_path) if export_result.merged_pdf_path else None
        ),
    }

    return export_result


def export_detection_to_pdf(
    loaded: LoadedDXF,
    detection: DetectionResult,
    output_dir: Path,
    export_options: ExportOptions | None = None,
) -> ExportResult:
    """Assign entities and export selected sheets to PDF (GUI / programmatic use)."""
    export_options = export_options or ExportOptions()
    output_dir.mkdir(parents=True, exist_ok=True)
    return _assign_and_export(loaded, detection, output_dir, export_options)


def run_export_dxf_sheets(
    input_path: Path,
    output_dir: Path,
    detection_json: Path,
    dxf_options: DxfSheetExportOptions | None = None,
) -> DxfSheetExportResult:
    """Load DXF + detection JSON and export each final sheet as a standalone DXF."""
    dxf_options = dxf_options or DxfSheetExportOptions()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not detection_json.is_file():
        raise FileNotFoundError(f"Detection JSON not found: {detection_json}")

    loaded = load_dxf_document(input_path)
    detection = load_detection_result(detection_json)
    _ensure_final_sheets_normalized(detection)

    return export_detection_to_dxf(loaded, detection, output_dir, dxf_options)


def export_detection_to_dxf(
    loaded: LoadedDXF,
    detection: DetectionResult,
    output_dir: Path,
    dxf_options: DxfSheetExportOptions | None = None,
) -> DxfSheetExportResult:
    """Export selected final sheets to standalone DXF files (GUI / programmatic use)."""
    dxf_options = dxf_options or DxfSheetExportOptions()
    output_dir.mkdir(parents=True, exist_ok=True)

    if loaded.document is None:
        raise RuntimeError("LoadedDXF has no document for DXF export")

    result = export_selected_sheets_to_dxf(
        loaded.path,
        detection,
        output_dir,
        dxf_options,
        source_doc=loaded.document,
    )

    detection.metadata["dxf_export"] = {
        "sheet_count": len(result.sheets),
        "manifest_path": str(result.manifest_path) if result.manifest_path else None,
        "paths": [str(s.dxf_path) for s in result.sheets],
    }
    return result


def run_plot_windows(
    input_path: Path,
    output_dir: Path,
    detection_json: Path,
    print_options: PrintOptions | None = None,
) -> WindowPlotResult:
    """Plot selected sheet windows from original DXF to A3 PDFs (CAD plot engine)."""
    print_options = print_options or PrintOptions()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not detection_json.is_file():
        raise FileNotFoundError(f"Detection JSON not found: {detection_json}")

    return plot_windows_from_json(input_path, detection_json, output_dir, print_options)


def plot_detection_windows(
    detection: DetectionResult,
    output_dir: Path,
    print_options: PrintOptions | None = None,
) -> WindowPlotResult:
    """GUI / programmatic window plot from detection result."""
    print_options = print_options or PrintOptions()
    output_dir.mkdir(parents=True, exist_ok=True)
    return plot_windows_from_detection(detection.source_path, detection, output_dir, print_options)
