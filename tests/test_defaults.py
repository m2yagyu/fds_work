import numpy as np

from fds_analysis.defaults import color_limits, devc_reference_lines
from fds_analysis.io import parse_fds_input


def test_color_limits():
    field = np.linspace(20.0, 900.0, 1000)
    assert color_limits("SOOT VISIBILITY", field) == (0.0, 30.0)
    lo, hi = color_limits("TEMPERATURE", field, parse_fds_input("&MISC TMPA=25. /\n"))
    assert lo == 25.0 and abs(hi - np.percentile(field, 95)) < 1e-9


def test_reference_lines():
    assert devc_reference_lines("VISIBILITY")[0][0] == 1.5
    assert devc_reference_lines("TEMPERATURE") == []
