"""Shared colors and figure style."""

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap

# Categorical colors, assigned in this fixed order (never cycled).
CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#f2a600",
               "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT, TEXT2, GRAY = "#191919", "#666666", "#8c8c8c"
# Sequential single-hue ramp (light -> dark blue) for magnitude maps.
SEQ = LinearSegmentedColormap.from_list(
    "seq_blue", ["#f4f9ff", "#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])

# Fonts for Japanese text (e.g. case names), in order of preference: macOS, Windows, Linux.
JAPANESE_FONTS = ["Hiragino Sans", "Yu Gothic", "Meiryo", "Noto Sans CJK JP", "Noto Sans JP",
                  "IPAexGothic", "IPAGothic"]

STYLE = {
    "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": GRAY, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
    "ytick.color": TEXT2, "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6,
    "lines.linewidth": 1.5,
}


def _font_family() -> list[str]:
    """DejaVu Sans, falling back to the first installed Japanese font (if any)."""
    installed = {f.name for f in font_manager.fontManager.ttflist}
    japanese = next((f for f in JAPANESE_FONTS if f in installed), None)
    return ["DejaVu Sans"] + ([japanese] if japanese else [])


def use_style():
    plt.rcParams.update(STYLE)
    plt.rcParams["font.family"] = _font_family()
