import numpy as np
import pytest

from fds_analysis.animations import slice_name
from fds_analysis.animations.frames import MAX_FRAMES, frame_times
from fds_analysis.animations.smokeview import _script, default_view


def test_frame_times_default_and_snapping():
    available = np.arange(0.0, 60.0001, 0.06)
    t = frame_times(available, None, None, 60.0)
    assert len(t) <= MAX_FRAMES + 1 and t[0] == 0.0 and abs(t[-1] - 60.0) < 0.06
    t = frame_times(available, [10, 20], 1.0, 60.0)
    assert len(t) == 11 and np.all(np.abs(t - np.arange(10, 21)) < 0.031)


def test_frame_times_rejects_range_outside_run():
    with pytest.raises(ValueError, match="outside the run"):
        frame_times(None, [30, 90], None, 60.0)


def test_slice_name():
    assert slice_name("SOOT VISIBILITY", "z", 1.7) == "soot_visibility_z1.7"


def test_smokeview_script():
    s = _script("/tmp/f", [0.0, 1.5], ["SOOT DENSITY"], [("TEMPERATURE", "y", 1.2)],
                {"temp": (20.0, 200.0)}, default_view([0, 3.6, 0, 2.4, 0, 2.4]))
    lines = s.splitlines()
    assert lines[:2] == ["RENDERDIR", " /tmp/f"]
    assert " 0 20.0 0 200.0 temp" in lines
    assert lines[lines.index("LOADSLICE") + 1:lines.index("LOADSLICE") + 3] == \
        [" TEMPERATURE", " 2 1.2"]
    assert lines.count("RENDERONCE") == 2 and lines[-1] == "EXIT"
    # SETSLICEBOUNDS must come before the slice is loaded
    assert lines.index("SETSLICEBOUNDS") < lines.index("LOADSLICE")


class _Extent:
    def __init__(self, xb):
        self.x_start, self.x_end, self.y_start, self.y_end, self.z_start, self.z_end = xb


class _Sub:
    def __init__(self, xb, data):
        self.extent, self.data = _Extent(xb), data


class _Slice:
    def __init__(self, subs, quantity="TEMPERATURE", type_="3D"):
        self.subslices, self.type = subs, type_
        self.quantity = type("Q", (), {"name": quantity})()


def _l_shape():
    """Two node-based meshes of dx = 0.5 m in an L: x 0-1 / y 0-1, and x 0.5-1.5 / y 1-2."""
    a = _Sub((0, 1, 0, 1, 0, 1), np.full((3, 3, 3, 3), 1.0, dtype=np.float32))
    b = _Sub((0.5, 1.5, 1, 2, 0, 1), np.full((3, 3, 3, 3), 2.0, dtype=np.float32))
    b.data[1] = 5.0
    return _Slice([a, b])


def test_volume_frames_join_the_meshes_on_one_grid():
    from fds_analysis.animations.volume3d import load_frames
    frames, origin, spacing = load_frames(_l_shape(), [0, 1])
    assert frames.shape == (2, 4, 5, 3)
    assert np.allclose(origin, 0) and np.allclose(spacing, 0.5)
    assert frames[0, 0, 0, 0] == 1.0 and frames[1, 3, 4, 2] == 5.0
    assert np.isnan(frames[0, 0, 4, 0]) and np.isnan(frames[0, 3, 0, 0])   # outside the L


def test_volume_needs_one_cell_size():
    from fds_analysis.animations.volume3d import load_frames
    s = _l_shape()
    s.subslices[1].data = np.zeros((3, 5, 5, 5), dtype=np.float32)          # dx = 0.25 m
    with pytest.raises(ValueError, match="same cell size"):
        load_frames(s, [0])


def test_volume_slice_lookup():
    from fds_analysis.animations.volume3d import volume_slice
    sim = type("Sim", (), {"slices": [_Slice([], "VISIBILITY", "2D"), _l_shape()]})()
    assert volume_slice(sim, "TEMPERATURE").quantity.name == "TEMPERATURE"
    with pytest.raises(ValueError, match=r"3D slices: TEMPERATURE"):
        volume_slice(sim, "VISIBILITY")
