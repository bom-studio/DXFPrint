#!/usr/bin/env python3
"""DXF PDF Splitter - Phase 1: DXF loading, preview, and frame detection."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure project root is on sys.path
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.cli.commands import run_cli


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="DXF to PDF Splitter - DXF loading, preview, and frame detection",
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Input DXF file path",
    )
    parser.add_argument(
        "--output", "-o",
        default="./output",
        help="Output directory (default: ./output)",
    )
    parser.add_argument(
        "--diagnose-dxf",
        action="store_true",
        help="Load DXF, print diagnostics, and save full preview PNG",
    )
    parser.add_argument(
        "--detect-only",
        action="store_true",
        help="Run frame detection and save detection_result.json + debug PNG",
    )
    parser.add_argument(
        "--export-only",
        action="store_true",
        help="Export PDFs from existing detection_result.json",
    )
    parser.add_argument(
        "--detection-json",
        type=str,
        default=None,
        help="Path to detection_result.json (for --export-only)",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch GUI preview",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )
    # Detection tuning
    parser.add_argument("--min-frame-area-ratio", type=float, default=0.005)
    parser.add_argument("--max-frame-area-ratio", type=float, default=0.95)
    parser.add_argument("--min-width", type=float, default=50.0)
    parser.add_argument("--min-height", type=float, default=50.0)
    parser.add_argument(
        "--small-frames",
        action="store_true",
        help="Enable small sheet frame detection",
    )
    parser.add_argument(
        "--min-frame-area-ratio-small",
        type=float,
        default=0.00005,
        help="Min area ratio for small frames (default: 0.00005)",
    )
    parser.add_argument(
        "--small-frame-entity-count",
        type=int,
        default=5,
        help="Min entity count inside small frame bbox (default: 5)",
    )
    parser.add_argument(
        "--small-frame-row-align-tolerance",
        type=float,
        default=None,
        help="Row alignment tolerance for small frames (default: 5%% of overall height)",
    )
    parser.add_argument(
        "--min-absolute-frame-width",
        type=float,
        default=3000.0,
        help="Absolute min frame width exempt from area-ratio filter (default: 3000)",
    )
    parser.add_argument(
        "--min-absolute-frame-height",
        type=float,
        default=1500.0,
        help="Absolute min frame height exempt from area-ratio filter (default: 1500)",
    )
    parser.add_argument(
        "--min-relative-to-median-size-ratio",
        type=float,
        default=0.08,
        help="Min size as fraction of median candidate width/height (default: 0.08)",
    )
    # Export options
    parser.add_argument(
        "--margin",
        type=float,
        default=0.0,
        help="Margin around sheet bbox in drawing units (default: 0)",
    )
    parser.add_argument(
        "--include-frame",
        action="store_true",
        help="Include frame border entities in sheet PDF export",
    )
    parser.add_argument(
        "--overlap-threshold",
        type=float,
        default=0.1,
        help="Min entity overlap ratio for sheet assignment (default: 0.1)",
    )
    parser.add_argument(
        "--rotate-portrait",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Rotate portrait sheets 90° clockwise for PDF export (default: enabled)",
    )
    parser.add_argument(
        "--merge-pdf",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Also save one merged multi-page PDF with all sheets (default: enabled)",
    )
    parser.add_argument(
        "--skip-text",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Skip TEXT/MTEXT rendering in PDF export (default: enabled)",
    )
    parser.add_argument(
        "--include-text",
        action="store_true",
        help="Render TEXT/MTEXT in PDF export (same as --no-skip-text)",
    )
    parser.add_argument(
        "--text-scale",
        type=float,
        default=0.25,
        help="TEXT/MTEXT size scale relative to sheet height (default: 0.25)",
    )
    parser.add_argument(
        "--strict-assign",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Strict entity-to-sheet assignment (default: enabled)",
    )
    parser.add_argument(
        "--export-dxf-sheets",
        action="store_true",
        help="Export each final selected sheet as a standalone DXF file",
    )
    parser.add_argument(
        "--move-to-origin",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Translate each exported sheet so bbox lower-left is near (0,0) (default: enabled)",
    )
    # Window plot (original DXF → A3 PDF via CAD plot engine)
    parser.add_argument(
        "--plot-windows",
        action="store_true",
        help="Plot selected sheet windows from original DXF to A3 PDF (no entity copy)",
    )
    parser.add_argument(
        "--plot-backend",
        choices=["autocad", "trueview", "manual"],
        default="autocad",
        help="CAD plot backend (default: autocad)",
    )
    parser.add_argument(
        "--paper-size",
        default="A3",
        help="Paper size for window plot (default: A3)",
    )
    parser.add_argument(
        "--plot-device",
        default="DWG To PDF.pc3",
        help="Plot device / PC3 name (default: DWG To PDF.pc3)",
    )
    parser.add_argument(
        "--plot-style",
        default=None,
        help="Plot style table e.g. monochrome.ctb (optional)",
    )
    parser.add_argument(
        "--lineweights",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Plot with lineweights (default: enabled)",
    )
    parser.add_argument(
        "--center-plot",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Center plot on paper (default: enabled)",
    )
    parser.add_argument(
        "--fit-to-paper",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Scale plot to fit paper (default: enabled)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return run_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())
