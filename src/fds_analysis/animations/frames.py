"""Frame times and MP4 encoding shared by the animations."""

import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np

MAX_FRAMES = 240          # default cap on the number of frames of one animation


def frame_times(available: np.ndarray, t: list[float] | None, dt: float | None,
                t_end: float) -> np.ndarray:
    """Output times to show: from t[0] to t[1] every dt, snapped to the available times.

    Defaults: the whole run, and dt such that there are at most MAX_FRAMES frames.
    """
    t0, t1 = (float(t[0]), float(t[1])) if t else (0.0, t_end)
    if not 0.0 <= t0 < t1 <= t_end + 1e-6:
        raise ValueError(f"animation time range {t0:g}-{t1:g} s is outside the run (0-{t_end:g} s)")
    if dt is None:
        dt = (t1 - t0) / MAX_FRAMES
    wanted = np.arange(t0, t1 + 1e-9, dt)
    if available is None or len(available) == 0:
        return wanted
    idx = np.unique(np.abs(available[None, :] - wanted[:, None]).argmin(axis=1))
    return available[idx]


def ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def encode_mp4(pattern: str | Path, fps: float, out: Path):
    """Encode numbered PNG frames (e.g. frames/f_%04d.png) into an H.264 MP4."""
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-framerate", str(fps),
                    "-i", str(pattern), "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(out)],
                   check=True)
