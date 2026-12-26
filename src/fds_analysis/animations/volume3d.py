"""3D animation of a 3D slice (e.g. &SLCF XB=<whole domain>, QUANTITY='TEMPERATURE'):
the field is volume-rendered (PyVista/VTK) so that hot gas shows as a colored, translucent
cloud, with the outline of the fluid region, the floor, the obstructions and the burner.

Like smoke3d, the movie is for visual impact; values are read on the 2D slices.
"""

import shutil
import tempfile
from pathlib import Path

import numpy as np

from fds_analysis.animations.frames import encode_mp4, frame_times
from fds_analysis.defaults import color_limits

AMBIENT_ALPHA = 0.0       # opacity at the bottom of the color range (ambient: transparent)
MAX_ALPHA = 0.6           # opacity at the top of the color range
UNIT_DISTANCE = 0.25      # [m] depth of gas at MAX_ALPHA that hides what is behind it by ~60%
CMAP = "inferno"


def volume_slice(sim, quantity: str):
    """The 3D slice of `quantity`, or a ValueError naming the 3D slices there are."""
    found = [s for s in sim.slices if s.type == "3D"]
    for s in found:
        if s.quantity.name == quantity:
            return s
    names = sorted({s.quantity.name for s in found}) or ["none"]
    raise ValueError(f"no 3D slice of {quantity} (3D slices: {', '.join(names)}); write one "
                     f"with &SLCF XB=<whole domain>, QUANTITY='{quantity}' /")


def _grid(slc):
    """Origin, spacing and node counts of one uniform grid holding every mesh of the slice."""
    spacings, lo, hi = [], np.full(3, np.inf), np.full(3, -np.inf)
    for sub in slc.subslices:
        e = sub.extent
        a = np.array([e.x_start, e.y_start, e.z_start])
        b = np.array([e.x_end, e.y_end, e.z_end])
        n = np.array(sub.data.shape[1:])
        spacings.append((b - a) / (n - 1))
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    d = spacings[0]
    if not np.allclose(spacings, d, rtol=1e-3):
        raise ValueError("the 3D animation needs the same cell size in every mesh")
    n = np.rint((hi - lo) / d).astype(int) + 1
    return lo, d, n


def load_frames(slc, idx: list[int]):
    """Frames idx of the 3D slice on one grid: array (frames, nx, ny, nz), NaN outside the
    meshes, and the grid's origin and spacing."""
    lo, d, n = _grid(slc)
    out = np.full((len(idx), *n), np.nan, dtype=np.float32)
    for sub in slc.subslices:
        e = sub.extent
        i0 = np.rint((np.array([e.x_start, e.y_start, e.z_start]) - lo) / d).astype(int)
        block = sub.data[idx]
        ni = block.shape[1:]
        out[:, i0[0]:i0[0] + ni[0], i0[1]:i0[1] + ni[1], i0[2]:i0[2] + ni[2]] = block
    return out, lo, d


def _scene(pv, pl, fds, inside, origin, spacing):
    """Outline and floor of the fluid region, openings, obstructions and the burner."""
    # Cells whose 8 nodes all lie in a mesh form the fluid region; its outer surface (inner
    # mesh boundaries vanish) gives the walls, its sharp edges the outline.
    cell = (inside[:-1, :-1, :-1] & inside[1:, :-1, :-1] & inside[:-1, 1:, :-1]
            & inside[:-1, :-1, 1:] & inside[1:, 1:, :-1] & inside[1:, :-1, 1:]
            & inside[:-1, 1:, 1:] & inside[1:, 1:, 1:])
    g = pv.ImageData(dimensions=inside.shape, spacing=spacing, origin=origin)
    g.cell_data["fluid"] = cell.ravel(order="F").astype(np.uint8)
    surf = g.threshold(0.5, scalars="fluid").extract_surface(algorithm="dataset_surface")
    surf = surf.compute_normals(cell_normals=True, point_normals=False, auto_orient_normals=True)
    floor = surf.extract_cells(np.where(surf.cell_data["Normals"][:, 2] < -0.9)[0])
    if floor.n_cells:
        pl.add_mesh(floor, color="#d9d4c7", lighting=False)
    pl.add_mesh(surf.extract_feature_edges(feature_angle=30, boundary_edges=False,
                                           non_manifold_edges=False, manifold_edges=False),
                color="#404040", line_width=1.5)
    for o in fds.all("OBST"):
        xb = o.get("XB")
        if xb:
            pl.add_mesh(pv.Box(bounds=xb), color="#9a9a9a", lighting=True)
    surfs = fds.surfaces
    for v in fds.all("VENT"):
        s = surfs.get(v.get("SURF_ID"))
        xb = v.get("XB")
        if xb and v.get("SURF_ID") == "OPEN":            # openings: blue frame
            pl.add_mesh(pv.Box(bounds=xb).extract_feature_edges(feature_angle=30),
                        color="#1f77b4", line_width=3)
            continue
        if xb and s is not None and s.get("HRRPUA") is not None:
            xb = list(xb)
            xb[5] = max(xb[5], xb[4] + 0.01)          # lift the burner patch off the floor
            pl.add_mesh(pv.Box(bounds=xb), color="#d62728", lighting=False)


def _display_box(pl, corners):
    """Bounding box (x0, x1, y0, y1) of world points on the screen, in pixels."""
    ren = pl.renderer
    pts = []
    for p in corners:
        ren.SetWorldPoint(*p, 1.0)
        ren.WorldToDisplay()
        pts.append(ren.GetDisplayPoint()[:2])
    pts = np.asarray(pts)
    return pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max()


