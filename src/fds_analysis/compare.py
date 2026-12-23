"""Comparison of several runs: a fire room, alone or with a corridor attached to its opening.

python -m fds_analysis compare CASE_DIR [CASE_DIR ...] [--names ...] [--t-avg T0 T1] [--out-dir D]

Two kinds of figures:

- For each run without a corridor (e.g. the fire room alone), the room in detail
  (<CHID>_soot_budget, _layer_visibility, _extinction_profile, _mixed_estimate, _doorway_time):
  how the soot produced by the fire is stored in the room or leaves it, and how that sets the
  visibility at eye height.
- For all runs together (cmp_arrival, cmp_soot_flux, cmp_layer_height, cmp_room): arrival of the
  smoke and soot transport along the corridor centerline, and the fire room in each run.

Everything is read from each run's .fds file and output. The runs must follow the output
conventions of tools/gen_cases.py (the names below); what a run lacks is reported and the
figures that need it are skipped.

  SOOTMASS_room        soot mass in the fire room (VOLUME INTEGRAL; its XB is the room)
  SOOT_door, SOOTP_door, SOOTN_door, MP_door, MN_door
                       flows through a cross-section in the room's opening (normal to y)
  VIS_R<n>, EXT_R<n>   eye-height points in the room; LH_R<n> where a layer line exists
  VIS_RD               eye-height point just in front of the opening, inside the room
  VIS_<tag>, EXT_<tag>, LH_<tag>, SOOT_<tag>, SOOTP_<tag>, SOOTN_<tag>
                       corridor stations (point and cross-section with the same tag)
  CENTERLINE: x,y ...  comment line: corridor centerline in plan, from the opening to the exit
  The burner: the VENT whose SURF has HRRPUA; the fuel: &REAC FUEL (MLR_<FUEL> in _hrr.csv).
"""

import json
import os
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

from fds_analysis import plots
from fds_analysis.analyses.doorway import neutral_plane
from fds_analysis.case import CaseData
from fds_analysis.config import load_config

# Output conventions (see the module docstring)
ROOM_MASS = "SOOTMASS_room"
DOOR = "door"
DOOR_POINT = "RD"
ROOM_POINT = re.compile(r"^VIS_(R\d+)$")
CENTERLINE = "CENTERLINE"

EYE = 1.7            # eye height [m] of the visibility points
VIS_LIMIT = 1.5      # visibility threshold [m]
VIS_ARRIVAL = 29.9   # FDS caps visibility at 30 m: below this, smoke has arrived
SMOOTH_S = 10.0      # moving-average window [s] for time derivatives and flows
STYLE = {"font.size": 12, "axes.titlesize": 12, "legend.fontsize": 10,
         "xtick.labelsize": 11, "ytick.labelsize": 11, "axes.labelsize": 12}


# --------------------------------------------------------------------------- data helpers

def smooth(t, y, window=SMOOTH_S):
    """Centered moving average; near the ends it averages over the samples that exist."""
    n = max(1, int(round(window / np.median(np.diff(t)))))
    k = np.ones(n)
    return np.convolve(y, k, mode="same") / np.convolve(np.ones_like(y), k, mode="same")


def ratio(a, b, ok):
    """a / b where ok, NaN elsewhere."""
    return np.divide(a, b, out=np.full_like(a, np.nan, dtype=float), where=ok)


def first_time(t, y, below):
    """First time y < below (NaN if never)."""
    i = np.nonzero(y < below)[0]
    return float(t[i[0]]) if len(i) else float("nan")


def parse_centerline(text: str | None) -> np.ndarray | None:
    """Points of a "CENTERLINE:" line ("x,y x,y ...") as an (n, 2) array; None if absent."""
    if not text:
        return None
    pts = [tuple(float(v) for v in p.split(",")) for p in text.split()]
    if len(pts) < 2 or any(len(p) != 2 for p in pts):
        raise ValueError(f"bad CENTERLINE line: {text!r} (expected 'x,y x,y ...')")
    return np.array(pts, dtype=float)


def turns(path: np.ndarray | None) -> tuple[list[float], float]:
    """Centerline distance [m] of each turn, and the total centerline length."""
    if path is None or len(path) < 2:
        return [], 0.0
    cum = np.cumsum(np.hypot(*np.diff(path, axis=0).T))
    return list(cum[:-1]), float(cum[-1])


