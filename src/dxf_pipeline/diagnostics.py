"""DXF loading diagnostics output."""

from __future__ import annotations

import logging
from pathlib import Path

from src.common.logging_utils import get_logger
from src.common.models import LoadedDXF
from src.dxf_pipeline.dxf_loader import load_dxf_document

logger = get_logger()


def diagnose_dxf(path: str | Path) -> LoadedDXF:
    """Load DXF and print diagnostic information."""
    loaded = load_dxf_document(path)

    logger.info("[dxf] Loaded: %s", loaded.path.name)
    logger.info("[dxf] Version: %s", loaded.dxf_version)
    logger.info("[dxf] Modelspace entities: %d", loaded.entity_count)
    logger.info("[dxf] Entity types:")
    for etype, count in sorted(loaded.entity_type_counts.items(), key=lambda x: -x[1]):
        logger.info("  %s: %d", etype, count)

    if loaded.overall_bbox:
        bb = loaded.overall_bbox
        logger.info(
            "[dxf] Overall bbox: min_x=%.4f, min_y=%.4f, max_x=%.4f, max_y=%.4f",
            bb.x1,
            bb.y1,
            bb.x2,
            bb.y2,
        )
        logger.info(
            "[dxf] Overall size: width=%.4f, height=%.4f, area=%.4f",
            bb.width,
            bb.height,
            bb.area,
        )
    else:
        logger.info("[dxf] Overall bbox: (empty)")

    logger.info("[dxf] Failed bbox entities: %d", loaded.failed_bbox_count)
    logger.info("[dxf] Blocks: %d", loaded.block_count)
    logger.info("[dxf] Layouts: %s", ", ".join(loaded.layout_names) or "(none)")
    logger.info("[dxf] Units: %s", loaded.units)

    return loaded
