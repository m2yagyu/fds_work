"""Color maps of 2D slices."""

import numpy as np

from fds_analysis.io import FdsInput, Slice2D
from fds_analysis.plots.geometry import draw_geometry
from fds_analysis.plots.style import SEQ, TEXT

VELOCITY_OF_AXIS = {"x": "u", "y": "v", "z": "w"}


def _arrow_steps(ca, cb) -> tuple[int, int]:
    """Index steps for velocity arrows: about 18 across a compact slice; on a long thin slice
    about 8 across the short side and at most 45 along the long side."""
    la, lb = float(np.ptp(ca)), float(np.ptp(cb))
    short, long_ = min(la, lb), max(la, lb)
    s_short = min(short / 8, long_ / 18)
    s_long = max(long_ / 45, s_short)
    da, db = la / max(len(ca) - 1, 1), lb / max(len(cb) - 1, 1)
    ga, gb = (s_long, s_short) if la >= lb else (s_short, s_long)
    return max(1, round(ga / da)), max(1, round(gb / db))


def slice_map(ax, slc: Slice2D, t_avg: tuple[float, float], vectors: bool = False,
              vmin: float | None = None, vmax: float | None = None, reverse: bool = False,
              fds: FdsInput | None = None, title: str | None = None,
              cbar_location: str = "right"):
    """Time-averaged slice as a color map, with optional in-plane velocity arrows and geometry.

    reverse=True makes small values dark (e.g. visibility, where small means more smoke).
    cbar_location="bottom" suits long thin slices.
    """
    a, b = slc.axes
    ca, cb = slc.coords[a], slc.coords[b]
    field = slc.time_mean(*t_avg)
    cmap = SEQ.reversed() if reverse else SEQ
    pc = ax.pcolormesh(ca, cb, field.T, cmap=cmap, shading="gouraud", vmin=vmin, vmax=vmax)
    if vectors and slc.vector:
        va = slc.time_mean(*t_avg, VELOCITY_OF_AXIS[a])
        vb = slc.time_mean(*t_avg, VELOCITY_OF_AXIS[b])
        sa, sb = _arrow_steps(ca, cb)
        ax.quiver(ca[::sa], cb[::sb], va[::sa, ::sb].T, vb[::sa, ::sb].T,
                  color=TEXT, width=0.004 if sa == sb else 0.0015)
    if fds is not None:
        draw_geometry(ax, fds, slc.normal, slc.position, slc.axes,
                      extent=(ca[0], ca[-1], cb[0], cb[-1]))
    over = vmax is not None and np.nanmax(field) > vmax
    under = vmin is not None and np.nanmin(field) < vmin
    extend = {(True, True): "both", (True, False): "max", (False, True): "min"}.get(
        (over, under), "neither")
    if cbar_location == "bottom":
        cbar = ax.figure.colorbar(pc, ax=ax, extend=extend, location="bottom", aspect=50,
                                  shrink=0.6, pad=0.02)
    else:
        cbar = ax.figure.colorbar(pc, ax=ax, shrink=0.9, extend=extend)
    cbar.ax.set_title(f"({slc.unit})", fontsize=8, loc="left")
    if title is None:
        title = (f"{slc.quantity}\n{slc.normal} = {slc.position:.2f} m, "
                 f"mean {t_avg[0]:.0f}-{t_avg[1]:.0f} s")
    ax.set(xlabel=f"{a} (m)", ylabel=f"{b} (m)", aspect="equal",
           xlim=(ca[0], ca[-1]), ylim=(cb[0], cb[-1]))
    ax.set_title(title, fontsize=10)
    ax.grid(False)
    return pc
