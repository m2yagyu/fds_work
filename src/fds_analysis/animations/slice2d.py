"""2D animation of one slice: the color map over time, with the HRR curve and a time marker."""

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FFMpegWriter

from fds_analysis.animations.frames import ffmpeg_exe, frame_times
from fds_analysis.defaults import color_limits, is_visibility
from fds_analysis.plots import CATEGORICAL, GRAY, SEQ, TEXT, draw_geometry, use_style
from fds_analysis.plots.fields import VELOCITY_OF_AXIS


def slice_animation(data, out_dir: Path, quantity: str, axis: str, value: float,
                    name: str, t: list[float] | None = None, dt: float | None = None,
                    fps: float = 12, vmin: float | None = None, vmax: float | None = None,
                    vectors: bool = False, show_hrr: bool = True, dpi: int = 130) -> Path:
    """Animate the slice of `quantity` normal to `axis` at `value` [m].

    t       : [t0, t1] time range [s] (default: whole run)
    dt      : time between frames [s] (default: at most 240 frames)
    vmin/vmax: fixed color range (default: fds_analysis.defaults.color_limits over all
               frames; the range never changes during the movie)
    vectors : overlay in-plane velocity arrows (the slice must have VECTOR=.TRUE.)
    """
    slc = data.slice(quantity, axis, value)
    times = frame_times(slc.times, t, dt, data.t_end)
    idx = [int(np.argmin(np.abs(slc.times - ti))) for ti in times]
    frames = slc.data[idx]

    auto_min, auto_max = color_limits(slc.quantity, frames, data.fds)
    vmin = auto_min if vmin is None else vmin
    vmax = auto_max if vmax is None else vmax
    reverse = is_visibility(slc.quantity)
    cmap = SEQ.reversed() if reverse else SEQ
    a, b = slc.axes
    ca, cb = slc.coords[a], slc.coords[b]

    # Figure height follows the slice's aspect ratio, so that long thin slices (e.g. along a
    # corridor) fill the frame; their colorbar goes below instead of to the right.
    width = 8.0
    aspect = float(np.ptp(cb) / np.ptp(ca))
    wide = aspect < 1 / 3
    map_h = min(4.6, max(1.0, 0.85 * width * aspect)) + (1.9 if wide else 1.0)
    use_style()
    if show_hrr:
        fig, (ax, ax_h) = plt.subplots(2, 1, figsize=(width, map_h + 1.6), layout="constrained",
                                       height_ratios=[map_h, 1.6])
    else:
        fig, ax = plt.subplots(figsize=(width, map_h), layout="constrained")
    pc = ax.pcolormesh(ca, cb, frames[0].T, cmap=cmap, shading="gouraud", vmin=vmin, vmax=vmax)
    over = np.nanmax(frames) > vmax
    under = np.nanmin(frames) < vmin
    extend = {(True, True): "both", (True, False): "max", (False, True): "min"}.get(
        (over, under), "neither")
    fig.colorbar(pc, ax=ax, label=f"{slc.quantity} ({slc.unit})", shrink=0.9, extend=extend,
                 location="bottom" if wide else "right", aspect=40 if wide else 20)
    if data.fds is not None:
        draw_geometry(ax, data.fds, slc.normal, slc.position, slc.axes,
                      extent=(ca[0], ca[-1], cb[0], cb[-1]))
    quiv = None
    if vectors:
        if not slc.vector:
            raise ValueError(f"{quantity} slice has no velocity (write it with VECTOR=.TRUE.)")
        step = max(1, len(ca) // 18)
        va = slc.vector[VELOCITY_OF_AXIS[a]][idx]
        vb = slc.vector[VELOCITY_OF_AXIS[b]][idx]
        quiv = ax.quiver(ca[::step], cb[::step], va[0][::step, ::step].T, vb[0][::step, ::step].T,
                         color=TEXT, width=0.004, scale=20, scale_units="width")
    ax.set(xlabel=f"{a} (m)", ylabel=f"{b} (m)", aspect="equal", xlim=(ca[0], ca[-1]),
           ylim=(cb[0], cb[-1]))
    ax.grid(False)
    title = ax.set_title("")
    label = f"{data.config.name}: {slc.quantity}, {slc.normal} = {slc.position:.2f} m"

    marker = None
    if show_hrr:
        ax_h.plot(data.hrr["Time"], data.hrr["HRR"], color=CATEGORICAL[0], lw=1)
        marker = ax_h.axvline(times[0], color=GRAY, lw=1.5)
        ax_h.set(xlabel="Time (s)", ylabel="HRR (kW)", xlim=(0, data.t_end), ylim=(0, None))

    out = Path(out_dir) / f"{data.config.chid}_{name}.mp4"
    matplotlib.rcParams["animation.ffmpeg_path"] = ffmpeg_exe()
    writer = FFMpegWriter(fps=fps, codec="libx264",
                          extra_args=["-pix_fmt", "yuv420p", "-crf", "20",
                                      "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"])
    with writer.saving(fig, str(out), dpi=dpi):
        for k, ti in enumerate(times):
            pc.set_array(frames[k].T)
            if quiv is not None:
                quiv.set_UVC(va[k][::step, ::step].T, vb[k][::step, ::step].T)
            if marker is not None:
                marker.set_xdata([ti, ti])
            title.set_text(f"{label}   t = {ti:5.1f} s")
            writer.grab_frame()
    plt.close(fig)
    return out