def along(path: np.ndarray, x: float, y: float, axis: str) -> tuple[float, float]:
    """Distance s along the centerline of the point nearest (x, y), and the sign (+1/-1) of
    the walking direction along `axis` ('X' or 'Y') on that segment."""
    best, cum = None, 0.0
    for p0, p1 in zip(path[:-1], path[1:]):
        seg = p1 - p0
        length = float(np.hypot(*seg))
        u = float(np.clip(np.dot([x, y] - p0, seg) / length**2, 0, 1))
        dist = float(np.hypot(*(p0 + u * seg - [x, y])))
        if best is None or dist < best[0]:
            comp = seg[0] if axis == "X" else seg[1]
            best = (dist, cum + u * length, 1.0 if comp > 0 else -1.0)
        cum += length
    return best[1], best[2]


def window_axis(xb) -> str | None:
    """Normal of a cross-section XB: 'X' if x0 == x1, 'Y' if y0 == y1, else None."""
    if abs(xb[1] - xb[0]) < 1e-9:
        return "X"
    if abs(xb[3] - xb[2]) < 1e-9:
        return "Y"
    return None


def room_tags(fds) -> list[str]:
    """Tags R<n> of the eye-height points in the fire room, sorted by n."""
    tags = [m.group(1) for d in fds.all("DEVC") if (m := ROOM_POINT.match(d.get("ID") or ""))]
    return sorted(tags, key=lambda s: int(s[1:]))


def corridor_stations(fds) -> tuple[np.ndarray | None, list[dict]]:
    """The corridor centerline (None if the input has no CENTERLINE line) and the stations:
    tags with an eye-height point VIS_<tag> (XYZ) and a cross-section SOOT_<tag> (XB), as
    {tag, s (distance along the centerline [m]), sign (walking direction along the section's
    normal)}, sorted by s. The room points and the opening are not stations."""
    centerline = parse_centerline(fds.tagged_line(CENTERLINE))
    if centerline is None:
        return None, []
    devcs = {d.get("ID"): d for d in fds.all("DEVC") if d.get("ID")}
    skip = set(room_tags(fds)) | {DOOR_POINT}
    stations = []
    for k, d in devcs.items():
        if not k.startswith("VIS_") or d.get("XYZ") is None or k[4:] in skip:
            continue
        tag = k[4:]
        win = devcs.get(f"SOOT_{tag}")
        axis = window_axis(win.get("XB")) if win is not None else None
        if axis is None:
            continue
        x, y = d.get("XYZ")[:2]
        s, sign = along(centerline, x, y, axis)
        stations.append({"tag": tag, "s": s, "sign": sign})
    stations.sort(key=lambda st: st["s"])
    return centerline, stations


def _param(fds, group, key, default):
    nl = fds.all(group)
    v = nl[0].get(key) if nl else None
    return v if v is not None else default


# --------------------------------------------------------------------------- one run

