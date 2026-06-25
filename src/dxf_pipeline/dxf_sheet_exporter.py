"""Export selected sheet regions as standalone DXF files (entity copy, no rendering)."""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf.addons.importer import Importer
from ezdxf.entities import Insert

from src.common.file_utils import ensure_dir, stem_from_path
from src.common.models import BBox, DetectionResult, DxfSheetExportOptions, SheetCandidate, SheetStatus
from src.dxf_pipeline.dxf_bbox import entity_bbox
from src.dxf_pipeline.sheet_ordering import sort_sheets_reading_order

logger = logging.getLogger("dxf_pdf_splitter")

_TEXT_TYPES = frozenset({"TEXT", "MTEXT"})
_INSERT_TYPES = frozenset({"INSERT"})
_BBOX_INSIDE_TYPES = frozenset({"DIMENSION", "LEADER", "HATCH"})
_SKIP_ASSIGN_TYPES = frozenset({"ATTRIB", "SEQEND", "ATTDEF"})


@dataclass
class SheetExportStats:
    INSERT: int = 0
    ATTRIB_attached: int = 0
    ATTRIB_copied: int = 0
    entities_imported: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "INSERT": self.INSERT,
            "ATTRIB_attached": self.ATTRIB_attached,
            "ATTRIB_copied": self.ATTRIB_copied,
            "entities_imported": self.entities_imported,
        }


@dataclass
class DxfSheetExportInfo:
    export_no: int
    sheet_id: int
    dxf_path: Path
    bbox: BBox
    orientation: str
    entity_count: int
    export_stats: SheetExportStats = field(default_factory=SheetExportStats)


@dataclass
class DxfSheetExportResult:
    sheets: list[DxfSheetExportInfo] = field(default_factory=list)
    output_dir: Path | None = None
    manifest_path: Path | None = None
    report_path: Path | None = None
    aggregate_stats: SheetExportStats = field(default_factory=SheetExportStats)


