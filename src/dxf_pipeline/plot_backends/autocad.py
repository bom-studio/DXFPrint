"""AutoCAD COM window-plot backend."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from src.common.models import BBox, PrintOptions, SheetCandidate
from src.dxf_pipeline.plot_backends.base import PlotBackend, PlotSheetResult, WindowPlotResult

logger = logging.getLogger("dxf_pdf_splitter")

# AutoCAD COM enums (acPlotType, acPlotScale, acPlotRotation)
AC_WINDOW = 4
AC_SCALE_TO_FIT = 0
AC_0_DEGREES = 0
AC_90_DEGREES = 1


class AutoCADPlotBackend(PlotBackend):
    name = "autocad"

    @staticmethod
    def is_available() -> bool:
        try:
            import win32com.client  # noqa: F401
        except ImportError:
            return False
        try:
            app = _get_autocad_app(create=False)
            return app is not None
        except Exception:
            return False

    def plot_sheets(
        self,
        source_dxf: Path,
        sheets: list[SheetCandidate],
        output_dir: Path,
        stem: str,
        options: PrintOptions,
    ) -> WindowPlotResult:
        import pythoncom
        import win32com.client

        output_dir.mkdir(parents=True, exist_ok=True)
        pythoncom.CoInitialize()
        app = None
        doc = None
        sheet_results: list[PlotSheetResult] = []

        try:
            app = _get_autocad_app(create=True)
            if app is None:
                raise RuntimeError("AutoCAD.Application is not installed or could not be started")

            app.Visible = False
            logger.info("[plot] AutoCAD connected")

            doc = app.Documents.Open(str(source_dxf.resolve()))
            _activate_model_space(doc)
            plot = doc.Plot

            media_name = _resolve_media_name(plot, options.paper_size)
            logger.info("[plot] Using media: %s, device: %s", media_name, options.plot_device)

            for export_no, sheet in enumerate(sheets, start=1):
                pdf_path = output_dir / f"{stem}_sheet_{export_no:02d}.pdf"
                _plot_window(
                    plot=plot,
                    bbox=sheet.bbox,
                    pdf_path=pdf_path,
                    options=options,
                    media_name=media_name,
                )
                sheet_results.append(
                    PlotSheetResult(
                        export_no=export_no,
                        candidate_id=sheet.id,
                        pdf_path=pdf_path,
                        bbox=sheet.bbox,
                    )
                )
                logger.info(
                    "[plot] Sheet %02d (candidate #%d) -> %s",
                    export_no,
                    sheet.id,
                    pdf_path,
                )

            return WindowPlotResult(
                sheets=sheet_results,
                output_dir=output_dir,
                backend=self.name,
                message=f"Plotted {len(sheet_results)} sheet(s) via AutoCAD window plot.",
            )
        finally:
            if doc is not None:
                try:
                    doc.Close(False)
                except Exception:
                    pass
            pythoncom.CoUninitialize()


def _get_autocad_app(create: bool):
    import win32com.client

    try:
        return win32com.client.GetActiveObject("AutoCAD.Application")
    except Exception:
        if not create:
            return None
        return win32com.client.Dispatch("AutoCAD.Application")


def _activate_model_space(doc) -> None:
    try:
        doc.ActiveLayout = doc.Model
        return
    except Exception:
        pass
    for layout in doc.Layouts:
        if str(layout.Name).lower() == "model":
            doc.ActiveLayout = layout
            return


def _resolve_media_name(plot, paper_size: str) -> str:
    paper = paper_size.upper()
    try:
        media_list = list(plot.CanonicalMediaNameList)
    except Exception as exc:
        raise RuntimeError("Could not read CanonicalMediaNameList from AutoCAD plotter") from exc

    preferred = []
    if paper == "A3":
        preferred = [
            "ISO A3 (420.00 x 297.00 mm)",
            "ISO A3 (297.00 x 420.00 mm)",
            "A3",
        ]
    for name in preferred:
        if name in media_list:
            return name
    for name in media_list:
        if paper in name.upper():
            return name
    raise RuntimeError(f"{paper_size} paper not found. Available: {media_list[:8]}...")


def _plot_window(
    plot,
    bbox: BBox,
    pdf_path: Path,
    options: PrintOptions,
    media_name: str,
) -> None:
    import pythoncom
    from win32com.client import VARIANT

    rotation = _plot_rotation(bbox, options)
    p1 = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (float(bbox.x1), float(bbox.y1), 0.0))
    p2 = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (float(bbox.x2), float(bbox.y2), 0.0))

    plot.ResetToDefaults()
    plot.PlotType = AC_WINDOW
    plot.SetWindowToPlot(p1, p2)
    plot.ConfigName = options.plot_device
    plot.CanonicalMediaName = media_name
    plot.CenterPlot = options.center_plot
    plot.UseStandardScale = options.fit_to_paper
    if options.fit_to_paper:
        plot.StandardScale = AC_SCALE_TO_FIT
    plot.PlotRotation = rotation
    plot.PlotWithLineweights = options.lineweights

    if options.plot_style:
        try:
            plot.StyleSheet = options.plot_style
        except Exception as exc:
            logger.warning("[plot] Could not set plot style %s: %s", options.plot_style, exc)

    if options.monochrome and not options.plot_style:
        for style_name in ("monochrome.ctb", "Monochrome.ctb"):
            try:
                plot.StyleSheet = style_name
                break
            except Exception:
                continue

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    plot.PlotToFile(str(pdf_path.resolve()))
    _wait_for_file(pdf_path)


def _plot_rotation(bbox: BBox, options: PrintOptions) -> int:
    if bbox.height > bbox.width and options.rotate_portrait:
        return AC_90_DEGREES
    return AC_0_DEGREES


def _wait_for_file(path: Path, timeout_sec: float = 30.0) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if path.is_file() and path.stat().st_size > 0:
            return
        time.sleep(0.25)
    raise RuntimeError(f"Plot output not created: {path}")
