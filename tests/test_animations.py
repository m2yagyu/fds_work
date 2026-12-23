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
