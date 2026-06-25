"""Vector PDF export from assigned DXF entities."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

from src.common.file_utils import ensure_dir, stem_from_path
from src.common.models import BBox, ExportOptions, LoadedDXF, SheetCandidate, SheetStatus
from src.dxf_pipeline.sheet_ordering import sort_sheets_reading_order
from src.dxf_pipeline.dxf_renderer import (
    RenderContext,
    RenderStats,
    draw_entity,
    identity_transform,
    rotate_cw90_around,
    set_axes_for_bbox,
    setup_sheet_clip,
    transform_bbox,
)

logger = logging.getLogger("dxf_pdf_splitter")

PDF_DPI = 300


@dataclass
class SheetExportInfo:
    export_no: int
    sheet_id: int
    pdf_path: Path
    entity_count: int
    portrait: bool
    rotated: bool
    bbox: BBox
    stats: RenderStats = field(default_factory=RenderStats)


@dataclass
class ExportResult:
    sheets: list[SheetExportInfo] = field(default_factory=list)
    output_dir: Path | None = None
    merged_pdf_path: Path | None = None


@dataclass
class _SheetRenderContext:
    portrait: bool
    rotated: bool
    orientation_log: str
    coord_transform: Callable[[float, float], tuple[float, float]]
    extra_rot: float
    display_bbox: BBox
    sheet_bbox: BBox


def export_sheets_to_pdf(
    loaded: LoadedDXF,
    sheets: list[SheetCandidate],
    output_dir: Path,
    assignments: dict[int, list[str]] | None = None,
    options: ExportOptions | None = None,
) -> ExportResult:
    """Export each selected sheet to individual vector PDFs and optionally one merged PDF."""
    options = options or ExportOptions()
    if loaded.document is None:
        raise RuntimeError("LoadedDXF has no document for PDF export")

    output_dir = ensure_dir(output_dir / "extracted")
    stem = stem_from_path(loaded.path)
    handle_map = {info.handle: info for info in loaded.entity_infos if info.handle}
    selected = sort_sheets_reading_order(
        [s for s in sheets if s.status == SheetStatus.SELECTED and s.is_final],
        log=True,
    )

    result = ExportResult(output_dir=output_dir)
    sheet_payloads: list[tuple[SheetCandidate, list[Any], _SheetRenderContext, RenderStats]] = []

    for export_no, sheet in enumerate(selected, start=1):
        handles = (
            assignments.get(sheet.id, [])
            if assignments is not None
            else sheet.assigned_entity_handles
        )
        entities = [
            handle_map[h]._entity
            for h in handles
            if h in handle_map and handle_map[h]._entity is not None
        ]
        render_ctx = _build_render_context(sheet, options)
        stats = RenderStats(assigned_total=len(entities))
        sheet_payloads.append((sheet, entities, render_ctx, stats))

        info = _export_single_sheet(
            entities=entities,
            sheet=sheet,
            export_no=export_no,
            doc=loaded.document,
            output_path=output_dir / f"{stem}_sheet_{export_no:02d}.pdf",
            options=options,
            render_ctx=render_ctx,
            stats=stats,
        )
        result.sheets.append(info)

    logger.info("[pdf] Exported individual PDFs: %d", len(result.sheets))

    if options.merge_pdf and sheet_payloads:
        merged_path = output_dir / f"{stem}_all_sheets.pdf"
        _export_merged_pdf(
            sheet_payloads=sheet_payloads,
            doc=loaded.document,
            output_path=merged_path,
            options=options,
        )
        result.merged_pdf_path = merged_path
        logger.info("[pdf] Merged PDF saved: %s", merged_path)

    return result


def _build_render_context(sheet: SheetCandidate, options: ExportOptions) -> _SheetRenderContext:
    bb = sheet.bbox
    portrait = bb.height > bb.width
    rotated = portrait and options.rotate_portrait

    cx, cy = bb.center
    if rotated:
        coord_transform = lambda x, y: rotate_cw90_around(x, y, cx, cy)
        extra_rot = -90.0
        display_bbox = transform_bbox(bb, coord_transform)
        orientation_log = "portrait -> rotated clockwise 90°"
    else:
        coord_transform = identity_transform
        extra_rot = 0.0
        display_bbox = bb
        orientation_log = "landscape" if bb.width >= bb.height else "portrait"

    return _SheetRenderContext(
        portrait=portrait,
        rotated=rotated,
        orientation_log=orientation_log,
        coord_transform=coord_transform,
        extra_rot=extra_rot,
        display_bbox=display_bbox,
        sheet_bbox=bb,
    )


def _build_entity_render_context(
    sheet_render: _SheetRenderContext,
    options: ExportOptions,
) -> RenderContext:
    clip_bbox = (
        transform_bbox(sheet_render.sheet_bbox, sheet_render.coord_transform)
        if sheet_render.rotated
        else sheet_render.sheet_bbox
    )
    return RenderContext(
        skip_text=options.skip_text,
        text_scale=options.text_scale,
        min_font_size=options.min_font_size,
        max_font_size=options.max_font_size,
        sheet_bbox=sheet_render.sheet_bbox,
        clip_bbox=clip_bbox,
    )


def _figure_size_for_bbox(display_bbox: BBox) -> tuple[float, float]:
    display_w = display_bbox.width or 1.0
    display_h = display_bbox.height or 1.0
    aspect = display_w / display_h
    fig_w = 11.0
    fig_h = fig_w / aspect
    return fig_w, fig_h


def _render_entities_on_axes(
    ax: Any,
    entities: list[Any],
    doc: Any,
    options: ExportOptions,
    render_ctx: _SheetRenderContext,
    stats: RenderStats,
) -> None:
    entity_render_ctx = _build_entity_render_context(render_ctx, options)
    clip_patch = setup_sheet_clip(ax, entity_render_ctx.clip_bbox or render_ctx.display_bbox)

    for entity in entities:
        draw_entity(
            ax,
            entity,
            doc,
            color="black",
            linewidth=options.linewidth,
            transform=render_ctx.coord_transform,
            extra_rotation_deg=render_ctx.extra_rot,
            render_ctx=entity_render_ctx,
            stats=stats,
            clip_patch=clip_patch,
        )
    set_axes_for_bbox(ax, render_ctx.display_bbox, margin=options.margin)


def _log_sheet_render_stats(sheet_id: int, stats: RenderStats) -> None:
    logger.info(
        "[pdf] Sheet %02d assigned=%d rendered_lines=%d rendered_curves=%d "
        "skipped_text=%d skipped_oob=%d skipped_unsupported=%d",
        sheet_id,
        stats.assigned_total,
        stats.rendered_lines,
        stats.rendered_curves,
        stats.skipped_text,
        stats.skipped_out_of_bbox,
        stats.skipped_unsupported,
    )


def _export_single_sheet(
    entities: list[Any],
    sheet: SheetCandidate,
    export_no: int,
    doc: Any,
    output_path: Path,
    options: ExportOptions,
    render_ctx: _SheetRenderContext | None = None,
    stats: RenderStats | None = None,
) -> SheetExportInfo:
    bb = sheet.bbox
    render_ctx = render_ctx or _build_render_context(sheet, options)
    stats = stats or RenderStats(assigned_total=len(entities))

    fig_w, fig_h = _figure_size_for_bbox(render_ctx.display_bbox)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=PDF_DPI)
    _render_entities_on_axes(ax, entities, doc, options, render_ctx, stats)
    fig.tight_layout(pad=0)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        output_path,
        format="pdf",
        bbox_inches="tight",
        pad_inches=0,
        facecolor="white",
        edgecolor="none",
    )
    plt.close(fig)

    logger.info(
        "[pdf] Sheet %02d (candidate #%d) bbox=(%.2f, %.2f, %.2f, %.2f)",
        export_no,
        sheet.id,
        bb.x1,
        bb.y1,
        bb.x2,
        bb.y2,
    )
    _log_sheet_render_stats(export_no, stats)
    if render_ctx.rotated:
        logger.info(
            "[pdf] Sheet %02d portrait detected (w=%.1f, h=%.1f) -> rotated clockwise 90° for export",
            export_no,
            bb.width,
            bb.height,
        )
    logger.info("[pdf] Orientation: %s", render_ctx.orientation_log)
    logger.info("[pdf] Saved: %s", output_path)

    return SheetExportInfo(
        export_no=export_no,
        sheet_id=sheet.id,
        pdf_path=output_path,
        entity_count=len(entities),
        portrait=render_ctx.portrait,
        rotated=render_ctx.rotated,
        bbox=bb,
        stats=stats,
    )


def _export_merged_pdf(
    sheet_payloads: list[tuple[SheetCandidate, list[Any], _SheetRenderContext, RenderStats]],
    doc: Any,
    output_path: Path,
    options: ExportOptions,
) -> None:
    """Write one multi-page vector PDF; each page uses the same render rules as individual export."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(output_path) as pdf:
        for export_no, (sheet, entities, render_ctx, stats) in enumerate(sheet_payloads, start=1):
            fig_w, fig_h = _figure_size_for_bbox(render_ctx.display_bbox)
            fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=PDF_DPI)
            _render_entities_on_axes(
                ax, entities, doc, options, render_ctx, RenderStats(assigned_total=len(entities))
            )
            fig.tight_layout(pad=0)
            fig.savefig(
                pdf,
                format="pdf",
                bbox_inches="tight",
                pad_inches=0,
                facecolor="white",
                edgecolor="none",
            )
            plt.close(fig)
            logger.debug(
                "[pdf] Merged page sheet %02d (candidate #%d) rendered",
                export_no,
                sheet.id,
            )
