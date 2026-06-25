"""CLI command handlers."""

from __future__ import annotations

import logging
from pathlib import Path

from src.common.logging_utils import setup_logging
from src.common.models import DetectionOptions, DxfSheetExportOptions, ExportOptions, PrintOptions
from src.dxf_pipeline.pipeline import (
    run_detect_only,
    run_diagnose,
    run_export_dxf_sheets,
    run_export_only,
    run_full_pipeline,
    run_plot_windows,
)

logger = logging.getLogger("dxf_pdf_splitter")


def _build_detection_options(args) -> DetectionOptions:
    return DetectionOptions(
        min_frame_area_ratio=args.min_frame_area_ratio,
        max_frame_area_ratio=args.max_frame_area_ratio,
        min_width=args.min_width,
        min_height=args.min_height,
        detect_small_frames=args.small_frames,
        min_frame_area_ratio_small=args.min_frame_area_ratio_small,
        small_frame_entity_count_threshold=args.small_frame_entity_count,
        small_frame_row_align_tolerance=args.small_frame_row_align_tolerance,
        min_absolute_frame_width=args.min_absolute_frame_width,
        min_absolute_frame_height=args.min_absolute_frame_height,
        min_relative_to_median_size_ratio=args.min_relative_to_median_size_ratio,
    )


def _build_export_options(args) -> ExportOptions:
    skip_text = False if getattr(args, "include_text", False) else args.skip_text
    return ExportOptions(
        margin=args.margin,
        rotate_portrait=args.rotate_portrait,
        include_frame=args.include_frame,
        overlap_threshold=args.overlap_threshold,
        merge_pdf=args.merge_pdf,
        skip_text=skip_text,
        text_scale=args.text_scale,
        strict_assign=args.strict_assign,
    )


def _build_dxf_export_options(args) -> DxfSheetExportOptions:
    return DxfSheetExportOptions(
        move_to_origin=args.move_to_origin,
    )


def _build_print_options(args) -> PrintOptions:
    plot_style = getattr(args, "plot_style", None)
    return PrintOptions(
        paper_size=args.paper_size,
        plot_device=args.plot_device,
        plot_style=plot_style,
        lineweights=args.lineweights,
        center_plot=args.center_plot,
        fit_to_paper=args.fit_to_paper,
        rotate_portrait=args.rotate_portrait,
        merge_pdf=args.merge_pdf,
        backend=args.plot_backend,
        monochrome=bool(plot_style and "monochrome" in plot_style.lower()),
    )


def run_cli(args) -> int:
    setup_logging(logging.DEBUG if args.verbose else logging.INFO)

    input_path = Path(args.input).resolve()
    output_dir = Path(args.output).resolve()

    if not input_path.is_file():
        logger.error("Input file not found: %s", input_path)
        return 1

    output_dir.mkdir(parents=True, exist_ok=True)

    if args.diagnose_dxf:
        run_diagnose(input_path, output_dir)
        logger.info("[cli] Diagnose complete. Output: %s", output_dir)
        return 0

    export_options = _build_export_options(args)
    dxf_export_options = _build_dxf_export_options(args)
    print_options = _build_print_options(args)

    if getattr(args, "plot_windows", False):
        json_path = (
            Path(args.detection_json).resolve()
            if args.detection_json
            else detection_json_default(output_dir)
        )
        result = run_plot_windows(input_path, output_dir, json_path, print_options)
        logger.info("[cli] Window plot complete. Backend: %s", result.backend)
        logger.info("[cli] Sheets: %d", len(result.sheets))
        if result.merged_pdf_path:
            logger.info("[cli] Merged A3 PDF: %s", result.merged_pdf_path)
        if result.guide_path:
            logger.info("[cli] Manual guide: %s", result.guide_path)
        for info in result.sheets:
            logger.info(
                "  Sheet %02d (#%d) -> %s",
                info.export_no,
                info.candidate_id,
                info.pdf_path,
            )
        return 0

    if getattr(args, "export_dxf_sheets", False):
        json_path = (
            Path(args.detection_json).resolve()
            if args.detection_json
            else detection_json_default(output_dir)
        )
        result = run_export_dxf_sheets(input_path, output_dir, json_path, dxf_export_options)
        logger.info("[cli] DXF sheet export complete. Sheets: %d", len(result.sheets))
        if result.manifest_path:
            logger.info("[cli] Manifest: %s", result.manifest_path)
        for info in result.sheets:
            logger.info(
                "  Sheet %02d (#%d) -> %s (%d entities)",
                info.export_no,
                info.sheet_id,
                info.dxf_path,
                info.entity_count,
            )
        return 0

    if args.export_only:
        json_path = Path(args.detection_json).resolve() if args.detection_json else detection_json_default(output_dir)
        result = run_export_only(input_path, output_dir, json_path, export_options)
        logger.info("[cli] Export complete. PDFs: %d", len(result.sheets))
        if result.merged_pdf_path:
            logger.info("[cli] Merged PDF: %s", result.merged_pdf_path)
        for info in result.sheets:
            logger.info("  Sheet %02d (#%d) -> %s", info.export_no, info.sheet_id, info.pdf_path)
        return 0

    if args.detect_only:
        options = _build_detection_options(args)
        result = run_detect_only(input_path, output_dir, options)
        selected = result.selected_sheets
        logger.info("[cli] Detection complete. Selected frames: %d", len(selected))
        for sheet in selected:
            bb = sheet.bbox
            logger.info(
                "  Frame %d: (%.2f, %.2f) - (%.2f, %.2f) [%s]",
                sheet.id,
                bb.x1,
                bb.y1,
                bb.x2,
                bb.y2,
                sheet.debug_reason,
            )
        return 0

    if args.gui:
        from src.gui.app import run_gui

        run_gui(input_path if input_path.exists() else None)
        return 0

    # Default: full pipeline (detect + export)
    detection_options = _build_detection_options(args)
    detection, export_result = run_full_pipeline(
        input_path,
        output_dir,
        detection_options,
        export_options,
    )
    logger.info(
        "[cli] Pipeline complete. Selected: %d, PDFs: %d",
        len(detection.selected_sheets),
        len(export_result.sheets),
    )
    if export_result.merged_pdf_path:
        logger.info("[cli] Merged PDF: %s", export_result.merged_pdf_path)
    for info in export_result.sheets:
        logger.info(
            "  Sheet %02d (#%d) -> %s (%d entities)",
            info.export_no,
            info.sheet_id,
            info.pdf_path,
            info.entity_count,
        )
    return 0


def detection_json_default(output_dir: Path) -> Path:
    from src.common.file_utils import detection_result_path

    return detection_result_path(output_dir)
