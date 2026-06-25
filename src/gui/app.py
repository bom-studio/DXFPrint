"""PySide6 GUI application entry."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import QApplication

from src.common.logging_utils import setup_logging
from src.gui.main_window import MainWindow


def run_gui(initial_path: Optional[Path] = None) -> None:
    setup_logging()
    app = QApplication(sys.argv)
    app.setApplicationName("DXF PDF Splitter")
    window = MainWindow()
    if initial_path and initial_path.is_file():
        window.load_dxf_file(initial_path)
    window.show()
    sys.exit(app.exec())
