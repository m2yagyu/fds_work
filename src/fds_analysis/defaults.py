"""Display conventions per quantity, shared by all cases (not case settings).

These are the only judgments that are not in the .fds file. Change them here, not per case.
"""

import numpy as np

VISIBILITY_THRESHOLD_M = 1.5     # tenability limit drawn on visibility DEVC plots
VISIBILITY_MAX_M = 30.0          # FDS caps visibility at 30 m


def ambient_temperature(fds) -> float:
    """&MISC TMPA [C], FDS default 20 C."""
    misc = fds.all("MISC") if fds is not None else []
    tmpa = misc[0].get("TMPA") if misc else None
    return float(tmpa) if tmpa is not None else 20.0


def is_visibility(quantity: str) -> bool:
    return "VISIBILITY" in quantity


def color_limits(quantity: str, field: np.ndarray, fds=None) -> tuple[float, float]:
    """Fixed color range for maps of `quantity` given representative values `field`."""
    if is_visibility(quantity):
        return 0.0, VISIBILITY_MAX_M
    if quantity == "TEMPERATURE":
        t0 = ambient_temperature(fds)
        # The 95th percentile keeps a hot flame from washing out the smoke layer.
        return t0, max(float(np.nanpercentile(field, 95)), t0 + 1.0)
    return float(np.nanpercentile(field, 1)), float(np.nanpercentile(field, 99))


def devc_reference_lines(quantity: str) -> list[tuple[float, str]]:
    """Horizontal reference lines on a DEVC panel of this quantity: (value, label)."""
    if quantity == "VISIBILITY":
        return [(VISIBILITY_THRESHOLD_M, f"{VISIBILITY_THRESHOLD_M:g} m visibility threshold")]
    return []
