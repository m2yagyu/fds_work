"""Overlay of the FDS geometry (obstructions, open vents, domain edge) on a slice plane."""

from matplotlib.patches import Rectangle

from fds_analysis.io import FdsInput
from fds_analysis.plots.style import TEXT

_IDX = {"x": (0, 1), "y": (2, 3), "z": (4, 5)}


def draw_geometry(ax, fds: FdsInput, normal: str, position: float, axes: tuple[str, str],
                  extent: tuple[float, float, float, float] | None = None):
    """Draw what the plane `normal` = `position` cuts: OBSTs as gray boxes, the domain edge as
    a dark frame, and OPEN vents on it as white gaps.

    extent (a_min, a_max, b_min, b_max): the part of the plane shown (the slice); the frame is
    the domain clipped to it, since a slice may cover only part of the domain's bounding box.
    """
    a, b = axes
    (a0, a1), (b0, b1), (n0, n1) = _IDX[a], _IDX[b], _IDX[normal]
    eps = 1e-6

    for o in fds.all("OBST"):
        xb = o.get("XB")
        if xb and xb[n0] - eps <= position <= xb[n1] + eps:
            ax.add_patch(Rectangle((xb[a0], xb[b0]), xb[a1] - xb[a0], xb[b1] - xb[b0],
                                   color="#bfbfbf", zorder=3))

    d = list(fds.domain)
    if extent is not None:
        d[a0], d[a1] = max(d[a0], extent[0]), min(d[a1], extent[1])
        d[b0], d[b1] = max(d[b0], extent[2]), min(d[b1], extent[3])
    ax.add_patch(Rectangle((d[a0], d[b0]), d[a1] - d[a0], d[b1] - d[b0], fill=False,
                           ec=TEXT, lw=2.5, zorder=4, clip_on=False))
    for v in fds.all("VENT"):
        xb = v.get("XB")
        if v.get("SURF_ID") != "OPEN" or not xb:
            continue
        if not (xb[n0] - eps <= position <= xb[n1] + eps):
            continue
        # The vent cut by the plane is a segment along a or b on the domain edge.
        ax.plot([xb[a0], xb[a1]], [xb[b0], xb[b1]], color="white", lw=3.5,
                solid_capstyle="butt", zorder=5, clip_on=False)
