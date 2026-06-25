"""Main GUI window for DXF preview and frame detection."""

from __future__ import annotations

import logging
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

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
from src.dxf_pipeline.dxf_loader import get_modelspace_entities
from src.dxf_pipeline.frame_detector import detect_frame_candidates
from src.dxf_pipeline.frame_filters import filter_frame_candidates
from src.dxf_pipeline.frame_normalize import log_detection_summary
from src.dxf_pipeline.pipeline import (
    export_detection_to_dxf,
    export_detection_to_pdf,
    plot_detection_windows,
)
from src.dxf_pipeline.preview_renderer import render_full_dxf_preview
from src.gui.preview_window import PreviewWidget

logger = logging.getLogger("dxf_pdf_splitter")


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("DXF PDF Splitter - Preview & Detection")
        self.resize(1200, 800)

        self._loaded: LoadedDXF | None = None
        self._detection: DetectionResult | None = None
        self._temp_preview: Path | None = None
        self._output_dir = Path("./output").resolve()

        self._build_ui()
        self._build_menu()

    def _build_menu(self) -> None:
        menu = self.menuBar().addMenu("File")
        open_action = QAction("Open DXF...", self)
        open_action.triggered.connect(self._on_open)
        menu.addAction(open_action)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)

        splitter = QSplitter(Qt.Horizontal)

        # Left panel: diagnostics
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("<b>Diagnostics</b>"))
        self._diag_text = QTextEdit()
        self._diag_text.setReadOnly(True)
        self._diag_text.setMinimumWidth(280)
        left_layout.addWidget(self._diag_text)

        btn_open = QPushButton("Open DXF...")
        btn_open.clicked.connect(self._on_open)
        left_layout.addWidget(btn_open)

        btn_detect = QPushButton("Run Detection")
        btn_detect.clicked.connect(self._on_detect)
        left_layout.addWidget(btn_detect)

        self._small_frames_cb = QCheckBox("Detect small frames")
        self._small_frames_cb.setChecked(False)
        left_layout.addWidget(self._small_frames_cb)

        opts_form = QFormLayout()
        self._abs_width_spin = QDoubleSpinBox()
        self._abs_width_spin.setRange(0, 1_000_000)
        self._abs_width_spin.setValue(3000)
        self._abs_width_spin.setDecimals(0)
        opts_form.addRow("Min absolute width:", self._abs_width_spin)

        self._abs_height_spin = QDoubleSpinBox()
        self._abs_height_spin.setRange(0, 1_000_000)
        self._abs_height_spin.setValue(1500)
        self._abs_height_spin.setDecimals(0)
        opts_form.addRow("Min absolute height:", self._abs_height_spin)
        left_layout.addLayout(opts_form)

        left_layout.addWidget(QLabel("<b>PDF Export</b>"))

        export_form = QFormLayout()
        self._include_frame_cb = QCheckBox()
        self._include_frame_cb.setChecked(False)
        export_form.addRow("Include frame:", self._include_frame_cb)

        self._rotate_portrait_cb = QCheckBox()
        self._rotate_portrait_cb.setChecked(True)
        export_form.addRow("Rotate portrait:", self._rotate_portrait_cb)

        self._margin_spin = QDoubleSpinBox()
        self._margin_spin.setRange(0, 1_000_000)
        self._margin_spin.setValue(10)
        self._margin_spin.setDecimals(1)
        export_form.addRow("Margin:", self._margin_spin)

        self._merge_pdf_cb = QCheckBox()
        self._merge_pdf_cb.setChecked(True)
        export_form.addRow("Merge into one PDF:", self._merge_pdf_cb)

        self._include_text_cb = QCheckBox()
        self._include_text_cb.setChecked(False)
        export_form.addRow("Include text:", self._include_text_cb)

        self._text_scale_spin = QDoubleSpinBox()
        self._text_scale_spin.setRange(0.01, 2.0)
        self._text_scale_spin.setSingleStep(0.05)
        self._text_scale_spin.setValue(0.25)
        self._text_scale_spin.setDecimals(2)
        export_form.addRow("Text scale:", self._text_scale_spin)

        self._move_to_origin_cb = QCheckBox()
        self._move_to_origin_cb.setChecked(True)
        export_form.addRow("Move sheet to origin:", self._move_to_origin_cb)
        left_layout.addLayout(export_form)

        left_layout.addWidget(QLabel("<b>A3 Window Plot (Original DXF)</b>"))

        plot_form = QFormLayout()
        self._plot_merge_cb = QCheckBox()
        self._plot_merge_cb.setChecked(True)
        plot_form.addRow("Merge A3 PDF:", self._plot_merge_cb)
        left_layout.addLayout(plot_form)

        btn_plot_a3 = QPushButton("Plot A3 PDFs from Original DXF")
        btn_plot_a3.clicked.connect(self._on_plot_a3_pdfs)
        left_layout.addWidget(btn_plot_a3)

        btn_export_dxf = QPushButton("Export DXF Sheets")
        btn_export_dxf.clicked.connect(self._on_export_dxf_sheets)
        left_layout.addWidget(btn_export_dxf)

        btn_export = QPushButton("Export PDFs")
        btn_export.clicked.connect(self._on_export_pdfs)
        left_layout.addWidget(btn_export)

        left_layout.addStretch()

        # Center: preview
        self._preview = PreviewWidget()
        self._preview.setMinimumSize(600, 400)

        # Right panel: detection info
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(QLabel("<b>Frame Detection</b>"))
        self._frame_text = QTextEdit()
        self._frame_text.setReadOnly(True)
        self._frame_text.setMinimumWidth(280)
        right_layout.addWidget(self._frame_text)

        splitter.addWidget(left)
        splitter.addWidget(self._preview)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter)

    def _on_open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open DXF File",
            "",
            "DXF Files (*.dxf);;All Files (*)",
        )
        if path:
            self.load_dxf_file(Path(path))

    def load_dxf_file(self, path: Path) -> None:
        try:
            import tempfile

            self._loaded = diagnose_dxf(path)
            self._detection = None

            tmp = Path(tempfile.gettempdir()) / "dxf_splitter_preview.png"
            render_full_dxf_preview(self._loaded, tmp)
            self._temp_preview = tmp
            self._preview.set_image(tmp)
            self._preview.clear_overlays()

            self._update_diag_panel()
            self._frame_text.clear()
            self.setWindowTitle(f"DXF PDF Splitter - {path.name}")
        except Exception as exc:
            logger.exception("Failed to load DXF")
            QMessageBox.critical(self, "Load Error", str(exc))

    def _on_detect(self) -> None:
        if self._loaded is None:
            QMessageBox.warning(self, "No File", "Please open a DXF file first.")
            return
        try:
            entities = get_modelspace_entities(self._loaded)
            options = DetectionOptions(
                detect_small_frames=self._small_frames_cb.isChecked(),
                min_absolute_frame_width=self._abs_width_spin.value(),
                min_absolute_frame_height=self._abs_height_spin.value(),
            )
            raw = detect_frame_candidates(entities, options, self._loaded.document)
            filtered = filter_frame_candidates(
                raw,
                self._loaded.overall_bbox,
                options,
                self._loaded.entity_infos,
            )
            log_detection_summary(len(raw), filtered)

            self._detection = DetectionResult(
                source_path=self._loaded.path,
                overall_bbox=self._loaded.overall_bbox,
                sheets=filtered,
            )

            if self._loaded.overall_bbox:
                bb = self._loaded.overall_bbox
                self._preview.set_world_bbox(bb.x1, bb.y1, bb.x2, bb.y2)
            self._preview.set_overlays(self._detection.sheets)
            self._update_frame_panel()
        except Exception as exc:
            logger.exception("Detection failed")
            QMessageBox.critical(self, "Detection Error", str(exc))

    def _build_export_options(self) -> ExportOptions:
        return ExportOptions(
            margin=self._margin_spin.value(),
            rotate_portrait=self._rotate_portrait_cb.isChecked(),
            include_frame=self._include_frame_cb.isChecked(),
            merge_pdf=self._merge_pdf_cb.isChecked(),
            skip_text=not self._include_text_cb.isChecked(),
            text_scale=self._text_scale_spin.value(),
        )

    def _build_dxf_export_options(self) -> DxfSheetExportOptions:
        return DxfSheetExportOptions(
            move_to_origin=self._move_to_origin_cb.isChecked(),
            include_frame=self._include_frame_cb.isChecked(),
        )

    def _build_print_options(self) -> PrintOptions:
        return PrintOptions(
            merge_pdf=self._plot_merge_cb.isChecked(),
            rotate_portrait=self._rotate_portrait_cb.isChecked(),
            backend="autocad",
        )

    def _on_plot_a3_pdfs(self) -> None:
        if self._loaded is None:
            QMessageBox.warning(self, "No File", "Please open a DXF file first.")
            return
        if self._detection is None:
            QMessageBox.warning(
                self,
                "No Detection",
                "Please run detection first before plotting.",
            )
            return
        selected = self._detection.final_selected_sheets
        if not selected:
            QMessageBox.warning(self, "No Sheets", "No selected frames to plot.")
            return

        try:
            result = plot_detection_windows(
                self._detection,
                self._output_dir,
                self._build_print_options(),
            )
            print_dir = self._output_dir / "print"
            lines = [
                f"Backend: {result.backend}",
                f"Plotted {len(result.sheets)} sheet window(s) to:",
                str(print_dir),
                "",
            ]
            for info in result.sheets:
                exists = "OK" if info.pdf_path.is_file() else "pending/manual"
                lines.append(
                    f"  Sheet {info.export_no:02d} (#{info.candidate_id}): "
                    f"{info.pdf_path.name} [{exists}]"
                )
            if result.merged_pdf_path and result.merged_pdf_path.is_file():
                lines.extend(["", f"Merged A3 PDF: {result.merged_pdf_path}"])
            if result.guide_path:
                lines.extend(["", f"Manual guide: {result.guide_path}"])
            if result.message:
                lines.extend(["", result.message])
            QMessageBox.information(self, "A3 Plot Complete", "\n".join(lines))
        except Exception as exc:
            logger.exception("Window plot failed")
            QMessageBox.critical(
                self,
                "Plot Error",
                f"{exc}\n\n{traceback.format_exc()}",
            )

    def _on_export_dxf_sheets(self) -> None:
        if self._loaded is None:
            QMessageBox.warning(self, "No File", "Please open a DXF file first.")
            return
        if self._detection is None:
            QMessageBox.warning(
                self,
                "No Detection",
                "Please run detection first before exporting DXF sheets.",
            )
            return
        selected = self._detection.final_selected_sheets
        if not selected:
            QMessageBox.warning(self, "No Sheets", "No selected frames to export.")
            return

        try:
            result = export_detection_to_dxf(
                self._loaded,
                self._detection,
                self._output_dir,
                self._build_dxf_export_options(),
            )
            extracted_dir = self._output_dir / "extracted"
            lines = [
                f"Exported {len(result.sheets)} DXF sheet(s) to:",
                str(extracted_dir),
                "",
            ]
            for info in result.sheets:
                lines.append(
                    f"  Sheet {info.export_no:02d} (#{info.sheet_id}): {info.dxf_path.name} "
                    f"({info.entity_count} entities)"
                )
            if result.manifest_path:
                lines.extend(["", f"Manifest: {result.manifest_path.name}"])
            QMessageBox.information(self, "DXF Export Complete", "\n".join(lines))
        except Exception as exc:
            logger.exception("DXF sheet export failed")
            QMessageBox.critical(
                self,
                "DXF Export Error",
                f"{exc}\n\n{traceback.format_exc()}",
            )

    def _on_export_pdfs(self) -> None:
        if self._loaded is None:
            QMessageBox.warning(self, "No File", "Please open a DXF file first.")
            return
        if self._detection is None:
            QMessageBox.warning(
                self,
                "No Detection",
                "Please run detection first before exporting PDFs.",
            )
            return
        selected = self._detection.final_selected_sheets
        if not selected:
            QMessageBox.warning(self, "No Sheets", "No selected frames to export.")
            return

        try:
            export_options = self._build_export_options()
            result = export_detection_to_pdf(
                self._loaded,
                self._detection,
                self._output_dir,
                export_options,
            )

            extracted_dir = self._output_dir / "extracted"
            lines = [
                f"Exported {len(result.sheets)} individual PDF(s) to:",
                str(extracted_dir),
                "",
            ]
            for info in result.sheets:
                lines.append(
                    f"  Sheet {info.export_no:02d} (#{info.sheet_id}): {info.pdf_path.name} "
                    f"({info.entity_count} entities)"
                )
            if result.merged_pdf_path:
                lines.extend(["", f"Merged PDF: {result.merged_pdf_path}"])

            self._update_frame_panel()
            QMessageBox.information(self, "Export Complete", "\n".join(lines))
        except Exception as exc:
            logger.exception("PDF export failed")
            QMessageBox.critical(
                self,
                "Export Error",
                f"{exc}\n\n{traceback.format_exc()}",
            )

    def _update_diag_panel(self) -> None:
        if self._loaded is None:
            return
        ld = self._loaded
        lines = [
            f"File: {ld.path.name}",
            f"Version: {ld.dxf_version}",
            f"Units: {ld.units}",
            f"Entities: {ld.entity_count}",
            f"Failed bbox: {ld.failed_bbox_count}",
            f"Blocks: {ld.block_count}",
            "",
            "Entity types:",
        ]
        for etype, count in sorted(ld.entity_type_counts.items(), key=lambda x: -x[1]):
            lines.append(f"  {etype}: {count}")
        lines.append("")
        if ld.overall_bbox:
            bb = ld.overall_bbox
            lines.extend(
                [
                    "Overall bbox:",
                    f"  ({bb.x1:.2f}, {bb.y1:.2f}) - ({bb.x2:.2f}, {bb.y2:.2f})",
                    f"  {bb.width:.2f} x {bb.height:.2f}",
                ]
            )
        self._diag_text.setPlainText("\n".join(lines))

    def _update_frame_panel(self) -> None:
        if self._detection is None:
            return
        selected = self._detection.final_selected_sheets
        removed = [s for s in self._detection.sheets if not (s.status == SheetStatus.SELECTED and s.is_final)]
        lines = [
            f"Final selected frames: {len(selected)}",
            f"Removed candidates: {len(removed)}",
            "",
            "Selected (final):",
        ]
        for export_no, sheet in enumerate(selected, start=1):
            bb = sheet.bbox
            lines.append(
                f"{export_no:02d} -> #{sheet.id}: ({bb.x1:.1f},{bb.y1:.1f})-({bb.x2:.1f},{bb.y2:.1f})"
            )
            lines.append(f"  {sheet.debug_reason}")
            if sheet.assigned_entity_handles:
                lines.append(f"  assigned: {len(sheet.assigned_entity_handles)} entities")
        if removed:
            lines.append("")
            lines.append("Removed:")
            for sheet in removed[:30]:
                reason = sheet.removed_reason or sheet.debug_reason
                lines.append(f"  #{sheet.id}: {reason}")
        self._frame_text.setPlainText("\n".join(lines))
