"""Time-series panels: heat release rate and DEVC columns."""

from fds_analysis.io import FdsCsv
from fds_analysis.plots.style import CATEGORICAL, GRAY, TEXT2


def _note(ax, text, y):
    ax.text(0.98, y, text, transform=ax.transAxes, ha="right", va="top", color=TEXT2,
            fontsize=8, bbox=dict(fc="white", ec="none", pad=1))


def hrr_panel(ax, hrr: FdsCsv, nominal: float | None = None, title: str = "Heat release rate"):
    ax.plot(hrr["Time"], hrr["HRR"], color=CATEGORICAL[0])
    if nominal:
        ax.axhline(nominal, color=GRAY, ls="--", lw=1)
        _note(ax, f"dashed: {nominal:.0f} kW from .fds", 0.98)
    top = max(float(hrr["HRR"].max()), nominal or 0.0) * 1.15
    ax.set(xlabel="Time (s)", ylabel="HRR (kW)", title=title,
           xlim=(0, hrr["Time"][-1]), ylim=(0, top))


def devc_panel(ax, devc: FdsCsv, columns: list[str], title: str,
               reference_lines: list[tuple[float, str]] = (), legend: str = "inside"):
    """DEVC columns of one quantity (at most 8 series, fixed color order), named by their ID.

    legend="outside" puts the legend right of the axes, clear of the data.
    """
    if len(columns) > len(CATEGORICAL):
        raise ValueError(f"at most {len(CATEGORICAL)} series per panel, got {len(columns)}")
    for col, color in zip(columns, CATEGORICAL):
        ax.plot(devc["Time"], devc[col], color=color, label=col)
    if len(columns) >= 2:
        if legend == "outside":
            ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1.0))
        else:
            ax.legend(frameon=False, fontsize=8)
    for value, label in reference_lines:
        # Label on the line at the left, without a background, so it never hides data.
        ax.axhline(value, color=GRAY, ls="--", lw=1)
        ax.text(0.01, value, f"dashed: {label}", transform=ax.get_yaxis_transform(),
                ha="left", va="bottom", color=TEXT2, fontsize=8)
    ax.set(xlabel="Time (s)", ylabel=f"({devc.units[columns[0]]})", title=title,
           xlim=(0, devc["Time"][-1]))