class Run:
    """One run: its data, the constants it was computed with and its outputs by role."""

    def __init__(self, case_dir, label, t_avg, color):
        self.data = CaseData(load_config(case_dir, t_avg=t_avg))
        self.name = self.data.config.chid
        self.label = label
        self.color = color
        self.t_avg = self.data.t_avg
        fds = self.data.fds
        if fds is None:
            raise ValueError(f"{case_dir}: no .fds file")
        devcs = {d.get("ID"): d for d in fds.all("DEVC") if d.get("ID")}
        self.devc_nl = devcs
        missing = [k for k in (ROOM_MASS, f"SOOT_{DOOR}", f"VIS_{DOOR_POINT}") if k not in devcs]
        if missing:
            raise ValueError(f"{self.name}: compare needs the room outputs of tools/gen_cases.py; "
                             f"missing DEVC {missing}")
        self.soot_yield = float(_param(fds, "REAC", "SOOT_YIELD", 0.0))
        self.fuel = _param(fds, "REAC", "FUEL", None)
        self.km = float(_param(fds, "MISC", "MASS_EXTINCTION_COEFFICIENT", 8700.0))
        self.vis_factor = float(_param(fds, "MISC", "VISIBILITY_FACTOR", 3.0))
        room = devcs[ROOM_MASS].get("XB")
        self.room_xb = room
        self.room_area = (room[1] - room[0]) * (room[3] - room[2])
        self.room_height = room[5] - room[4]
        self.door_xb = devcs[f"SOOT_{DOOR}"].get("XB")   # cross-section in the room's opening
        if window_axis(self.door_xb) != "Y":
            raise ValueError(f"{self.name}: SOOT_{DOOR} must be normal to y (others not supported)")
        surfs = fds.surfaces
        self.fire_xb = next((v.get("XB") for v in fds.all("VENT")
                             if surfs.get(v.get("SURF_ID")) is not None
                             and surfs[v.get("SURF_ID")].get("HRRPUA") is not None), None)
        self.t = self.data.devc["Time"]

        # Room points R<n> (sorted by n), those with a layer line, and the one nearest the opening
        self.room_tags = room_tags(fds)
        self.layer_tags = [t for t in self.room_tags if f"LH_{t}" in devcs]
        self.near_layer_tag = (min(self.layer_tags, key=lambda t: self._door_distance(t))
                               if self.layer_tags else None)

        # Corridor: centerline and stations (point + cross-section with the same tag)
        self.centerline, self.stations = corridor_stations(fds)

    def _door_distance(self, tag):
        x, y = self.point_xy(tag)
        xc = 0.5 * (self.door_xb[0] + self.door_xb[1])
        return float(np.hypot(x - xc, y - self.door_xb[2]))

    @property
    def door_x_center(self):
        return 0.5 * (self.door_xb[0] + self.door_xb[1])

    def point_xy(self, tag):
        """Plan position (x, y) of the eye-height point VIS_<tag>, from its XYZ in the .fds."""
        xyz = self.devc_nl[f"VIS_{tag}"].get("XYZ")
        return xyz[0], xyz[1]

    def point_label(self, tag):
        """Readable name of a room point, from its position relative to the opening."""
        x, y = self.point_xy(tag)
        x0, x1, y0, y1 = self.room_xb[:4]
        dx0, dx1, dy = self.door_xb[0], self.door_xb[1], self.door_xb[2]
        xc = 0.5 * (dx0 + dx1)
        if abs(y - dy) < 1.0 and dx0 <= x <= dx1:
            words = "in front of the opening"
        else:
            near = abs(y - dy) < 0.5 * (y1 - y0)
            side = "left" if x < xc - 0.5 else "right" if x > xc + 0.5 else "center"
            words = f"{'near' if near else 'far from'} the opening, {side}"
        return f"{words} ({x:g}, {y:g} m)"

    def devc(self, col):
        return self.data.devc[col]

    def mean(self, col):
        return self.data.devc.window_mean(col, *self.t_avg)

    def generation(self):
        """Soot production rate [kg/s] = SOOT_YIELD x fuel mass rate, on the DEVC times."""
        h = self.data.hrr
        col = f"MLR_{self.fuel}"
        if col not in h:
            raise ValueError(f"{self.name}: no {col} column in the _hrr.csv file")
        return self.soot_yield * np.interp(self.t, h["Time"], h[col])

    def generation_mean(self):
        g = self.generation()
        m = (self.t >= self.t_avg[0]) & (self.t <= self.t_avg[1])
        return float(g[m].mean())

    def slice_normal_x(self, word):
        """The planar slice of a quantity containing `word`, normal to x, nearest the center of
        the opening: (quantity, position), or None."""
        cands = [s for s in self.data.planar_slices()
                 if word in s["quantity"] and s["axis"] == "x"]
        if not cands:
            return None
        s = min(cands, key=lambda s: abs(s["value"] - self.door_x_center))
        return s["quantity"], s["value"]


def _save(fig, out, name):
    fig.savefig(out / f"{name}.png", dpi=130)
    plt.close(fig)
    print(f"  wrote {out / name}.png")


# --------------------------------------------------------------------------- the room alone

def room_soot_budget(r, out):
    t = r.t
    g = r.generation()
    m = r.devc(ROOM_MASS)
    dmdt = np.gradient(smooth(t, m), t)
    f = smooth(t, r.devc(f"SOOT_{DOOR}"))
    fig, axs = plt.subplots(2, 1, sharex=True, figsize=(10, 7), height_ratios=[2, 1],
                            layout="constrained")
    ax = axs[0]
    ax.plot(t, g * 1e3, color=plots.GRAY, lw=2.5, label="generated (soot yield x fuel rate)")
    ax.plot(t, f * 1e3, color=plots.CATEGORICAL[0], label="out through the opening (net)")
    ax.plot(t, dmdt * 1e3, color=plots.CATEGORICAL[1], label="stored in the room (dM/dt)")
    ax.plot(t, (f + dmdt) * 1e3, color=plots.TEXT, ls="--", lw=1.2, label="out + stored")
    ax.set(ylabel="soot mass rate (g/s)", title="Soot budget of the fire room")
    ax.legend(frameon=False, fontsize=10, loc="upper left")
    ax = axs[1]
    ok = g > 0.05 * g.max()
    ax.plot(t, ratio(f + dmdt, g, ok), color=plots.TEXT)
    ax.plot(t, ratio(f, g, ok), color=plots.CATEGORICAL[0])
    ax.plot(t, ratio(dmdt, g, ok), color=plots.CATEGORICAL[1])
    ax.axhline(1.0, color=plots.GRAY, ls="--", lw=1)
    ax.set(xlabel="Time (s)", ylabel="fraction of generated", ylim=(-0.1, 1.3),
           title="Fractions: out (blue), stored (orange), closure (black)")
    for a in axs:
        a.set_xlim(0, t[-1])
    fig.suptitle(f"{r.label}: where the soot goes", fontsize=14)
    _save(fig, out, f"{r.name}_soot_budget")
    w = (t >= r.t_avg[0]) & (t <= r.t_avg[1])
    return {"generated_g_s": float(g[w].mean() * 1e3), "out_g_s": float(f[w].mean() * 1e3),
            "stored_g_s": float(dmdt[w].mean() * 1e3),
            "closure": float(((f + dmdt)[w].mean()) / g[w].mean())}


