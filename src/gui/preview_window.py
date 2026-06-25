"""Preview widget with frame overlay support."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView

from src.common.models import SheetCandidate, SheetStatus


class PreviewWidget(QGraphicsView):
    def __init__(self) -> None:
        super().__init__()
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._overlay_items: list[QGraphicsRectItem] = []
        self._image_size: tuple[int, int] = (0, 0)
        self._world_bbox: Optional[tuple[float, float, float, float]] = None

    def set_image(self, path: Path) -> None:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return
        self._scene.clear()
        self._overlay_items.clear()
        self._pixmap_item = QGraphicsPixmapItem(pixmap)
        self._scene.addItem(self._pixmap_item)
        self._image_size = (pixmap.width(), pixmap.height())
        self.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)

    def set_world_bbox(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._world_bbox = (x1, y1, x2, y2)

    def clear_overlays(self) -> None:
        for item in self._overlay_items:
            self._scene.removeItem(item)
        self._overlay_items.clear()

    def set_overlays(
        self,
        sheets: list[SheetCandidate],
        world_bbox: Optional[tuple[float, float, float, float]] = None,
    ) -> None:
        self.clear_overlays()
        if self._pixmap_item is None:
            return

        wb = world_bbox or self._world_bbox
        if wb is None:
            return

        x1, y1, x2, y2 = wb
        img_w, img_h = self._image_size
        world_w = x2 - x1 or 1
        world_h = y2 - y1 or 1

        for sheet in sheets:
            bb = sheet.bbox
            # Map world coords to image pixel coords (matplotlib uses same orientation)
            px1 = (bb.x1 - x1) / world_w * img_w
            py1 = img_h - (bb.y2 - y1) / world_h * img_h
            px2 = (bb.x2 - x1) / world_w * img_w
            py2 = img_h - (bb.y1 - y1) / world_h * img_h

            rect = QGraphicsRectItem(px1, py1, px2 - px1, py2 - py1)
            if sheet.status == SheetStatus.SELECTED and sheet.is_final:
                pen = QPen(QColor(0, 170, 0), 3)
            else:
                pen = QPen(QColor(204, 68, 68), 1, Qt.PenStyle.DashLine)
            rect.setPen(pen)
            self._scene.addItem(rect)
            self._overlay_items.append(rect)

    def wheelEvent(self, event) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)
