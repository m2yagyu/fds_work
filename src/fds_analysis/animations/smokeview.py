"""3D animation rendered by Smokeview from a generated script (.ssf).

Smokeview runs in a temporary directory that links to the case files, so nothing (script,
window settings, bound caches, PNG frames) is written into the case folder. It needs a
graphical session: a Smokeview window opens while the frames are rendered (accepted; there
is no windowless mode, and macOS moves an off-screen window back on screen).
"""

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from fds_analysis.animations.frames import encode_mp4, frame_times
from fds_analysis.defaults import color_limits

VIEW_KEYWORDS = {"xmin", "xmax", "ymin", "ymax", "zmin", "zmax"}
AXIS_NUMBER = {"x": 1, "y": 2, "z": 3}


def find_smokeview(explicit: str | None = None) -> str:
    """Smokeview executable: argument, $SMOKEVIEW, PATH, then the default install locations."""
    candidates = [explicit, os.environ.get("SMOKEVIEW"), shutil.which("smokeview"),
                  str(Path.home() / "FDS/FDS6/smvbin/smokeview"),
                  r"C:\Program Files\firemodels\SMV6\smokeview.exe"]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    raise FileNotFoundError("Smokeview not found; set the SMOKEVIEW environment variable "
                            "to its path")


def default_view(domain: list[float]) -> list[float]:
    """Oblique front view (from -y, looking +y and down) that shows the whole domain.

    A flat domain (a floor plan, e.g. corridors) is seen from higher up and fitted to its
    width; a compact or tall one (a room, a stairwell) is fitted to its width and its
    projected height.
    """
    x0, x1, y0, y1, z0, z1 = domain
    xc, yc, zc = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    if (z1 - z0) < 0.3 * max(x1 - x0, y1 - y0):
        # Aim at the center from distance d along the line of sight. The frame (16:9) shows
        # about 0.75 d wide and 0.42 d high at the target; keep the plan inside with a margin.
        elev = -45.0
        e = math.radians(-elev)
        d = 1.3 * max((x1 - x0) / 0.75, (y1 - y0) * math.sin(e) / 0.42)
        return [xc, yc - d * math.cos(e), zc + d * math.sin(e), 0.0, elev]
    # Compact or tall domain: aim at the center and fit the projected width and height
    # (height = vertical extent seen at the elevation plus the depth seen from above).
    elev = -25.0
    e = math.radians(-elev)
    height = (z1 - z0) * math.cos(e) + (y1 - y0) * math.sin(e)
    d = 1.3 * max((x1 - x0) / 0.75, height / 0.42)
    return [xc, yc - d * math.cos(e), zc + d * math.sin(e), 0.0, elev]


def _link_case(case_dir: Path, chid: str, run_dir: Path):
    """Make the case files visible in run_dir (symlink, else hard link, else copy)."""
    for f in case_dir.glob(f"{chid}*"):
        if not f.is_file():
            continue
        target = run_dir / f.name
        try:
            os.symlink(f, target)
        except OSError:
            try:
                os.link(f, target)
            except OSError:
                shutil.copy2(f, target)


def _script(frame_dir: Path, times, smoke, slice_cmds, bounds, view) -> str:
    lines = ["RENDERDIR", f" {frame_dir}", "HIDEALLDEVS"]
    for label, (vmin, vmax) in bounds.items():
        lines += ["SETSLICEBOUNDS", f" 0 {vmin} 0 {vmax} {label}"]
    for s in smoke:
        lines += ["LOAD3DSMOKE", f" {s}"]
    for quantity, axis, value in slice_cmds:
        lines += ["LOADSLICE", f" {quantity}", f" {AXIS_NUMBER[axis]} {value}"]
    if isinstance(view, str):
        lines.append(f"VIEW{view.upper()}")
    else:
        lines += ["XYZVIEW", " " + " ".join(f"{v:g}" for v in view)]
    for k, ti in enumerate(times):
        lines += ["SETTIMEVAL", f" {ti:.4f}", "RENDERONCE", f" f_{k:04d}"]
    lines.append("EXIT")
    return "\n".join(lines) + "\n"