def export_selected_sheets_to_dxf(
    source_dxf_path: Path,
    detection_result: DetectionResult,
    output_dir: Path,
    options: DxfSheetExportOptions | None = None,
    *,
    source_doc: Any | None = None,
) -> DxfSheetExportResult:
    """Copy modelspace entities per final selected sheet into individual DXF files."""
    options = options or DxfSheetExportOptions()
    source_path = Path(source_dxf_path).resolve()
    output_dir = ensure_dir(output_dir / "extracted")
    stem = stem_from_path(source_path)

    if source_doc is None:
        source_doc = _load_source_document(source_path)

    selected = sort_sheets_reading_order(
        [s for s in detection_result.sheets if s.status == SheetStatus.SELECTED and s.is_final],
        log=True,
    )
    if not selected:
        logger.warning("[dxf-export] No final selected sheets to export")
        return DxfSheetExportResult(output_dir=output_dir)

    modelspace_entities = list(source_doc.modelspace())
    assignments = assign_entities_to_sheets_for_dxf(
        modelspace_entities,
        source_doc,
        selected,
        options,
    )

    result = DxfSheetExportResult(output_dir=output_dir)
    manifest_sheets: list[dict[str, Any]] = []
    aggregate = SheetExportStats()

    for export_no, sheet in enumerate(selected, start=1):
        entities = assignments.get(sheet.id, [])
        if options.include_frame:
            entities = _append_frame_entities(entities, sheet, source_doc)

        dxf_path = output_dir / f"{stem}_sheet_{export_no:02d}.dxf"
        sheet_stats = SheetExportStats()
        count = _write_sheet_dxf(
            source_doc=source_doc,
            entities=entities,
            output_path=dxf_path,
            sheet_bbox=sheet.bbox,
            move_to_origin=options.move_to_origin,
            stats=sheet_stats,
        )
        orientation = "portrait" if sheet.bbox.height > sheet.bbox.width else "landscape"
        info = DxfSheetExportInfo(
            export_no=export_no,
            sheet_id=sheet.id,
            dxf_path=dxf_path,
            bbox=sheet.bbox,
            orientation=orientation,
            entity_count=count,
            export_stats=sheet_stats,
        )
        result.sheets.append(info)
        manifest_sheets.append(
            {
                "sheet_no": export_no,
                "candidate_id": sheet.id,
                "bbox": [sheet.bbox.x1, sheet.bbox.y1, sheet.bbox.x2, sheet.bbox.y2],
                "orientation": orientation,
                "entity_count": count,
                "dxf_path": str(dxf_path),
                "export_stats": sheet_stats.to_dict(),
            }
        )
        aggregate.INSERT += sheet_stats.INSERT
        aggregate.ATTRIB_attached += sheet_stats.ATTRIB_attached
        aggregate.ATTRIB_copied += sheet_stats.ATTRIB_copied
        aggregate.entities_imported += sheet_stats.entities_imported

        logger.info(
            "[dxf-export] Sheet %02d (candidate #%d): %d entities -> %s (INSERT=%d ATTRIB_copied=%d)",
            export_no,
            sheet.id,
            count,
            dxf_path,
            sheet_stats.INSERT,
            sheet_stats.ATTRIB_copied,
        )

    manifest_path = output_dir / "export_manifest.json"
    manifest = {
        "source": str(source_path),
        "sheet_count": len(result.sheets),
        "move_to_origin": options.move_to_origin,
        "sheets": manifest_sheets,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    result.manifest_path = manifest_path

    report_path = output_dir / "sheet_export_report.json"
    report = {
        "source": str(source_path),
        "sheet_count": len(result.sheets),
        **aggregate.to_dict(),
        "per_sheet": {
            str(s.export_no): {**s.export_stats.to_dict(), "candidate_id": s.sheet_id}
            for s in result.sheets
        },
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    result.report_path = report_path
    result.aggregate_stats = aggregate

    logger.info("[dxf-export] Exported %d DXF sheet(s)", len(result.sheets))
    logger.info("[dxf-export] Manifest: %s", manifest_path)
    logger.info("[dxf-export] Report: %s", report_path)
    logger.info(
        "[dxf-export] Totals INSERT=%d ATTRIB_attached=%d ATTRIB_copied=%d",
        aggregate.INSERT,
        aggregate.ATTRIB_attached,
        aggregate.ATTRIB_copied,
    )
    return result


def assign_entities_to_sheets_for_dxf(
    entities: list[Any],
    doc: Any,
    sheets: list[SheetCandidate],
    options: DxfSheetExportOptions,
) -> dict[int, list[Any]]:
    """Assign each entity to at most one sheet using bbox overlap rules."""
    assignments: dict[int, list[Any]] = {s.id: [] for s in sheets}

    for entity in entities:
        if entity.dxftype() in _SKIP_ASSIGN_TYPES:
            continue
        sheet_id = _pick_sheet_for_entity(entity, doc, sheets, options)
        if sheet_id is not None:
            assignments[sheet_id].append(entity)

    return assignments


def _pick_sheet_for_entity(
    entity: Any,
    doc: Any,
    sheets: list[SheetCandidate],
    options: DxfSheetExportOptions,
) -> int | None:
    bbox = _entity_bbox_for_export(entity, doc)
    candidates: list[tuple[int, float, float]] = []

    for sheet in sheets:
        if not _entity_qualifies_for_sheet(entity, bbox, sheet.bbox):
            continue
        overlap = _overlap_score(entity, bbox, sheet.bbox)
        if overlap < options.overlap_threshold and not _reference_inside_sheet(entity, bbox, sheet.bbox):
            continue
        distance = _distance_to_sheet_center(entity, bbox, sheet.bbox)
        candidates.append((sheet.id, overlap, distance))

    if not candidates:
        return None

    candidates.sort(key=lambda t: (t[1], -t[2]), reverse=True)
    return candidates[0][0]


def _entity_qualifies_for_sheet(
    entity: Any,
    bbox: BBox | None,
    sheet_bbox: BBox,
) -> bool:
    dxftype = entity.dxftype()

    if bbox is not None and _entity_larger_than_sheet(bbox, sheet_bbox):
        return False

    if dxftype in _TEXT_TYPES:
        point = _entity_insert_point(entity)
        return point is not None and sheet_bbox.contains_point(point[0], point[1])

    if dxftype in _BBOX_INSIDE_TYPES:
        if bbox is None:
            return False
        return sheet_bbox.contains(bbox, threshold=0.5) or sheet_bbox.contains_point(
            bbox.center[0], bbox.center[1]
        )

    if dxftype in _INSERT_TYPES:
        point = _entity_insert_point(entity)
        if point and sheet_bbox.contains_point(point[0], point[1]):
            return True
        if bbox is not None:
            cx, cy = bbox.center
            return sheet_bbox.contains_point(cx, cy)
        return False

    if dxftype == "ATTRIB":
        point = _entity_insert_point(entity)
        return point is not None and sheet_bbox.contains_point(point[0], point[1])

    if bbox is None:
        point = _entity_insert_point(entity)
        if point:
            return sheet_bbox.contains_point(point[0], point[1])
        return False

    cx, cy = bbox.center
    return sheet_bbox.contains_point(cx, cy)


def _reference_inside_sheet(
    entity: Any,
    bbox: BBox | None,
    sheet_bbox: BBox,
) -> bool:
    if entity.dxftype() in _TEXT_TYPES | {"ATTRIB"}:
        point = _entity_insert_point(entity)
        return bool(point and sheet_bbox.contains_point(point[0], point[1]))
    if bbox is not None:
        cx, cy = bbox.center
        return sheet_bbox.contains_point(cx, cy)
    point = _entity_insert_point(entity)
    return bool(point and sheet_bbox.contains_point(point[0], point[1]))


def _overlap_score(entity: Any, bbox: BBox | None, sheet_bbox: BBox) -> float:
    if bbox is None:
        if _reference_inside_sheet(entity, bbox, sheet_bbox):
            return 1.0
        return 0.0
    inter = bbox.intersection_area(sheet_bbox)
    if inter <= 0:
        return 0.0
    entity_area = bbox.area
    if entity_area <= 0:
        return 1.0 if _reference_inside_sheet(entity, bbox, sheet_bbox) else 0.0
    return inter / entity_area


def _distance_to_sheet_center(
    entity: Any,
    bbox: BBox | None,
    sheet_bbox: BBox,
) -> float:
    if entity.dxftype() in _TEXT_TYPES | {"ATTRIB"}:
        point = _entity_insert_point(entity)
    elif bbox is not None:
        point = bbox.center
    else:
        point = _entity_insert_point(entity)

    if point is None:
        return float("inf")
    scx, scy = sheet_bbox.center
    return math.hypot(point[0] - scx, point[1] - scy)


def _entity_larger_than_sheet(entity_bbox: BBox, sheet_bbox: BBox) -> bool:
    if entity_bbox.area > sheet_bbox.area:
        return True
    if entity_bbox.width > sheet_bbox.width * 1.02:
        return True
    if entity_bbox.height > sheet_bbox.height * 1.02:
        return True
    return False


def _entity_insert_point(entity: Any) -> tuple[float, float] | None:
    try:
        ins = entity.dxf.insert
        return float(ins.x), float(ins.y)
    except Exception:
        return None


def _entity_bbox_for_export(entity: Any, doc: Any) -> BBox | None:
    bbox = entity_bbox(entity, doc)
    if bbox is not None:
        return bbox
    try:
        from ezdxf import bbox as ezdxf_bbox

        ext = ezdxf_bbox.extents([entity], fast=True)
        if ext.has_data:
            return BBox(ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y)
    except Exception:
        pass
    return None


def _write_sheet_dxf(
    source_doc: Any,
    entities: list[Any],
    output_path: Path,
    sheet_bbox: BBox,
    move_to_origin: bool,
    stats: SheetExportStats,
) -> int:
    target_doc = ezdxf.new(dxfversion=source_doc.dxfversion)
    _copy_header_vars(source_doc, target_doc)

    importer = Importer(source_doc, target_doc)
    source_msp = source_doc.modelspace()
    target_msp = target_doc.modelspace()
    registered_blocks: set[str] = set()

    for entity in entities:
        try:
            if entity.dxftype() == "INSERT":
                _import_insert_with_attribs(
                    importer,
                    entity,
                    source_msp,
                    target_msp,
                    stats,
                    registered_blocks,
                )
            else:
                importer.import_entity(entity, target_layout=target_msp)
            stats.entities_imported += 1
        except Exception as exc:
            logger.warning(
                "[dxf-export] Skip entity %s handle=%s: %s",
                entity.dxftype(),
                getattr(entity.dxf, "handle", "?"),
                exc,
            )

    try:
        importer.finalize()
    except Exception as exc:
        logger.warning("[dxf-export] Importer finalize warning: %s", exc)

    _repair_copied_styles(source_doc, target_doc)

    if move_to_origin:
        _translate_modelspace(target_msp, -sheet_bbox.x1, -sheet_bbox.y1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    target_doc.saveas(str(output_path))
    return stats.entities_imported


def _import_insert_with_attribs(
    importer: Importer,
    source_insert: Insert,
    source_layout: Any,
    target_layout: Any,
    stats: SheetExportStats,
    registered_blocks: set[str],
) -> None:
    source_attribs = _collect_source_attribs(source_insert, source_layout, importer.source)
    stats.INSERT += 1
    stats.ATTRIB_attached += len(source_attribs)

    before_handles = {e.dxf.handle for e in target_layout if e.dxftype() == "INSERT"}

    _register_block_dependencies(importer, source_insert.dxf.name, registered_blocks)
    importer.import_entity(source_insert, target_layout=target_layout)

    target_insert = _find_new_insert(target_layout, before_handles, source_insert)
    if target_insert is None:
        logger.warning(
            "[dxf-export] INSERT block=%s handle=%s imported but target INSERT not found",
            source_insert.dxf.name,
            getattr(source_insert.dxf, "handle", "?"),
        )
        return

    copied = _copy_attribs_to_insert(importer, source_attribs, target_insert)
    if not copied:
        copied = _materialize_attdef_attribs(importer, source_insert, target_insert)
    stats.ATTRIB_copied += copied

    logger.info(
        "[dxf-export] INSERT handle=%s block=%s attribs=%d copied=%d",
        getattr(source_insert.dxf, "handle", "?"),
        source_insert.dxf.name,
        len(source_attribs),
        copied,
    )
    for src_attrib in source_attribs:
        logger.debug(
            "[dxf-export] ATTRIB tag=%s text=%s copied with insert",
            getattr(src_attrib.dxf, "tag", "?"),
            repr(getattr(src_attrib.dxf, "text", "")),
        )


def _collect_source_attribs(
    source_insert: Insert,
    source_layout: Any,
    source_doc: Any,
) -> list[Any]:
    attribs: list[Any] = []
    seen: set[str] = set()

    def add(attrib: Any) -> None:
        handle = str(getattr(attrib.dxf, "handle", id(attrib)))
        if handle in seen:
            return
        seen.add(handle)
        attribs.append(attrib)

    for attrib in source_insert.attribs:
        add(attrib)

    for attrib in _find_attribs_following_insert(source_layout, source_insert):
        add(attrib)

    insert_handle = getattr(source_insert.dxf, "handle", None)
    if insert_handle:
        for entity in source_doc.entitydb.values():
            if not hasattr(entity, "dxftype"):
                continue
            if entity.dxftype() != "ATTRIB":
                continue
            if getattr(entity.dxf, "owner", None) == insert_handle:
                add(entity)

    return attribs


def _find_attribs_following_insert(layout: Any, insert: Insert) -> list[Any]:
    attribs: list[Any] = []
    following = False
    for entity in layout:
        if entity is insert:
            following = True
            continue
        if not following:
            continue
        dxftype = entity.dxftype()
        if dxftype == "ATTRIB":
            attribs.append(entity)
            continue
        if dxftype == "SEQEND":
            break
        break
    return attribs


def _find_new_insert(
    target_layout: Any,
    before_handles: set[str],
    source_insert: Insert,
) -> Insert | None:
    candidates: list[Insert] = []
    for entity in target_layout:
        if entity.dxftype() != "INSERT":
            continue
        if entity.dxf.handle in before_handles:
            continue
        if entity.dxf.name != source_insert.dxf.name:
            continue
        candidates.append(entity)

    if not candidates:
        for entity in target_layout:
            if entity.dxftype() == "INSERT" and entity.dxf.handle not in before_handles:
                candidates.append(entity)

    if not candidates:
        return None

    src_ins = source_insert.dxf.insert
    candidates.sort(
        key=lambda ins: math.hypot(
            ins.dxf.insert.x - src_ins.x,
            ins.dxf.insert.y - src_ins.y,
        )
    )
    return candidates[0]


def _copy_attribs_to_insert(
    importer: Importer,
    source_attribs: list[Any],
    target_insert: Insert,
) -> int:
    if not source_attribs:
        return 0

    existing_by_tag = {a.dxf.tag: a for a in target_insert.attribs}
    copied = 0

    for src_attrib in source_attribs:
        tag = str(getattr(src_attrib.dxf, "tag", "") or "")
        text = str(getattr(src_attrib.dxf, "text", "") or "")
        if not tag:
            continue

        if tag in existing_by_tag:
            tgt = existing_by_tag[tag]
            if text and getattr(tgt.dxf, "text", "") != text:
                tgt.dxf.text = text
            _copy_attrib_dxfattribs(src_attrib, tgt)
            copied += 1
            logger.info(
                "[dxf-export] ATTRIB tag=%s text=%s updated on INSERT block=%s",
                tag,
                text,
                target_insert.dxf.name,
            )
            continue

        dxfattribs = src_attrib.dxfattribs(drop={"handle", "owner", "tag", "text", "insert"})
        insert_pt = src_attrib.dxf.insert
        target_insert.add_attrib(
            tag=tag,
            text=text,
            insert=(insert_pt.x, insert_pt.y),
            dxfattribs=dxfattribs,
        )
        existing_by_tag[tag] = target_insert.attribs[-1]
        importer._add_used_resources(target_insert.attribs[-1])
        copied += 1
        logger.info(
            "[dxf-export] ATTRIB tag=%s text=%s copied with insert block=%s",
            tag,
            text,
            target_insert.dxf.name,
        )

    return copied


def _materialize_attdef_attribs(
    importer: Importer,
    source_insert: Insert,
    target_insert: Insert,
) -> int:
    """Create instance ATTRIB from block ATTDEF when INSERT has no attached attribs."""
    try:
        source_block = importer.source.blocks.get(source_insert.dxf.name)
    except Exception:
        return 0
    if source_block is None:
        return 0

    attdefs = [e for e in source_block if e.dxftype() == "ATTDEF"]
    if not attdefs:
        return 0

    existing_tags = {a.dxf.tag for a in target_insert.attribs}
    created = 0
    for attdef in attdefs:
        tag = str(getattr(attdef.dxf, "tag", "") or "")
        if not tag or tag in existing_tags:
            continue
        text = str(getattr(attdef.dxf, "text", "") or "")
        insert_pt = attdef.dxf.insert
        dxfattribs = attdef.dxfattribs(drop={"handle", "owner", "tag", "text", "insert", "prompt"})
        target_insert.add_attrib(
            tag=tag,
            text=text,
            insert=(insert_pt.x, insert_pt.y),
            dxfattribs=dxfattribs,
        )
        importer._add_used_resources(target_insert.attribs[-1])
        existing_tags.add(tag)
        created += 1
        logger.info(
            "[dxf-export] ATTRIB tag=%s text=%s materialized from ATTDEF block=%s",
            tag,
            text,
            source_insert.dxf.name,
        )
    return created


def _repair_copied_styles(source_doc: Any, target_doc: Any) -> None:
    """Copy missing font/bigfont fields so block TEXT renders in CAD viewers."""
    for style in target_doc.styles:
        name = style.dxf.name
        if getattr(style.dxf, "font", ""):
            continue
        try:
            src_style = source_doc.styles.get(name)
        except Exception:
            continue
        for key in ("font", "bigfont", "width", "oblique", "flags"):
            if src_style.dxf.hasattr(key) and not style.dxf.hasattr(key):
                try:
                    style.dxf.set(key, src_style.dxf.get(key))
                except Exception:
                    pass
            elif src_style.dxf.hasattr(key):
                try:
                    val = src_style.dxf.get(key)
                    if val and not style.dxf.get(key):
                        style.dxf.set(key, val)
                except Exception:
                    pass


def _copy_attrib_dxfattribs(source: Any, target: Any) -> None:
    for key in (
        "height",
        "rotation",
        "layer",
        "color",
        "style",
        "align_point",
        "halign",
        "valign",
        "width",
        "oblique",
        "thickness",
    ):
        if source.dxf.hasattr(key):
            try:
                target.dxf.set(key, source.dxf.get(key))
            except Exception:
                pass


def _register_block_dependencies(
    importer: Importer,
    block_name: str,
    registered: set[str],
) -> None:
    if block_name in registered:
        return
    registered.add(block_name)

    try:
        block = importer.source.blocks.get(block_name)
    except Exception:
        return
    if block is None:
        return

    for entity in block:
        try:
            importer._add_used_resources(entity)
        except Exception:
            pass
        if entity.dxftype() == "INSERT":
            _register_block_dependencies(importer, entity.dxf.name, registered)
        elif entity.dxftype() == "DIMENSION":
            try:
                for child in entity.virtual_block_content or []:
                    importer._add_used_resources(child)
                    if child.dxftype() == "INSERT":
                        _register_block_dependencies(importer, child.dxf.name, registered)
            except Exception:
                pass


def _copy_header_vars(source_doc: Any, target_doc: Any) -> None:
    for key in ("$INSUNITS", "$MEASUREMENT", "$LUNITS", "$AUNITS", "$LTSCALE"):
        try:
            if key in source_doc.header:
                target_doc.header[key] = source_doc.header[key]
        except Exception:
            pass


def _translate_modelspace(msp: Any, dx: float, dy: float) -> None:
    for entity in msp:
        try:
            entity.translate(dx, dy, 0)
        except Exception as exc:
            logger.debug(
                "[dxf-export] translate skipped %s: %s",
                entity.dxftype(),
                exc,
            )


def _append_frame_entities(
    entities: list[Any],
    sheet: SheetCandidate,
    doc: Any,
) -> list[Any]:
    if not sheet.source_handles:
        return entities
    existing = {id(e) for e in entities}
    handle_map = {
        str(getattr(e.dxf, "handle", "")): e
        for e in doc.modelspace()
        if getattr(e.dxf, "handle", None)
    }
    merged = list(entities)
    for handle in sheet.source_handles:
        entity = handle_map.get(handle)
        if entity is not None and id(entity) not in existing:
            merged.append(entity)
            existing.add(id(entity))
    return merged


def _final_selected_in_order(sheets: list[SheetCandidate]) -> list[SheetCandidate]:
    return sort_sheets_reading_order(
        [s for s in sheets if s.status == SheetStatus.SELECTED and s.is_final],
        log=False,
    )


def _load_source_document(path: Path) -> Any:
    try:
        return ezdxf.readfile(str(path))
    except ezdxf.DXFStructureError:
        doc, _ = ezdxf.recover.readfile(str(path))
        return doc
