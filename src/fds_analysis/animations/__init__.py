"""Animations made by `animate`, chosen automatically from what the run wrote:

  <quantity>_<axis><value>   2D: one per planar SLCF (matplotlib), with velocity arrows when
                             the slice has VECTOR=.TRUE.
  smoke3d                    3D: smoke transport (SOOT DENSITY) and flame (HRRPUV), when the
                             run has combustion (&REAC); rendered by Smokeview

The 3D movie is for visual impact only; quantitative reading is done on the 2D slices.
"""

from pathlib import Path

from fds_analysis.animations.slice2d import slice_animation
from fds_analysis.animations.smokeview import smokeview_animation

RUNNERS = {
    "slice": slice_animation,
    "smokeview": smokeview_animation,
}


def slice_name(quantity: str, axis: str, value: float) -> str:
    return f"{quantity.lower().replace(' ', '_')}_{axis}{value:g}"


def available_animations(data) -> list[dict]:
    """Animation specs {type, name, ...} for this run."""
    slices = data.planar_slices()
    specs = [{"type": "slice", "name": slice_name(s["quantity"], s["axis"], s["value"]),
              "quantity": s["quantity"], "axis": s["axis"], "value": s["value"],
              "vectors": s["vector"]} for s in slices]
    combustion = data.fds is not None and bool(data.fds.all("REAC"))
    if combustion:
        specs.append({"type": "smokeview", "name": "smoke3d",
                      "smoke": ["SOOT DENSITY", "HRRPUV"]})
    return specs


def run_animation(data, spec: dict, out_dir: Path, **options) -> Path:
    """Make one animation; options (t, dt, fps) apply to every type."""
    spec = dict(spec)
    kind = spec.pop("type")
    return RUNNERS[kind](data, out_dir, **spec, **options)


__all__ = ["available_animations", "run_animation", "slice_name"]