def draw_room_plan(ax, r, tags, colors):
    """Plan view of the fire room: walls, fire, opening and the points `tags`."""
    x0, x1, y0, y1 = r.room_xb[:4]
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec=plots.TEXT, lw=1.5))
    f = r.fire_xb
    if f is not None:
        ax.add_patch(Rectangle((f[0], f[2]), f[1] - f[0], f[3] - f[2], color="#d0d0d0", lw=0))
        ax.text(0.5 * (f[0] + f[1]), 0.5 * (f[2] + f[3]), "fire", ha="center", va="center")
    d = r.door_xb
    ax.plot([d[0] - 0.05, d[1] + 0.05], [y1, y1], color="white", lw=4, solid_capstyle="butt")
    ax.text(0.5 * (d[0] + d[1]), y1 + 0.15, "opening", ha="center", va="bottom")
    for tag, c in zip(tags, colors):
        x, y = r.point_xy(tag)
        ax.plot(x, y, "o", ms=9, color=c, mec="white", mew=1.5)
    ax.set(xlim=(x0 - 0.3, x1 + 0.3), ylim=(y0 - 0.3, y1 + 0.9), aspect="equal",
           xlabel="x (m)", ylabel="y (m)", title=f"Points at {EYE} m")
    ax.grid(False)


def room_layer_visibility(r, out):
    t = r.t
    others = [x for x in r.room_tags if x not in r.layer_tags]
    tags = r.layer_tags + others + [DOOR_POINT]
    colors = dict(zip(tags, plots.CATEGORICAL))
    fig, axd = plt.subplot_mosaic([["lh", "plan"], ["vis", "plan"]], figsize=(13, 7.5),
                                  width_ratios=[2.6, 1], layout="constrained")
    axs = [axd["lh"], axd["vis"]]
    axs[0].sharex(axs[1])
    res = {}
    for tag in r.layer_tags:
        lh = r.devc(f"LH_{tag}")
        axs[0].plot(t, lh, color=colors[tag], label=r.point_label(tag))
        res[f"layer_below_eye_s_{tag}"] = first_time(t, lh, EYE)
    axs[0].axhline(EYE, color=plots.GRAY, ls="--", lw=1)
    axs[0].text(0.01, EYE, f"eye height {EYE} m", transform=axs[0].get_yaxis_transform(),
                va="bottom", fontsize=10, color=plots.TEXT2)
    axs[0].set(ylabel="layer height (m)", title="Smoke layer interface", ylim=(0, 2.7))
    axs[0].legend(frameon=False, fontsize=10)
    for tag in tags:
        v = r.devc(f"VIS_{tag}")
        axs[1].plot(t, v, color=colors[tag], label=r.point_label(tag))
        res[f"vis_below_limit_s_{tag}"] = first_time(t, v, VIS_LIMIT)
    axs[1].axhline(VIS_LIMIT, color=plots.GRAY, ls="--", lw=1)
    axs[1].text(0.01, VIS_LIMIT, f"{VIS_LIMIT} m", transform=axs[1].get_yaxis_transform(),
                va="bottom", fontsize=10, color=plots.TEXT2)
    axs[1].set(xlabel="Time (s)", ylabel=f"visibility at {EYE} m (m)",
               title="Visibility at eye height", xlim=(0, t[-1]))
    axs[1].legend(frameon=False, fontsize=11, loc="upper right")
    draw_room_plan(axd["plan"], r, tags, [colors[t_] for t_ in tags])
    for tag in r.layer_tags:
        for ax in axs:
            for key in (f"layer_below_eye_s_{tag}", f"vis_below_limit_s_{tag}"):
                ax.axvline(res[key], color=colors[tag], lw=0.8,
                           ls=":" if key.startswith("layer") else "-.")
    fig.suptitle(f"{r.label}: layer descent and visibility\n"
                 f"(vertical lines, dotted: layer reaches {EYE} m; dash-dot: visibility < "
                 f"{VIS_LIMIT} m)", fontsize=13)
    _save(fig, out, f"{r.name}_layer_visibility")
    return res


