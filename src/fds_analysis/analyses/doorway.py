"""Flow through openings: velocity normal to each OPEN vent in a wall and the neutral plane.

An opening is analyzed when a slice written with VECTOR=.TRUE. cuts through it vertically
(e.g. a door at x = 3.6 m and a slice at y = 1.2 m within the door width).
"""

import matplotlib.pyplot as plt
import numpy as np

from fds_analysis.analyses.base import AnalysisResult
from fds_analysis.defaults import color_limits
from fds_analysis.plots import CATEGORICAL, GRAY, TEXT2, slice_map
from fds_analysis.plots.fields import VELOCITY_OF_AXIS

_IDX = {"x": (0, 1), "y": (2, 3), "z": (4, 5)}


def neutral_plane(z: np.ndarray, u: np.ndarray) -> float | None:
    """Lowest height where u changes sign (linear interpolation); None if it never does."""
    idx = np.where(np.diff(np.sign(u)) != 0)[0]
    if len(idx) == 0:
        return None
    i = idx[0]
    return float(z[i] - u[i] * (z[i + 1] - z[i]) / (u[i + 1] - u[i]))


def find_doorways(data) -> list[dict]:
    """OPEN vents on a side wall of the domain that a VECTOR slice cuts vertically."""
    if data.fds is None:
        return []
    domain = data.fds.domain
    slices = [s for s in data.planar_slices() if s["vector"]]
    found = []
    opens = [v for v in data.fds.all("VENT") if v.get("SURF_ID") == "OPEN" and v.get("XB")]
    for k, v in enumerate(opens, start=1):
        xb = v.get("XB")
        normal = next((a for a in ("x", "y") if abs(xb[_IDX[a][1]] - xb[_IDX[a][0]]) < 1e-9),
                      None)
        if normal is None:                       # floor/ceiling vents are not doorways
            continue
        n0, n1 = _IDX[normal]
        pos = xb[n0]
        if abs(pos - domain[n1]) < 1e-6:
            side = "max"
        elif abs(pos - domain[n0]) < 1e-6:
            side = "min"
        else:
            continue
        across = "y" if normal == "x" else "x"   # the slice must be normal to this axis
        a0, a1 = _IDX[across]
        cands = [s for s in slices if s["axis"] == across and xb[a0] <= s["value"] <= xb[a1]]
        if not cands:
            continue
        mid = 0.5 * (xb[a0] + xb[a1])
        s = min(cands, key=lambda c: abs(c["value"] - mid))
        found.append({"name": f"doorway_{v.get('ID') or k}",
                      "slice": {"quantity": s["quantity"], "axis": s["axis"], "value": s["value"]},
                      "normal": normal, "position": pos, "side": side,
                      "z_range": (xb[4], xb[5])})
    return found


def doorway_flow(data, name: str, slice: dict, normal: str, position: float, side: str,
                 z_range: tuple[float, float]) -> AnalysisResult:
    """Time-mean outward velocity over height just inside the opening, and its neutral plane."""
    slc = data.slice(slice["quantity"], slice["axis"], slice["value"])
    t_avg = data.t_avg
    nodes, z = slc.coords[normal], slc.coords["z"]
    inside = nodes[nodes < position - 1e-6] if side == "max" else nodes[nodes > position + 1e-6]
    n_used = float(inside[-1] if side == "max" else inside[0])
    i = int(np.argmin(np.abs(nodes - n_used)))
    sign = 1.0 if side == "max" else -1.0
    u_out = sign * slc.time_mean(*t_avg, VELOCITY_OF_AXIS[normal])[i]
    z0, z1 = z_range
    keep = (z >= z0 - 1e-9) & (z <= z1 + 1e-9)
    zn = neutral_plane(z[keep], u_out[keep])

    fig, (ax_map, ax_u) = plt.subplots(1, 2, figsize=(10, 3.8), layout="constrained",
                                       width_ratios=[1.5, 1])
    vmin, vmax = color_limits(slc.quantity, slc.time_mean(*t_avg), data.fds)
    slice_map(ax_map, slc, t_avg, vectors=True, fds=data.fds, vmin=vmin, vmax=vmax,
              reverse="VISIBILITY" in slc.quantity)
    ax_map.axvline(n_used, color=CATEGORICAL[1], lw=1, ls=":")

    ax_u.axvline(0, color=GRAY, lw=1)
    ax_u.plot(u_out, z, color=CATEGORICAL[0], marker="o", ms=3)
    for lo, hi in [(z[0], z0), (z1, z[-1])]:
        if hi - lo > 1e-6:
            ax_u.axhspan(lo, hi, color="#e6e6e6", zorder=0)
    ax_u.text(0.98, 0.5 * (z1 + z[-1]), "wall", transform=ax_u.get_yaxis_transform(),
              ha="right", va="center", color=TEXT2, fontsize=8)
    if zn is not None:
        ax_u.axhline(zn, color=CATEGORICAL[1], ls="--", lw=1)
        ax_u.text(0.98, zn, f"neutral plane {zn:.2f} m ", transform=ax_u.get_yaxis_transform(),
                  ha="right", va="bottom", color=TEXT2, fontsize=8)
    ax_u.set(xlabel="outward velocity (m/s)", ylabel="z (m)", ylim=(z[0], z[-1]),
             title=f"Mean velocity at {normal} = {n_used:.2f} m "
                   f"({t_avg[0]:.0f}-{t_avg[1]:.0f} s)")
    fig.suptitle(f"{data.config.name}: {name}", fontsize=11)

    metrics = {
        f"{normal}_m": n_used,
        "opening_z_m": [z0, z1],
        "neutral_plane_m": zn,
        "max_outflow_mps": float(u_out[keep].max()),
        "max_inflow_mps": float(-u_out[keep].min()),
    }
    return AnalysisResult(name=name, metrics=metrics, figure=fig)
