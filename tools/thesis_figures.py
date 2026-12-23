"""Figures for the thesis question: smoke transport and visibility, and what depends on geometry.

Part 1 (box_*): the base case (case00_box) in detail; how the soot produced by the fire is
stored in the room or leaves it, and how that sets the visibility at eye height.
Part 2 (cmp_*): the corridor cases against each other (case00_box ... case03_ushape; the stairs
are on hold), along the corridor centerline.

Everything comes from the runs in cases/ and from the case definitions in tools/gen_cases.py
(station positions and the corridor centerline `path`), which generated those runs. Physical
constants are read from each .fds (SOOT_YIELD, MASS_EXTINCTION_COEFFICIENT, VISIBILITY_FACTOR,
the room volume from the SOOTMASS_room integral). Figures and a JSON of the key numbers go to
cases/thesis_figures/.

Usage (from fds_work/):  .venv/bin/python tools/thesis_figures.py [--t-avg 250 300]
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from fds_analysis import plots
from fds_analysis.analyses.doorway import neutral_plane
from fds_analysis.case import CaseData
from fds_analysis.config import load_config

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_cases import CASES  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CASE_NAMES = ["case00_box", "case01_straight", "case02_lshape", "case03_ushape"]
LABEL = {"case00_box": "box", "case01_straight": "straight", "case02_lshape": "L-shape",
         "case03_ushape": "U-shape"}
COLOR = dict(zip(CASE_NAMES, plots.CATEGORICAL))      # fixed per case in every figure
EYE = 1.7            # eye height [m] of the visibility points
VIS_LIMIT = 1.5      # visibility threshold [m]
VIS_ARRIVAL = 29.9   # FDS caps visibility at 30 m: below this, smoke has arrived
SMOOTH_S = 10.0      # moving-average window [s] for time derivatives and flows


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


def fds_param(fds, group, key, default):
    nl = fds.all(group)
    v = nl[0].get(key) if nl else None
    return float(v) if v is not None else default


class Run:
    """One run: its data and the constants it was computed with."""

    def __init__(self, name, t_avg):
        self.name = name
        self.data = CaseData(load_config(ROOT / "cases" / name, t_avg=t_avg))
        self.t_avg = self.data.t_avg
        fds = self.data.fds
        self.soot_yield = fds_param(fds, "REAC", "SOOT_YIELD", 0.0)
        self.km = fds_param(fds, "MISC", "MASS_EXTINCTION_COEFFICIENT", 8700.0)
        self.vis_factor = fds_param(fds, "MISC", "VISIBILITY_FACTOR", 3.0)
        room = next(d for d in fds.all("DEVC") if d.get("ID") == "SOOTMASS_room").get("XB")
        self.room_xb = room
        self.room_area = (room[1] - room[0]) * (room[3] - room[2])
        self.room_height = room[5] - room[4]
        self.t = self.data.devc["Time"]
        devcs = {d.get("ID"): d for d in fds.all("DEVC") if d.get("ID")}
        self.devc_nl = devcs
        self.door_xb = devcs["SOOT_door"].get("XB")   # cross-section in the room's opening
        self.fire_xb = next(v.get("XB") for v in fds.all("VENT") if v.get("SURF_ID") == "FIRE")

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
        return self.soot_yield * np.interp(self.t, h["Time"], h["MLR_PROPANE"])

    def generation_mean(self):
        g = self.generation()
        m = (self.t >= self.t_avg[0]) & (self.t <= self.t_avg[1])
        return float(g[m].mean())


def stations(name):
    """Corridor stations: tag, label d, centerline distance s [m], walking sign of the axis."""
    c = CASES[name]
    path = np.array(c.get("path", []), dtype=float)
    out = []
    for st in c.get("stations", []):
        d, x, y, axis = st[:4]
        best = None
        cum = 0.0
        for p0, p1 in zip(path[:-1], path[1:]):
            seg = p1 - p0
            length = float(np.hypot(*seg))
            u = float(np.clip(np.dot([x, y] - p0, seg) / length**2, 0, 1))
            dist = float(np.hypot(*(p0 + u * seg - [x, y])))
            if best is None or dist < best[0]:
                comp = seg[0] if axis == "X" else seg[1]
                best = (dist, cum + u * length, 1.0 if comp > 0 else -1.0)
            cum += length
        out.append({"tag": f"d{d:04.1f}", "d": d, "s": best[1], "sign": best[2]})
    return out


def turns(name):
    """Centerline distance [m] of each turn, and the total centerline length."""
    path = np.array(CASES[name].get("path", []), dtype=float)
    if len(path) < 2:
        return [], 0.0
    lengths = np.hypot(*np.diff(path, axis=0).T)
    cum = np.cumsum(lengths)
    return list(cum[:-1]), float(cum[-1])


def save(fig, out, name):
    fig.savefig(out / f"{name}.png", dpi=130)
    plt.close(fig)
    print(f"  wrote {out / name}.png")


def mark_window(ax, t_avg):
    ax.axvspan(*t_avg, color="#e6e6e6", zorder=0, lw=0)


# --------------------------------------------------------------------------- part 1: the box

def box_soot_budget(r, out):
    t = r.t
    g = r.generation()
    m = r.devc("SOOTMASS_room")
    dmdt = np.gradient(smooth(t, m), t)
    f = smooth(t, r.devc("SOOT_door"))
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
    fig.suptitle(f"{LABEL[r.name]}: where the soot goes", fontsize=14)
    save(fig, out, "box_soot_budget")
    w = (t >= r.t_avg[0]) & (t <= r.t_avg[1])
    return {"generated_g_s": float(g[w].mean() * 1e3), "out_g_s": float(f[w].mean() * 1e3),
            "stored_g_s": float(dmdt[w].mean() * 1e3),
            "closure": float(((f + dmdt)[w].mean()) / g[w].mean())}


def draw_room_plan(ax, r, tags, colors):
    """Plan view of the fire room: walls, fire, opening and the points `tags`."""
    from matplotlib.patches import Rectangle
    x0, x1, y0, y1 = r.room_xb[:4]
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec=plots.TEXT, lw=1.5))
    f = r.fire_xb
    ax.add_patch(Rectangle((f[0], f[2]), f[1] - f[0], f[3] - f[2], color="#d0d0d0", lw=0))
    ax.text(0.5 * (f[0] + f[1]), 0.5 * (f[2] + f[3]), "fire", ha="center", va="center")
    d = r.door_xb
    ax.plot([d[0] - 0.05, d[1] + 0.05], [y1, y1], color="white", lw=4, solid_capstyle="butt")
    ax.text(0.5 * (d[0] + d[1]), y1 + 0.15, "opening", ha="center", va="bottom")
    for tag, c in zip(tags, colors):
        x, y = r.point_xy(tag)
        ax.plot(x, y, "o", ms=9, color=c, mec="white", mew=1.5)
    ax.set(xlim=(x0 - 0.3, x1 + 0.3), ylim=(y0 - 0.3, y1 + 0.9), aspect="equal",
           xlabel="x (m)", ylabel="y (m)", title="Points at 1.7 m")
    ax.grid(False)


def box_layer_visibility(r, out):
    t = r.t
    tags = ["R1", "R4", "R2", "R3", "RD"]
    colors = dict(zip(tags, plots.CATEGORICAL))
    fig, axd = plt.subplot_mosaic([["lh", "plan"], ["vis", "plan"]], figsize=(13, 7.5),
                                  width_ratios=[2.6, 1], layout="constrained")
    axs = [axd["lh"], axd["vis"]]
    axs[0].sharex(axs[1])
    res = {}
    for tag in ["R1", "R4"]:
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
    axs[1].set(xlabel="Time (s)", ylabel="visibility at 1.7 m (m)",
               title="Visibility at eye height", xlim=(0, t[-1]))
    axs[1].legend(frameon=False, fontsize=11, loc="upper right")
    draw_room_plan(axd["plan"], r, tags, [colors[t_] for t_ in tags])
    for tag in ["R1", "R4"]:
        for ax in axs:
            for key in (f"layer_below_eye_s_{tag}", f"vis_below_limit_s_{tag}"):
                ax.axvline(res[key], color=colors[tag], lw=0.8,
                           ls=":" if key.startswith("layer") else "-.")
    fig.suptitle(f"{LABEL[r.name]}: layer descent and visibility\n"
                 "(vertical lines, dotted: layer reaches 1.7 m; dash-dot: visibility < 1.5 m)",
                 fontsize=13)
    save(fig, out, "box_layer_visibility")
    return res


def _slice_spec(data, word, axis, value):
    return next(s for s in data.planar_slices()
                if word in s["quantity"] and s["axis"] == axis and abs(s["value"] - value) < 1e-6)


def box_extinction_profile(r, out):
    s = _slice_spec(r.data, "EXTINCTION", "x", 2.5)
    slc = r.data.slice(s["quantity"], "x", 2.5)
    y, z = slc.coords["y"], slc.coords["z"]
    k_limit = r.vis_factor / VIS_LIMIT          # extinction at the visibility threshold
    cols = [(1.0, "y = 1.0 m (back of the room)"), (4.0, "y = 4.0 m (near the opening)")]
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
    fig.suptitle(f"{LABEL[r.name]}: extinction coefficient over height and time at x = 2.5 m "
                 f"(white: visibility = {VIS_LIMIT} m, {SMOOTH_S:g} s average; orange: eye height)", fontsize=13)
    save(fig, out, "box_extinction_profile")


def box_mixed_estimate(r, out):
    t = r.t
    m = r.devc("SOOTMASS_room")
    vol = r.room_area * r.room_height
    k_room = r.km * m / vol
    lh = 0.5 * (smooth(t, r.devc("LH_R1")) + smooth(t, r.devc("LH_R4")))
    upper = np.clip(r.room_height - lh, 0.1, None) * r.room_area
    k_upper = r.km * m / upper
    ext = np.mean([r.devc(f"EXT_{tag}") for tag in ("R1", "R2", "R3", "R4")], axis=0)
    fig, axd = plt.subplot_mosaic([["k", "plan"], ["ratio", "plan"]], figsize=(13, 7.5),
                                  width_ratios=[2.6, 1], layout="constrained")
    axs = [axd["k"], axd["ratio"]]
    axs[0].sharex(axs[1])
    draw_room_plan(axd["plan"], r, ["R1", "R2", "R3", "R4"], [plots.TEXT] * 4)
    axs[0].plot(t, smooth(t, ext), color=plots.TEXT,
                label="FDS, mean of the 4 points at 1.7 m (black, right)")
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
    fig.suptitle(f"{LABEL[r.name]}: how much of the visibility the soot mass alone explains",
                 fontsize=13)
    save(fig, out, "box_mixed_estimate")
    w = (t >= r.t_avg[0]) & (t <= r.t_avg[1])
    return {"ext_eye_mean": float(ext[w].mean()), "k_room_mixed": float(k_room[w].mean()),
            "k_upper_layer": float(k_upper[w].mean())}


def box_doorway_time(r, out):
    s = _slice_spec(r.data, "TEMPERATURE", "x", 2.5)
    slc = r.data.slice(s["quantity"], "x", 2.5)
    y, z = slc.coords["y"], slc.coords["z"]
    door = next(v for v in r.data.fds.all("VENT") if v.get("SURF_ID") == "OPEN").get("XB")
    j = int(np.nonzero(y < door[2] - 1e-6)[0][-1])        # last node inside the room
    zn = np.array([neutral_plane(z, slc.vector["v"][k, j, :]) or np.nan
                   for k in range(len(slc.times))])
    t = r.t
    fig, axs = plt.subplots(3, 1, sharex=True, figsize=(10, 9), layout="constrained")
    axs[0].plot(slc.times, zn, color=plots.TEXT)
    axs[0].set(ylabel="height (m)", ylim=(0, 2.6),
               title=f"Neutral plane at the opening (y = {y[j]:.2f} m, x = 2.5 m)")
    axs[1].plot(t, smooth(t, r.devc("MP_door")), color=plots.CATEGORICAL[0], label="out")
    axs[1].plot(t, -smooth(t, r.devc("MN_door")), color=plots.CATEGORICAL[1], label="in")
    axs[1].set(ylabel="gas (kg/s)", title="Gas flow through the opening")
    axs[1].legend(frameon=False, fontsize=10)
    axs[2].plot(t, smooth(t, r.devc("SOOTP_door")) * 1e3, color=plots.CATEGORICAL[0],
                label="out")
    axs[2].plot(t, -smooth(t, r.devc("SOOTN_door")) * 1e3, color=plots.CATEGORICAL[1],
                label="in (back into the room)")
    axs[2].set(xlabel="Time (s)", ylabel="soot (g/s)", xlim=(0, t[-1]),
               title="Soot flow through the opening")
    axs[2].legend(frameon=False, fontsize=10)
    fig.suptitle(f"{LABEL[r.name]}: the opening over time", fontsize=14)
    save(fig, out, "box_doorway_time")


# --------------------------------------------------------------------------- part 2: compare

def _turn_marks(ax, names):
    for name in names:
        for s in turns(name)[0]:
            ax.axvline(s, color=COLOR[name], lw=0.8, ls=":")


def cmp_arrival(runs, out):
    corridors = [n for n in CASE_NAMES if CASES[n].get("path")]
    fig, axs = plt.subplots(2, 1, sharex=True, figsize=(10, 8.5), layout="constrained")
    res = {}
    for name in CASE_NAMES:
        r = runs[name]
        pts = [("RD", -0.5)] + [(st["tag"], st["s"]) for st in stations(name)]
        s = np.array([p[1] for p in pts])
        arr = np.array([first_time(r.t, r.devc(f"VIS_{tag}"), VIS_ARRIVAL) for tag, _ in pts])
        lim = np.array([first_time(r.t, r.devc(f"VIS_{tag}"), VIS_LIMIT) for tag, _ in pts])
        label = LABEL[name]
        speed = {}
        for key, y in (("smoke_front", arr), ("vis_limit_front", lim)):
            c = (s > 0) & np.isfinite(y)
            if c.sum() >= 3:
                speed[key] = float(1.0 / np.polyfit(s[c], y[c], 1)[0])
        kw = dict(color=COLOR[name], marker="o", ms=5)
        axs[0].plot(s, arr, label=label + (f"  ({speed['smoke_front']:.2f} m/s)"
                                           if "smoke_front" in speed else ""), **kw)
        axs[1].plot(s, lim, label=label + (f"  ({speed['vis_limit_front']:.2f} m/s)"
                                           if "vis_limit_front" in speed else ""), **kw)
        res[name] = {tag: {"s_m": float(sp), "smoke_arrival_s": float(a),
                           "vis_below_limit_s": float(b)}
                     for (tag, sp), a, b in zip(pts, arr, lim)}
        res[name]["speed_m_s"] = speed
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
    save(fig, out, "cmp_arrival")
    return res


def cmp_soot_flux(runs, out):
    corridors = [n for n in CASE_NAMES if CASES[n].get("path")]
    fig, axs = plt.subplots(2, 1, sharex=True, figsize=(10, 8.5), layout="constrained")
    res = {}
    for name in CASE_NAMES:
        r = runs[name]
        g = r.generation_mean()
        pts = [("door", 0.0, 1.0)] + [(x["tag"], x["s"], x["sign"]) for x in stations(name)]
        s = np.array([p[1] for p in pts])
        net = np.array([sg * r.mean(f"SOOT_{tag}") for tag, _, sg in pts]) / g
        fwd = np.array([r.mean(f"SOOTP_{tag}") if sg > 0 else -r.mean(f"SOOTN_{tag}")
                        for tag, _, sg in pts]) / g
        back = np.array([-r.mean(f"SOOTN_{tag}") if sg > 0 else r.mean(f"SOOTP_{tag}")
                         for tag, _, sg in pts]) / g
        kw = dict(color=COLOR[name], marker="o", ms=5)
        axs[0].plot(s, net, label=LABEL[name], **kw)
        axs[1].plot(s, fwd, **kw)
        axs[1].plot(s, back, ls="--", **kw)
        res[name] = {tag: {"s_m": float(sp), "net": float(n), "forward": float(f),
                           "backward": float(b)}
                     for (tag, sp, _), n, f, b in zip(pts, net, fwd, back)}
    for ax in axs:
        _turn_marks(ax, corridors)
        ax.axhline(1.0, color=plots.GRAY, ls="--", lw=1)
    t0, t1 = runs[CASE_NAMES[0]].t_avg
    axs[0].set(ylabel="net soot flow / generated", ylim=(0, 1.3),
               title="Net soot flow toward the exit through each cross-section")
    axs[1].set(xlabel="distance along the centerline (m)", ylabel="soot flow / generated",
               title="Split: toward the exit (solid) and back toward the room (dashed)")
    axs[0].legend(frameon=False, fontsize=10)
    fig.suptitle(f"Soot flow along the corridor / soot generated, means over {t0:g}-{t1:g} s\n"
                 "(point at 0: the room's opening; dotted: turns)", fontsize=13)
    save(fig, out, "cmp_soot_flux")
    return res


def cmp_layer_height(runs, out):
    corridors = [n for n in CASE_NAMES if CASES[n].get("path")]
    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    for name in CASE_NAMES:
        r = runs[name]
        pts = [("R4", -1.0)] + [(x["tag"], x["s"]) for x in stations(name)]
        ax.plot([p[1] for p in pts], [r.mean(f"LH_{tag}") for tag, _ in pts],
                color=COLOR[name], marker="o", ms=5, label=LABEL[name])
    _turn_marks(ax, corridors)
    ax.axhline(EYE, color=plots.GRAY, ls="--", lw=1)
    t0, t1 = runs[CASE_NAMES[0]].t_avg
    ax.set(xlabel="distance along the centerline (m)\n(point at -1 m: in the room, "
           f"{runs[CASE_NAMES[0]].point_label('R4')})",
           ylabel="layer height (m)", ylim=(0, 2.6),
           title=f"Smoke layer height along the corridor, mean over {t0:g}-{t1:g} s "
                 "(dashed: eye height)")
    ax.legend(frameon=False, fontsize=10)
    save(fig, out, "cmp_layer_height")


def cmp_room(runs, out):
    names = CASE_NAMES
    rows = []
    for name in names:
        r = runs[name]
        g = r.generation_mean()
        rows.append({
            "back_into_room": -r.mean("SOOTN_door") / g,
            "room_soot_kg": r.mean("SOOTMASS_room"),
            "room_vis_m": float(np.mean([r.mean(f"VIS_{t}") for t in ("R1", "R2", "R3", "R4")])),
            "gas_out_kg_s": r.mean("MP_door"),
        })
    panels = [("back_into_room", "soot back into the room\n/ soot generated"),
              ("room_soot_kg", "soot in the room\n(kg)"),
              ("room_vis_m", "visibility in the room,\nmean of 4 points at 1.7 m (m)"),
              ("gas_out_kg_s", "gas out of the opening\n(kg/s)")]
    fig, axd = plt.subplot_mosaic([["a", "b", "c", "d"], ["e", "e", "e", "e"]],
                                  figsize=(14, 8.5), layout="constrained")
    x = np.arange(len(names))
    for key_ax, (key, title) in zip("abcd", panels):
        ax = axd[key_ax]
        ax.bar(x, [row[key] for row in rows], color=[COLOR[n] for n in names], width=0.6)
        ax.set_xticks(x, [LABEL[n] for n in names])
        ax.set_title(title, fontsize=12)
        ax.grid(axis="x", visible=False)
    ax = axd["e"]
    for name in names:
        r = runs[name]
        g = smooth(r.t, r.generation())
        ok = g > 0.05 * g.max()
        ax.plot(r.t, ratio(-smooth(r.t, r.devc("SOOTN_door")), g, ok), color=COLOR[name],
                label=LABEL[name])
    ax.set(xlabel="Time (s)", ylabel="soot back in / generated", ylim=(0, None),
           xlim=(0, runs[names[0]].t[-1]),
           title="Soot coming back into the room through its opening, over time")
    ax.legend(frameon=False, fontsize=10)
    t0, t1 = runs[names[0]].t_avg
    fig.suptitle(f"The fire room in each case (bars: means over {t0:g}-{t1:g} s)", fontsize=14)
    save(fig, out, "cmp_room")
    return {n: row for n, row in zip(names, rows)}


# --------------------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--t-avg", nargs=2, type=float, default=[250.0, 300.0], metavar=("T0", "T1"),
                   help="averaging window [s] (default 250 300)")
    args = p.parse_args()
    out = ROOT / "cases" / "thesis_figures"
    out.mkdir(exist_ok=True)
    plots.use_style()
    plt.rcParams.update({"font.size": 12, "axes.titlesize": 12, "legend.fontsize": 10,
                         "xtick.labelsize": 11, "ytick.labelsize": 11, "axes.labelsize": 12})
    runs = {n: Run(n, tuple(args.t_avg)) for n in CASE_NAMES}

    summary = {"t_avg_s": args.t_avg, "cases": CASE_NAMES,
               "centerline": {n: {"turns_m": turns(n)[0], "length_m": turns(n)[1],
                                  "stations": stations(n)}
                              for n in CASE_NAMES if CASES[n].get("path")}}
    box = runs["case00_box"]
    summary["box"] = {"budget": box_soot_budget(box, out),
                      "layer_visibility": box_layer_visibility(box, out),
                      "mixed_estimate": box_mixed_estimate(box, out)}
    box_extinction_profile(box, out)
    box_doorway_time(box, out)
    summary["arrival"] = cmp_arrival(runs, out)
    summary["soot_flux"] = cmp_soot_flux(runs, out)
    cmp_layer_height(runs, out)
    summary["room"] = cmp_room(runs, out)
    with open(out / "thesis_summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  wrote {out / 'thesis_summary.json'}")


if __name__ == "__main__":
    main()
