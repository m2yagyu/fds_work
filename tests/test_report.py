import numpy as np

from fds_analysis.plots.fields import _arrow_steps
from fds_analysis.report import _slug


def test_slug():
    assert _slug("TOTAL MASS FLUX Y (SOOT)") == "total_mass_flux_y_soot"
    assert _slug("VISIBILITY") == "visibility"


def test_arrow_steps_compact_and_wide():
    square = np.linspace(0, 5, 51)
    assert _arrow_steps(square, square) == (3, 3)
    along, across = np.linspace(0, 35, 351), np.linspace(0, 2.6, 27)
    sa, sb = _arrow_steps(along, across)
    assert 351 // sa <= 46 and 27 // sb >= 7
