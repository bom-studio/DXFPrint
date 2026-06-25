"""Plot backend package."""

from src.dxf_pipeline.plot_backends.autocad import AutoCADPlotBackend
from src.dxf_pipeline.plot_backends.manual import ManualPlotBackend
from src.dxf_pipeline.plot_backends.trueview import TrueViewPlotBackend

BACKENDS = {
    "autocad": AutoCADPlotBackend,
    "trueview": TrueViewPlotBackend,
    "manual": ManualPlotBackend,
}


def get_plot_backend(name: str):
    key = name.lower()
    if key not in BACKENDS:
        raise ValueError(f"Unknown plot backend: {name}. Choose from: {', '.join(BACKENDS)}")
    return BACKENDS[key]()
