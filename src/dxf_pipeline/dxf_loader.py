"""DXF file loading and entity enumeration."""

from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path
from typing import Any

import ezdxf

from src.common.models import BBox, DXFEntityInfo, LoadedDXF
from src.dxf_pipeline.dxf_bbox import SUPPORTED_TYPES, entity_bbox

logger = logging.getLogger("dxf_pdf_splitter")


def load_dxf_document(path: str | Path) -> LoadedDXF:
    """Load a DXF file and collect entity diagnostics."""
    file_path = Path(path).resolve()
    if not file_path.is_file():
        raise FileNotFoundError(f"DXF file not found: {file_path}")

    logger.info("[dxf] Loading: %s", file_path.name)

    try:
        doc = ezdxf.readfile(str(file_path))
    except ezdxf.DXFStructureError as exc:
        logger.warning("DXF structure error, attempting recovery: %s", exc)
        doc, _auditor = ezdxf.recover.readfile(str(file_path))
    except Exception as exc:
        raise RuntimeError(f"Failed to load DXF: {file_path}") from exc

    msp = doc.modelspace()
    entity_infos: list[DXFEntityInfo] = []
    type_counts: Counter[str] = Counter()
    failed_bbox_count = 0
    valid_boxes: list[BBox] = []

    for entity in msp:
        dxftype = entity.dxftype()
        type_counts[dxftype] += 1

        bbox = None
        if dxftype in SUPPORTED_TYPES:
            bbox = entity_bbox(entity, doc)
        else:
            logger.debug("Skipping bbox for unsupported type: %s", dxftype)

        if bbox is None and dxftype in SUPPORTED_TYPES:
            failed_bbox_count += 1
        elif bbox is not None:
            valid_boxes.append(bbox)

        handle = str(getattr(entity.dxf, "handle", ""))
        layer = str(getattr(entity.dxf, "layer", "0"))

        entity_infos.append(
            DXFEntityInfo(
                handle=handle,
                dxftype=dxftype,
                bbox=bbox,
                layer=layer,
                _entity=entity,
            )
        )

    overall_bbox = BBox.union_of(valid_boxes)
    dxf_version = str(doc.dxfversion)
    block_count = len(list(doc.blocks))
    layout_names = [layout.name for layout in doc.layouts]
    units = _detect_units(doc)

    loaded = LoadedDXF(
        path=file_path,
        dxf_version=dxf_version,
        entity_infos=entity_infos,
        overall_bbox=overall_bbox,
        entity_type_counts=dict(type_counts),
        failed_bbox_count=failed_bbox_count,
        block_count=block_count,
        layout_names=layout_names,
        units=units,
        document=doc,
    )

    logger.info("[dxf] Loaded: %s", file_path.name)
    logger.info("[dxf] Version: %s", dxf_version)
    logger.info("[dxf] Modelspace entities: %d", len(entity_infos))

    return loaded


def _detect_units(doc: Any) -> str:
    try:
        insunits = doc.header.get("$INSUNITS", 0)
        unit_names = {
            0: "unitless",
            1: "inches",
            2: "feet",
            3: "miles",
            4: "millimeters",
            5: "centimeters",
            6: "meters",
            7: "kilometers",
        }
        return unit_names.get(int(insunits), f"code_{insunits}")
    except Exception:
        return "unknown"


def get_modelspace_entities(loaded: LoadedDXF) -> list[Any]:
    """Return raw modelspace entities from a loaded document."""
    if loaded.document is None:
        raise RuntimeError("LoadedDXF has no document reference")
    return list(loaded.document.modelspace())
