"""Plotting building blocks. Each function draws on a given Axes; callers own the layout."""

from fds_analysis.plots.fields import slice_map
from fds_analysis.plots.geometry import draw_geometry
from fds_analysis.plots.style import CATEGORICAL, GRAY, SEQ, TEXT, TEXT2, use_style
from fds_analysis.plots.timeseries import devc_panel, hrr_panel

__all__ = ["slice_map", "draw_geometry", "CATEGORICAL", "GRAY", "SEQ", "TEXT", "TEXT2",
           "use_style", "devc_panel", "hrr_panel"]