def room_extinction_profile(r, out):
    spec = r.slice_normal_x("EXTINCTION")
    if spec is None or len(r.layer_tags) < 2:
        print(f"  {r.name}: no EXTINCTION slice normal to x or fewer than 2 layer points; "
              "extinction_profile skipped")
        return
    quantity, pos = spec
    slc = r.data.slice(quantity, "x", pos)
    y, z = slc.coords["y"], slc.coords["z"]
    k_limit = r.vis_factor / VIS_LIMIT          # extinction at the visibility threshold
    by_distance = sorted(r.layer_tags, key=r._door_distance)
    far, near = r.point_xy(by_distance[-1])[1], r.point_xy(by_distance[0])[1]
    cols = [(far, f"y = {far:.1f} m (back of the room)"),
            (near, f"y = {near:.1f} m (near the opening)")]
    vmax = float(np.nanpercentile(slc.data, 99))
    fig, axs = plt.subplots(1, 2, sharey=True, figsize=(13, 5.2), layout="constrained")
    for ax, (yy, title) in zip(axs, cols):
        j = int(np.argmin(np.abs(y - yy)))
        prof = slc.data[:, j, :]                    # (time, z)
        pc = ax.pcolormesh(slc.times, z, prof.T, cmap=plots.SEQ, vmin=0, vmax=vmax,
                           shading="nearest")
        prof_s = np.apply_along_axis(lambda c: smooth(slc.times, c), 0, prof)
        ax.contour(slc.times, z, prof_s.T, levels=[k_limit], colors="white", linewidths=1.2)
        ax.axhline(EYE, color=plots.CATEGORICAL[1], lw=1.2, ls="--")
        ax.set(title=title, xlabel="Time (s)")
        ax.grid(False)
    axs[0].set_ylabel("height z (m)")
    cb = fig.colorbar(pc, ax=axs, shrink=0.9)
    cb.ax.set_title("(1/m)", fontsize=10, loc="left")
    fig.suptitle(f"{r.label}: extinction coefficient over height and time at x = {pos:g} m "
                 f"(white: visibility = {VIS_LIMIT} m, {SMOOTH_S:g} s average; orange: eye height)",
                 fontsize=13)
    _save(fig, out, f"{r.name}_extinction_profile")


def room_mixed_estimate(r, out):
    t = r.t
    m = r.devc(ROOM_MASS)
    vol = r.room_area * r.room_height
    k_room = r.km * m / vol
    lh = np.mean([smooth(t, r.devc(f"LH_{tag}")) for tag in r.layer_tags], axis=0)
    upper = np.clip(r.room_height - lh, 0.1, None) * r.room_area
    k_upper = r.km * m / upper
    ext = np.mean([r.devc(f"EXT_{tag}") for tag in r.room_tags], axis=0)
    n = len(r.room_tags)
    fig, axd = plt.subplot_mosaic([["k", "plan"], ["ratio", "plan"]], figsize=(13, 7.5),
                                  width_ratios=[2.6, 1], layout="constrained")
    axs = [axd["k"], axd["ratio"]]
    axs[0].sharex(axs[1])
    draw_room_plan(axd["plan"], r, r.room_tags, [plots.TEXT] * n)
    axs[0].plot(t, smooth(t, ext), color=plots.TEXT,
                label=f"FDS, mean of the {n} points at {EYE} m (black, right)")
    axs[0].plot(t, k_room, color=plots.CATEGORICAL[0], label="soot mass spread over the room")
    axs[0].plot(t, k_upper, color=plots.CATEGORICAL[1],
                label="soot mass spread over the upper layer")
    axs[0].axhline(r.vis_factor / VIS_LIMIT, color=plots.GRAY, ls="--", lw=1)
    axs[0].set(ylabel="extinction coefficient (1/m)",
               title=f"Extinction at eye height vs. estimates from the room's soot mass\n"
                     f"(K = {r.km:g} m²/kg x soot density)")
    axs[0].legend(frameon=False, fontsize=10, loc="upper left")
    ok = k_room > 0.05
    axs[1].plot(t, ratio(smooth(t, ext), k_room, ok), color=plots.CATEGORICAL[0],
                label="FDS / room-mixed")
    axs[1].plot(t, ratio(smooth(t, ext), k_upper, ok), color=plots.CATEGORICAL[1],
                label="FDS / upper-layer")
    axs[1].axhline(1.0, color=plots.GRAY, ls="--", lw=1)
    axs[1].set(xlabel="Time (s)", ylabel="ratio", xlim=(0, t[-1]), ylim=(0, 3),
               title="Ratio of eye-height extinction to the estimates")
    axs[1].legend(frameon=False, fontsize=10)
    fig.suptitle(f"{r.label}: how much of the visibility the soot mass alone explains",
                 fontsize=13)
    _save(fig, out, f"{r.name}_mixed_estimate")
    w = (t >= r.t_avg[0]) & (t <= r.t_avg[1])
    return {"ext_eye_mean": float(ext[w].mean()), "k_room_mixed": float(k_room[w].mean()),
            "k_upper_layer": float(k_upper[w].mean())}