def _camera(pl, origin, spacing, shape, size):
    """Oblique view from above that fills the frame left of the color bar.

    A domain long in y (a straight corridor, stairs) is seen from the side (-x), so that its
    long axis runs across the frame; otherwise from the front (-y) and a little to the left.
    """
    lo = np.asarray(origin, dtype=float)
    hi = lo + np.asarray(spacing) * (np.asarray(shape) - 1)
    c = 0.5 * (lo + hi)
    ext = hi - lo
    side = ext[1] > 1.3 * ext[0]
    direction = np.array([-1.0, -0.45, 0.85] if side else [-0.55, -1.0, 0.9])
    pl.camera.focal_point = c
    pl.camera.position = c + direction * 3.0 * ext.max()
    pl.camera.up = (0, 0, 1)
    pl.camera.view_angle = 20.0
    corners = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    w, h = size
    area = (0.02 * w, 0.84 * w, 0.06 * h, 0.90 * h)     # free of the color bar and the title
    for _ in range(3):                                   # perspective: converge in a few steps
        pl.render()
        x0, x1, y0, y1 = _display_box(pl, corners)
        # shift the view so the box is centered in the free area, then zoom to fill it
        dx = 0.5 * (area[0] + area[1]) - 0.5 * (x0 + x1)
        dy = 0.5 * (area[2] + area[3]) - 0.5 * (y0 + y1)
        cam = pl.camera
        scale = 2.0 * np.tan(np.radians(cam.view_angle) / 2) * cam.distance / h  # m per pixel
        dop = np.asarray(cam.GetDirectionOfProjection())
        right = np.cross(dop, np.asarray(cam.GetViewUp()))
        right /= np.linalg.norm(right)
        up = np.cross(right, dop)
        shift = -(dx * right + dy * up) * scale
        cam.focal_point = np.asarray(cam.focal_point) + shift
        cam.position = np.asarray(cam.position) + shift
        cam.zoom(min((area[1] - area[0]) / (x1 - x0), (area[3] - area[2]) / (y1 - y0)))


def volume_animation(data, out_dir: Path, name: str, quantity: str = "TEMPERATURE",
                     t: list[float] | None = None, dt: float | None = None, fps: float = 12,
                     vmin: float | None = None, vmax: float | None = None,
                     size: list[int] = (1280, 720), keep_frames: bool = False) -> Path:
    """Volume-render the 3D slice of `quantity` over time.

    t, dt    : time range and frame interval [s] (default: whole run, at most 240 frames)
    vmin/vmax: color range (default: fds_analysis.defaults.color_limits over all frames, as
               for the 2D slices); below vmin the gas is transparent
    size     : [width, height] of the movie in pixels
    """
    import pyvista as pv            # heavy; imported only when a 3D movie is made

    slc = volume_slice(data.sim, quantity)
    times_all = np.asarray(slc.times)
    times = frame_times(times_all, t, dt, data.t_end)
    idx = [int(np.argmin(np.abs(times_all - ti))) for ti in times]
    frames, origin, spacing = load_frames(slc, idx)
    inside = ~np.isnan(frames[0])

    # Color range from about 30 frames (the whole set would copy a large array once more)
    sample = frames[::max(1, len(frames) // 30)][:, inside]
    auto_min, auto_max = color_limits(quantity, sample, data.fds)
    del sample
    vmin = auto_min if vmin is None else vmin
    vmax = auto_max if vmax is None else vmax
    np.copyto(frames, np.float32(vmin), where=np.isnan(frames))     # outside the meshes
    unit = slc.quantity.unit

    pv.OFF_SCREEN = True
    pl = pv.Plotter(off_screen=True, window_size=list(size))
    pl.set_background("white")
    grid = pv.ImageData(dimensions=frames.shape[1:], spacing=spacing, origin=origin)
    grid.point_data["v"] = frames[0].ravel(order="F")
    pl.add_volume(grid, scalars="v", clim=(vmin, vmax), cmap=CMAP,
                  opacity=list(np.linspace(AMBIENT_ALPHA, MAX_ALPHA, 12)),
                  opacity_unit_distance=UNIT_DISTANCE, shade=False, show_scalar_bar=False)
    # The volume's own scalar bar fades with the opacity; draw one from an invisible point
    # with the same colors instead.
    pl.add_mesh(pv.PolyData(np.asarray([origin], dtype=float)), scalars=[vmin], cmap=CMAP,
                clim=(vmin, vmax), opacity=0.0,
                scalar_bar_args=dict(title=f"{quantity} ({unit})", color="black",
                                     vertical=True, position_x=0.88, position_y=0.15,
                                     height=0.7, width=0.04, fmt="%.0f",
                                     title_font_size=16, label_font_size=14))
    if data.fds is not None:
        _scene(pv, pl, data.fds, inside, origin, spacing)
    _camera(pl, origin, spacing, frames.shape[1:], size)
    label = f"{data.config.name}: {quantity} (3D)"
    title = pl.add_text(label, position="upper_left", font_size=12, color="black")

    out = Path(out_dir) / f"{data.config.chid}_{name}.mp4"
    tmp = Path(tempfile.mkdtemp(prefix="fds_analysis_vol_"))
    try:
        for k, ti in enumerate(times):
            grid.point_data["v"][:] = frames[k].ravel(order="F")
            grid.Modified()
            title.SetText(2, f"{label}   t = {ti:5.1f} s")
            pl.render()
            pl.screenshot(str(tmp / f"f_{k:04d}.png"))
        pl.close()
        encode_mp4(tmp / "f_%04d.png", fps, out)
    finally:
        if keep_frames:
            print(f"  frames kept in {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    return out
