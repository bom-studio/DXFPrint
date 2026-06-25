"""Merge individual PDF files into one multi-page PDF."""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger("dxf_pdf_splitter")


def merge_pdf_files(paths: list[Path], output_path: Path) -> None:
    if not paths:
        raise ValueError("No PDF files to merge")
    if len(paths) == 1:
        output_path.write_bytes(paths[0].read_bytes())
        return

    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError as exc:
        raise RuntimeError(
            "pypdf is required to merge plot PDFs. Install with: pip install pypdf"
        ) from exc

    writer = PdfWriter()
    for path in paths:
        reader = PdfReader(str(path))
        for page in reader.pages:
            writer.add_page(page)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as handle:
        writer.write(handle)
    logger.info("[plot] Merged %d PDF(s) -> %s", len(paths), output_path)