def room_doorway_time(r, out):
    spec = r.slice_normal_x("TEMPERATURE")
    if spec is None:
        print(f"  {r.name}: no TEMPERATURE slice normal to x; doorway_time skipped")
        return
    quantity, pos = spec
    slc = r.data.slice(quantity, "x", pos)
    if "v" not in slc.vector:
        print(f"  {r.name}: the TEMPERATURE slice has no VECTOR; doorway_time skipped")
        return
    y, z = slc.coords["y"], slc.coords["z"]
    j = int(np.nonzero(y < r.door_xb[2] - 1e-6)[0][-1])     # last node inside the room
    zn = np.array([neutral_plane(z, slc.vector["v"][k, j, :]) or np.nan
                   for k in range(len(slc.times))])
    t = r.t
    fig, axs = plt.subplots(3, 1, sharex=True, figsize=(10, 9), layout="constrained")
    axs[0].plot(slc.times, zn, color=plots.TEXT)
    axs[0].set(ylabel="height (m)", ylim=(0, r.room_height),
               title=f"Neutral plane at the opening (y = {y[j]:.2f} m, x = {pos:g} m)")
    axs[1].plot(t, smooth(t, r.devc(f"MP_{DOOR}")), color=plots.CATEGORICAL[0], label="out")
    axs[1].plot(t, -smooth(t, r.devc(f"MN_{DOOR}")), color=plots.CATEGORICAL[1], label="in")
    axs[1].set(ylabel="gas (kg/s)", title="Gas flow through the opening")
    axs[1].legend(frameon=False, fontsize=10)
    axs[2].plot(t, smooth(t, r.devc(f"SOOTP_{DOOR}")) * 1e3, color=plots.CATEGORICAL[0],
                label="out")
    axs[2].plot(t, -smooth(t, r.devc(f"SOOTN_{DOOR}")) * 1e3, color=plots.CATEGORICAL[1],
                label="in (back into the room)")
    axs[2].set(xlabel="Time (s)", ylabel="soot (g/s)", xlim=(0, t[-1]),
               title="Soot flow through the opening")
    axs[2].legend(frameon=False, fontsize=10)
    fig.suptitle(f"{r.label}: the opening over time", fontsize=14)
    _save(fig, out, f"{r.name}_doorway_time")


# --------------------------------------------------------------------------- all runs

def _turn_marks(ax, runs):
    for r in runs:
        for s in turns(r.centerline)[0]:
            ax.axvline(s, color=r.color, lw=0.8, ls=":")


def cmp_arrival(runs, out):
    corridors = [r for r in runs if r.centerline is not None]
    fig, axs = plt.subplots(2, 1, sharex=True, figsize=(10, 8.5), layout="constrained")
    res = {}
    for r in runs:
        pts = [(DOOR_POINT, -0.5)] + [(st["tag"], st["s"]) for st in r.stations]
        s = np.array([p[1] for p in pts])
        arr = np.array([first_time(r.t, r.devc(f"VIS_{tag}"), VIS_ARRIVAL) for tag, _ in pts])
        lim = np.array([first_time(r.t, r.devc(f"VIS_{tag}"), VIS_LIMIT) for tag, _ in pts])
        speed = {}
        for key, y in (("smoke_front", arr), ("vis_limit_front", lim)):
            c = (s > 0) & np.isfinite(y)
            if c.sum() >= 3:
                speed[key] = float(1.0 / np.polyfit(s[c], y[c], 1)[0])
        kw = dict(color=r.color, marker="o", ms=5)
        axs[0].plot(s, arr, label=r.label + (f"  ({speed['smoke_front']:.2f} m/s)"
                                             if "smoke_front" in speed else ""), **kw)
        axs[1].plot(s, lim, label=r.label + (f"  ({speed['vis_limit_front']:.2f} m/s)"
                                             if "vis_limit_front" in speed else ""), **kw)
        res[r.name] = {tag: {"s_m": float(sp), "smoke_arrival_s": float(a),
                             "vis_below_limit_s": float(b)}
                       for (tag, sp), a, b in zip(pts, arr, lim)}
        res[r.name]["speed_m_s"] = speed
    for ax in axs:
        _turn_marks(ax, corridors)
        ax.axvline(0, color=plots.GRAY, lw=1)
    axs[0].set(ylabel="time (s)", title="Smoke arrives at eye height (visibility < 30 m)")
    axs[1].set(ylabel="time (s)", xlabel="distance from the room's opening along the "
               "centerline (m)", title=f"Visibility at eye height falls below {VIS_LIMIT} m")
    for ax in axs:
        ax.legend(frameon=False, fontsize=10, title="speed: linear fit over the corridor",
                  title_fontsize=10)
    fig.suptitle("Arrival along the corridor (dotted: turns; point at -0.5 m: in front of the "
                 "opening, inside the room)", fontsize=13)
    _save(fig, out, "cmp_arrival")
    return res


