"""Core data models for DXF loading and frame detection."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional


@dataclass
class BBox:
    x1: float
    y1: float
    x2: float
    y2: float

    def __post_init__(self) -> None:
        if self.x1 > self.x2:
            self.x1, self.x2 = self.x2, self.x1
        if self.y1 > self.y2:
            self.y1, self.y2 = self.y2, self.y1

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    def contains(self, other: BBox, threshold: float = 0.95) -> bool:
        """True if *other* is almost fully inside this bbox."""
        if other.area <= 0:
            return False
        ix1 = max(self.x1, other.x1)
        iy1 = max(self.y1, other.y1)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        if ix2 <= ix1 or iy2 <= iy1:
            return False
        intersection = (ix2 - ix1) * (iy2 - iy1)
        return intersection / other.area >= threshold

    def iou(self, other: BBox) -> float:
        intersection = self.intersection_area(other)
        if intersection <= 0:
            return 0.0
        union = self.area + other.area - intersection
        if union <= 0:
            return 0.0
        return intersection / union

    def intersection_area(self, other: BBox) -> float:
        ix1 = max(self.x1, other.x1)
        iy1 = max(self.y1, other.y1)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        if ix2 <= ix1 or iy2 <= iy1:
            return 0.0
        return (ix2 - ix1) * (iy2 - iy1)

    def intersection_size(self, other: BBox) -> tuple[float, float]:
        """Return intersection width and height (0 if no overlap)."""
        ix1 = max(self.x1, other.x1)
        iy1 = max(self.y1, other.y1)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        if ix2 <= ix1 or iy2 <= iy1:
            return 0.0, 0.0
        return ix2 - ix1, iy2 - iy1

    def expand(self, margin: float) -> BBox:
        return BBox(
            x1=self.x1 - margin,
            y1=self.y1 - margin,
            x2=self.x2 + margin,
            y2=self.y2 + margin,
        )

    def contains_point(self, x: float, y: float) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2

    def to_dict(self) -> dict[str, float]:
        return {
            "x1": self.x1,
            "y1": self.y1,
            "x2": self.x2,
            "y2": self.y2,
            "width": self.width,
            "height": self.height,
            "area": self.area,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BBox:
        return cls(
            x1=float(data["x1"]),
            y1=float(data["y1"]),
            x2=float(data["x2"]),
            y2=float(data["y2"]),
        )

    @classmethod
    def union_of(cls, boxes: list[BBox]) -> Optional[BBox]:
        if not boxes:
            return None
        return cls(
            x1=min(b.x1 for b in boxes),
            y1=min(b.y1 for b in boxes),
            x2=max(b.x2 for b in boxes),
            y2=max(b.y2 for b in boxes),
        )


class SheetStatus(str, Enum):
    SELECTED = "selected"
    REMOVED = "removed"


@dataclass
class DXFEntityInfo:
    handle: str
    dxftype: str
    bbox: Optional[BBox]
    layer: str
  # entity reference kept out of JSON serialization
    _entity: Any = field(default=None, repr=False, compare=False)


@dataclass
class SheetCandidate:
    id: int
    bbox: BBox
    status: SheetStatus = SheetStatus.SELECTED
    score: float = 0.0
    debug_reason: str = ""
    source_handles: list[str] = field(default_factory=list)
    assigned_entity_handles: list[str] = field(default_factory=list)
    is_final: bool = False
    removed_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "bbox": self.bbox.to_dict(),
            "status": self.status.value,
            "is_final": self.is_final,
            "score": self.score,
            "debug_reason": self.debug_reason,
            "removed_reason": self.removed_reason,
            "source_handles": self.source_handles,
            "assigned_entity_handles": self.assigned_entity_handles,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SheetCandidate:
        status = SheetStatus(data.get("status", "selected"))
        is_final = data.get("is_final")
        if is_final is None:
            is_final = False
        return cls(
            id=int(data["id"]),
            bbox=BBox.from_dict(data["bbox"]),
            status=status,
            is_final=bool(is_final),
            score=float(data.get("score", 0.0)),
            debug_reason=str(data.get("debug_reason", "")),
            removed_reason=str(data.get("removed_reason", "")),
            source_handles=list(data.get("source_handles", [])),
            assigned_entity_handles=list(data.get("assigned_entity_handles", [])),
        )


@dataclass
class DetectionOptions:
    min_frame_area_ratio: float = 0.005
    min_frame_area_ratio_large: float = 0.003
    min_frame_area_ratio_small: float = 0.00005
    max_frame_area_ratio: float = 0.95
    min_width: float = 50.0
    min_height: float = 50.0
    min_absolute_width: float = 500.0
    min_absolute_height: float = 300.0
    min_absolute_frame_width: float = 3000.0
    min_absolute_frame_height: float = 1500.0
    min_relative_to_median_size_ratio: float = 0.08
    detect_small_frames: bool = False
    small_frame_entity_count_threshold: int = 5
    small_frame_row_align_tolerance: float | None = None
    small_frame_row_align_tolerance_ratio: float = 0.05
    small_frame_row_align_tolerance_abs: float = 50.0
    small_frame_min_width: float = 15.0
    small_frame_min_height: float = 15.0
    small_frame_max_aspect_ratio: float = 20.0
    containment_threshold: float = 0.95
    iou_threshold: float = 0.85
    sibling_gap_tolerance: float = 5.0
    sibling_alignment_tolerance: float = 5.0
    sibling_size_similarity_ratio: float = 0.7
    rect_angle_tolerance: float = 2.0
    min_rect_edge_length: float = 10.0
    selected_overlap_iou_threshold: float = 0.05
    selected_overlap_min_area_ratio: float = 0.10
    selected_overlap_containment_ratio: float = 0.20
    selected_overlap_tolerance: float = 2.0
    cluster_outlier_margin_ratio: float = 0.35
    cluster_outlier_min_span: float = 10000.0
    cluster_large_area_ratio: float = 0.5

    @property
    def effective_large_area_ratio(self) -> float:
        if self.min_frame_area_ratio != 0.005:
            return self.min_frame_area_ratio
        return self.min_frame_area_ratio_large

    def to_dict(self) -> dict[str, float | int | bool | None]:
        return {
            "min_frame_area_ratio": self.min_frame_area_ratio,
            "min_frame_area_ratio_large": self.min_frame_area_ratio_large,
            "min_frame_area_ratio_small": self.min_frame_area_ratio_small,
            "max_frame_area_ratio": self.max_frame_area_ratio,
            "min_width": self.min_width,
            "min_height": self.min_height,
            "min_absolute_width": self.min_absolute_width,
            "min_absolute_height": self.min_absolute_height,
            "min_absolute_frame_width": self.min_absolute_frame_width,
            "min_absolute_frame_height": self.min_absolute_frame_height,
            "min_relative_to_median_size_ratio": self.min_relative_to_median_size_ratio,
            "detect_small_frames": self.detect_small_frames,
            "small_frame_entity_count_threshold": self.small_frame_entity_count_threshold,
            "small_frame_row_align_tolerance": self.small_frame_row_align_tolerance,
            "small_frame_row_align_tolerance_ratio": self.small_frame_row_align_tolerance_ratio,
            "small_frame_row_align_tolerance_abs": self.small_frame_row_align_tolerance_abs,
            "small_frame_min_width": self.small_frame_min_width,
            "small_frame_min_height": self.small_frame_min_height,
            "small_frame_max_aspect_ratio": self.small_frame_max_aspect_ratio,
            "containment_threshold": self.containment_threshold,
            "iou_threshold": self.iou_threshold,
            "sibling_gap_tolerance": self.sibling_gap_tolerance,
            "sibling_alignment_tolerance": self.sibling_alignment_tolerance,
            "sibling_size_similarity_ratio": self.sibling_size_similarity_ratio,
            "rect_angle_tolerance": self.rect_angle_tolerance,
            "min_rect_edge_length": self.min_rect_edge_length,
            "selected_overlap_iou_threshold": self.selected_overlap_iou_threshold,
            "selected_overlap_min_area_ratio": self.selected_overlap_min_area_ratio,
            "selected_overlap_containment_ratio": self.selected_overlap_containment_ratio,
            "selected_overlap_tolerance": self.selected_overlap_tolerance,
            "cluster_outlier_margin_ratio": self.cluster_outlier_margin_ratio,
            "cluster_outlier_min_span": self.cluster_outlier_min_span,
            "cluster_large_area_ratio": self.cluster_large_area_ratio,
        }


@dataclass
class ExportOptions:
    margin: float = 0.0
    rotate_portrait: bool = True
    include_frame: bool = False
    overlap_threshold: float = 0.1
    linewidth: float = 0.35
    merge_pdf: bool = True
    skip_text: bool = True
    text_scale: float = 0.25
    min_font_size: float = 1.0
    max_font_size: float = 12.0
    strict_assign: bool = True


@dataclass
class DxfSheetExportOptions:
    move_to_origin: bool = True
    include_frame: bool = False
    overlap_threshold: float = 0.05


@dataclass
class PrintOptions:
    """Window-plot settings for original DXF → A3 PDF via CAD plot engine."""

    paper_size: str = "A3"
    orientation: str = "auto"
    plot_area: str = "window"
    fit_to_paper: bool = True
    center_plot: bool = True
    plot_to_file: bool = True
    plot_device: str = "DWG To PDF.pc3"
    plot_style: str | None = None
    lineweights: bool = True
    monochrome: bool = False
    rotate_portrait: bool = True
    merge_pdf: bool = True
    backend: str = "autocad"


@dataclass
class LoadedDXF:
    path: Path
    dxf_version: str
    entity_infos: list[DXFEntityInfo]
    overall_bbox: Optional[BBox]
    entity_type_counts: dict[str, int]
    failed_bbox_count: int
    preview_path: Optional[Path] = None
    block_count: int = 0
    layout_names: list[str] = field(default_factory=list)
    units: str = "unknown"
    document: Any = field(default=None, repr=False, compare=False)

    @property
    def entity_count(self) -> int:
        return len(self.entity_infos)


@dataclass
class DetectionResult:
    source_path: Path
    overall_bbox: Optional[BBox]
    sheets: list[SheetCandidate]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_path": str(self.source_path),
            "overall_bbox": self.overall_bbox.to_dict() if self.overall_bbox else None,
            "sheets": [s.to_dict() for s in self.sheets],
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DetectionResult:
        overall = data.get("overall_bbox")
        return cls(
            source_path=Path(data["source_path"]),
            overall_bbox=BBox.from_dict(overall) if overall else None,
            sheets=[SheetCandidate.from_dict(s) for s in data.get("sheets", [])],
            metadata=dict(data.get("metadata", {})),
        )

    @property
    def final_selected_sheets(self) -> list[SheetCandidate]:
        from src.dxf_pipeline.sheet_ordering import sort_sheets_reading_order

        finals = [s for s in self.sheets if s.status == SheetStatus.SELECTED and s.is_final]
        return sort_sheets_reading_order(finals, log=False)

    @property
    def selected_sheets(self) -> list[SheetCandidate]:
        """Exportable / green-overlay final selected frames only."""
        return self.final_selected_sheets