def smokeview_animation(data, out_dir: Path, name: str,
                        smoke: list[str] = ("SOOT DENSITY", "HRRPUV"),
                        slices: list[dict] = (), view: list[float] | str | None = None,
                        t: list[float] | None = None, dt: float | None = None, fps: float = 12,
                        size: list[int] = (1280, 720), smokeview: str | None = None,
                        keep_frames: bool = False) -> Path:
    """Render a 3D movie with Smokeview.

    smoke  : 3D smoke quantities to show: SOOT DENSITY (smoke) and HRRPUV (flame), which FDS
             writes by default when there is combustion. They are 8-bit and, for soot, scaled
             by the maximum at each time, so the movie is qualitative. (The third default file,
             EFFECTIVE FLAME TEMPERATURE, is the flame-cell temperature, not the gas temperature.)
    slices : slices placed in the 3D scene, [{quantity, axis, value}, ...]; their color range
             comes from fds_analysis.defaults.color_limits
    view   : [x, y, z, azimuth, elevation] camera (azimuth 0 looks toward +y, elevation < 0
             looks down), or "xmin"/"xmax"/"ymin"/"ymax"/"zmin"/"zmax"; default: oblique front
    t, dt  : time range and frame interval [s] (default: whole run, at most 240 frames)
    size   : [width, height] of the movie in pixels
    """
    cfg = data.config
    if view is None:
        if data.fds is None:
            raise ValueError("no .fds file to place the default camera; give view = [...]")
        view = default_view(data.fds.domain)
    elif isinstance(view, str) and view.lower() not in VIEW_KEYWORDS:
        raise ValueError(f"view must be [x, y, z, az, elev] or one of {sorted(VIEW_KEYWORDS)}")

    slice_cmds, bounds = [], {}
    for s in slices:
        slc = data.slice(s["quantity"], s["axis"], s["value"])      # checks that it exists
        slice_cmds.append((slc.quantity, slc.normal, slc.position))
        label = next(q.quantity.short_name for q in data.sim.slices
                     if q.quantity.name == slc.quantity)
        lo, hi = color_limits(slc.quantity, slc.data, data.fds)
        bounds[label] = (min(lo, bounds.get(label, (lo, hi))[0]),
                         max(hi, bounds.get(label, (lo, hi))[1]))

    times = frame_times(None, t, dt, data.t_end)
    exe = find_smokeview(smokeview)
    out = Path(out_dir) / f"{cfg.chid}_{name}.mp4"

    tmp = Path(tempfile.mkdtemp(prefix="fds_analysis_smv_"))
    try:
        run_dir, frame_dir = tmp / "run", tmp / "frames"
        run_dir.mkdir()
        frame_dir.mkdir()
        _link_case(cfg.case_dir, cfg.chid, run_dir)
        (run_dir / f"{cfg.chid}.ini").write_text(
            f"WINDOWWIDTH\n {size[0]}\nWINDOWHEIGHT\n {size[1]}\nSHOWTITLE\n 0\n")
        (run_dir / f"{cfg.chid}.ssf").write_text(
            _script(frame_dir, times, smoke, slice_cmds, bounds, view))
        log = tmp / "smokeview.log"
        with open(log, "w") as f:
            proc = subprocess.run([exe, "-script", f"{cfg.chid}.ssf", cfg.chid], cwd=run_dir,
                                  stdout=f, stderr=subprocess.STDOUT)
        n = len(list(frame_dir.glob("f_*.png")))
        if proc.returncode != 0 or n == 0:
            keep_frames = True
            raise RuntimeError(f"Smokeview rendered {n} frames (exit {proc.returncode}); "
                               f"see {log}. A graphical session is required.")
        if n < len(times):
            print(f"  warning: Smokeview rendered {n} of {len(times)} frames")
        encode_mp4(frame_dir / "f_%04d.png", fps, out)
    finally:
        if keep_frames:
            print(f"  Smokeview files kept in {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    return out