def cmp_soot_flux(runs, out):
    corridors = [r for r in runs if r.centerline is not None]
    fig, axs = plt.subplots(2, 1, sharex=True, figsize=(10, 8.5), layout="constrained")
    res = {}
    for r in runs:
        g = r.generation_mean()
        pts = [(DOOR, 0.0, 1.0)] + [(x["tag"], x["s"], x["sign"]) for x in r.stations]
        s = np.array([p[1] for p in pts])
        net = np.array([sg * r.mean(f"SOOT_{tag}") for tag, _, sg in pts]) / g
        fwd = np.array([r.mean(f"SOOTP_{tag}") if sg > 0 else -r.mean(f"SOOTN_{tag}")
                        for tag, _, sg in pts]) / g
        back = np.array([-r.mean(f"SOOTN_{tag}") if sg > 0 else r.mean(f"SOOTP_{tag}")
                         for tag, _, sg in pts]) / g
        kw = dict(color=r.color, marker="o", ms=5)
        axs[0].plot(s, net, label=r.label, **kw)
        axs[1].plot(s, fwd, **kw)
        axs[1].plot(s, back, ls="--", **kw)
        res[r.name] = {tag: {"s_m": float(sp), "net": float(n), "forward": float(f),
                             "backward": float(b)}
                       for (tag, sp, _), n, f, b in zip(pts, net, fwd, back)}
    for ax in axs:
        _turn_marks(ax, corridors)
        ax.axhline(1.0, color=plots.GRAY, ls="--", lw=1)
    t0, t1 = runs[0].t_avg
    axs[0].set(ylabel="net soot flow / generated", ylim=(0, 1.3),
               title="Net soot flow toward the exit through each cross-section")
    axs[1].set(xlabel="distance along the centerline (m)", ylabel="soot flow / generated",
               title="Split: toward the exit (solid) and back toward the room (dashed)")
    axs[0].legend(frameon=False, fontsize=10)
    fig.suptitle(f"Soot flow along the corridor / soot generated, means over {t0:g}-{t1:g} s\n"
                 "(point at 0: the room's opening; dotted: turns)", fontsize=13)
    _save(fig, out, "cmp_soot_flux")
    return res


def cmp_layer_height(runs, out):
    corridors = [r for r in runs if r.centerline is not None]
    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    for r in runs:
        pts = ([(r.near_layer_tag, -1.0)] if r.near_layer_tag else []) + \
              [(x["tag"], x["s"]) for x in r.stations if f"LH_{x['tag']}" in r.devc_nl]
        ax.plot([p[1] for p in pts], [r.mean(f"LH_{tag}") for tag, _ in pts],
                color=r.color, marker="o", ms=5, label=r.label)
    _turn_marks(ax, corridors)
    ax.axhline(EYE, color=plots.GRAY, ls="--", lw=1)
    t0, t1 = runs[0].t_avg
    room = (f"\n(point at -1 m: in the room, {runs[0].point_label(runs[0].near_layer_tag)})"
            if runs[0].near_layer_tag else "")
    ax.set(xlabel="distance along the centerline (m)" + room,
           ylabel="layer height (m)", ylim=(0, 2.6),
           title=f"Smoke layer height along the corridor, mean over {t0:g}-{t1:g} s "
                 "(dashed: eye height)")
    ax.legend(frameon=False, fontsize=10)
    _save(fig, out, "cmp_layer_height")


