"""Run-level outputs: the quick-look figures (one per DEVC quantity and per slice plane) and
the numeric summary."""

import re
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np

import fds_analysis
from fds_analysis import plots
from fds_analysis.case import CaseData
from fds_analysis.defaults import color_limits, devc_reference_lines, is_visibility

FIG_WIDTH = 9.0     # time-series figures
PANEL_HEIGHT = 2.6  # one DEVC panel (at most 8 series)
HRR_HEIGHT = 1.4    # the HRR panel on top of every time-series figure, for reference
SLICE_WIDTH = 4.4   # one compact slice
WIDE = 3.0          # a slice wider than WIDE x its height is stacked vertically, full width


def _extent(slc) -> tuple[float, float]:
    a, b = slc.axes
    return float(np.ptp(slc.coords[a])), float(np.ptp(slc.coords[b]))


def _slug(text: str) -> str:
    """File-name part from a quantity: 'TOTAL MASS FLUX Y (SOOT)' -> 'total_mass_flux_y_soot'."""
    return re.sub(r"[^0-9a-z.]+", "_", text.lower()).strip("_")


def _label(data: CaseData) -> str:
    cfg = data.config
    return cfg.name if cfg.name == cfg.chid else f"{cfg.name} ({cfg.chid})"


def _devc_groups(data: CaseData) -> dict[str, list[str]]:
    """DEVC columns grouped by QUANTITY (from the .fds; by unit if there is no .fds)."""
    devc, quantities = data.devc, data.devc_quantities
    groups: dict[str, list[str]] = {}
    for col in devc.columns[1:]:
        key = quantities.get(col) or f"({devc.units[col]})"
        groups.setdefault(key, []).append(col)
    return groups


def timeseries_figures(data: CaseData) -> list[tuple[str, plt.Figure]]:
    """One figure per DEVC quantity, (file-name part, figure).

    HRR is drawn small on top of each, sharing the time axis; the series are split into panels
    of at most 8 (fixed color order). With no DEVC, only the HRR figure is made.
    """
    nominal = data.fds.nominal_hrr() if data.fds else None
    plots.use_style()
    out = []
    groups = _devc_groups(data) if data.devc else {}
    if not groups:
        fig, ax = plt.subplots(figsize=(FIG_WIDTH, 3.2), layout="constrained")
        plots.hrr_panel(ax, data.hrr, nominal=nominal)
        fig.suptitle(f"{_label(data)}: heat release rate", fontsize=11)
        return [("hrr", fig)]
    n = len(plots.CATEGORICAL)
    for quantity, cols in groups.items():
        chunks = [cols[k:k + n] for k in range(0, len(cols), n)]
        heights = [HRR_HEIGHT] + [PANEL_HEIGHT] * len(chunks)
        fig, axs = plt.subplots(len(heights), 1, sharex=True, height_ratios=heights,
                                figsize=(FIG_WIDTH, sum(heights) + 0.6), layout="constrained")
        plots.hrr_panel(axs[0], data.hrr, nominal=nominal)
        for k, (ax, chunk) in enumerate(zip(axs[1:], chunks)):
            title = chunk[0] if len(cols) == 1 else (
                f"{chunk[0]} ... {chunk[-1]}" if len(chunks) > 1 else "")
            plots.devc_panel(ax, data.devc, chunk, title=title, legend="outside",
                             reference_lines=devc_reference_lines(quantity))
        for ax in axs[:-1]:
            ax.set_xlabel("")
        fig.suptitle(f"{_label(data)}: {quantity}", fontsize=11)
        out.append((_slug(quantity), fig))
    return out


def slice_figures(data: CaseData) -> list[tuple[str, plt.Figure]]:
    """One figure per slice plane: the time mean of every quantity on it, (file-name part, figure).

    Compact planes put the quantities side by side; long thin planes (e.g. along a corridor)
    are stacked vertically at full width.
    """
    t_avg = data.t_avg
    planes: dict[tuple[str, float], list[dict]] = {}
    for s in data.planar_slices():
        planes.setdefault((s["axis"], s["value"]), []).append(s)
    plots.use_style()
    out = []
    for (axis, value), specs in planes.items():
        loaded = [(s, data.slice(s["quantity"], s["axis"], s["value"])) for s in specs]
        w, h = _extent(loaded[0][1])
        wide = w > WIDE * h
        if wide:
            width = 11.0
            row = max(2.0, 0.9 * width * h / w + 1.6)
            fig, axs = plt.subplots(len(loaded), 1, figsize=(width, row * len(loaded) + 0.4),
                                    layout="constrained", squeeze=False)
        else:
            height = min(5.5, max(2.5, 0.8 * SLICE_WIDTH * h / w + 1.4))
            fig, axs = plt.subplots(1, len(loaded), figsize=(SLICE_WIDTH * len(loaded), height + 0.4),
                                    layout="constrained", squeeze=False)
        for ax, (s, slc) in zip(axs.flat, loaded):
            vmin, vmax = color_limits(slc.quantity, slc.time_mean(*t_avg), data.fds)
            plots.slice_map(ax, slc, t_avg, vectors=s["vector"],
                            reverse=is_visibility(slc.quantity), fds=data.fds,
                            vmin=vmin, vmax=vmax, title=slc.quantity,
                            cbar_location="bottom" if wide else "right")
        fig.suptitle(f"{_label(data)}: {axis} = {value:g} m, "
                     f"mean {t_avg[0]:.0f}-{t_avg[1]:.0f} s", fontsize=11)
        out.append((f"slice_{axis}{value:g}", fig))
    return out


def quicklook_figures(data: CaseData) -> list[tuple[str, plt.Figure]]:
    """Time series per DEVC quantity, then time-mean maps per slice plane."""
    return timeseries_figures(data) + slice_figures(data)


def summary(data: CaseData) -> dict:
    """Run metadata and window means of HRR, the energy budget and every DEVC."""
    cfg = data.config
    t0, t1 = data.t_avg
    hrr = data.hrr
    out = {
        "name": cfg.name,
        "chid": cfg.chid,
        "case_dir": str(cfg.case_dir),
        "generated": datetime.now().isoformat(timespec="seconds"),
        "fds_analysis_version": fds_analysis.__version__,
        "t_end_s": data.t_end,
        "t_avg_s": [t0, t1],
        "hrr_kW": {
            "nominal_from_fds": data.fds.nominal_hrr() if data.fds else None,
            "mean": hrr.window_mean("HRR", t0, t1),
        },
        "energy_budget_kW": {c: hrr.window_mean(c, t0, t1)
                             for c in ("Q_RADI", "Q_CONV", "Q_COND", "Q_TOTAL", "Q_ENTH")
                             if c in hrr},
    }
    if data.devc:
        out["devc_mean"] = {c: {"value": data.devc.window_mean(c, t0, t1),
                                "unit": data.devc.units[c],
                                "quantity": data.devc_quantities.get(c)}
                            for c in data.devc.columns[1:]}
    return out