def cmp_room(runs, out):
    rows = []
    for r in runs:
        g = r.generation_mean()
        rows.append({
            "back_into_room": -r.mean(f"SOOTN_{DOOR}") / g,
            "room_soot_kg": r.mean(ROOM_MASS),
            "room_vis_m": float(np.mean([r.mean(f"VIS_{t}") for t in r.room_tags])),
            "gas_out_kg_s": r.mean(f"MP_{DOOR}"),
        })
    n = len(runs[0].room_tags)
    panels = [("back_into_room", "soot back into the room\n/ soot generated"),
              ("room_soot_kg", "soot in the room\n(kg)"),
              ("room_vis_m", f"visibility in the room,\nmean of {n} points at {EYE} m (m)"),
              ("gas_out_kg_s", "gas out of the opening\n(kg/s)")]
    fig, axd = plt.subplot_mosaic([["a", "b", "c", "d"], ["e", "e", "e", "e"]],
                                  figsize=(14, 8.5), layout="constrained")
    x = np.arange(len(runs))
    for key_ax, (key, title) in zip("abcd", panels):
        ax = axd[key_ax]
        ax.bar(x, [row[key] for row in rows], color=[r.color for r in runs], width=0.6)
        ax.set_xticks(x, [r.label for r in runs])
        ax.set_title(title, fontsize=12)
        ax.grid(axis="x", visible=False)
    ax = axd["e"]
    for r in runs:
        g = smooth(r.t, r.generation())
        ok = g > 0.05 * g.max()
        ax.plot(r.t, ratio(-smooth(r.t, r.devc(f"SOOTN_{DOOR}")), g, ok), color=r.color,
                label=r.label)
    ax.set(xlabel="Time (s)", ylabel="soot back in / generated", ylim=(0, None),
           xlim=(0, runs[0].t[-1]),
           title="Soot coming back into the room through its opening, over time")
    ax.legend(frameon=False, fontsize=10)
    t0, t1 = runs[0].t_avg
    fig.suptitle(f"The fire room in each case (bars: means over {t0:g}-{t1:g} s)", fontsize=14)
    _save(fig, out, "cmp_room")
    return {r.name: row for r, row in zip(runs, rows)}


# --------------------------------------------------------------------------- entry point

def default_out_dir(case_dirs) -> Path:
    """<common parent of the case directories>/compare."""
    parents = [str(Path(d).resolve().parent) for d in case_dirs]
    return Path(os.path.commonpath(parents)) / "compare"


def compare(case_dirs, names=None, t_avg=None, out_dir=None) -> dict:
    """Make the comparison figures and summary for the runs in case_dirs; returns the summary.

    names: labels in the figures (default: &HEAD TITLE). t_avg: averaging window [s] for all
    runs (default: the second half of the first run). out_dir: default <parent>/compare.
    """
    if names is not None and len(names) != len(case_dirs):
        raise ValueError(f"{len(names)} names for {len(case_dirs)} cases")
    if len(case_dirs) > len(plots.CATEGORICAL):
        raise ValueError(f"at most {len(plots.CATEGORICAL)} cases can be compared")
    if t_avg is None:
        t_avg = CaseData(load_config(case_dirs[0])).t_avg
    t_avg = tuple(float(v) for v in t_avg)
    runs = []
    for k, d in enumerate(case_dirs):
        label = names[k] if names else load_config(d).name
        runs.append(Run(d, label, t_avg, plots.CATEGORICAL[k]))
    out = Path(out_dir).resolve() if out_dir else default_out_dir(case_dirs)
    out.mkdir(parents=True, exist_ok=True)

    plots.use_style()
    with plt.rc_context(STYLE):
        summary = {"t_avg_s": list(t_avg), "cases": [r.name for r in runs],
                   "names": {r.name: r.label for r in runs},
                   "centerline": {r.name: {"turns_m": turns(r.centerline)[0],
                                           "length_m": turns(r.centerline)[1],
                                           "stations": r.stations}
                                  for r in runs if r.centerline is not None},
                   "rooms": {}}
        for r in runs:
            if r.centerline is not None:
                continue
            res = {"budget": room_soot_budget(r, out)}
            if r.layer_tags:
                res["layer_visibility"] = room_layer_visibility(r, out)
                res["mixed_estimate"] = room_mixed_estimate(r, out)
            room_extinction_profile(r, out)
            room_doorway_time(r, out)
            summary["rooms"][r.name] = res
        summary["arrival"] = cmp_arrival(runs, out)
        summary["soot_flux"] = cmp_soot_flux(runs, out)
        cmp_layer_height(runs, out)
        summary["room"] = cmp_room(runs, out)
    with open(out / "compare_summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  wrote {out / 'compare_summary.json'}")
    return summary
