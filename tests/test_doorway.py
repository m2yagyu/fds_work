import numpy as np

from fds_analysis.analyses.doorway import neutral_plane


def test_neutral_plane_interpolates_first_sign_change():
    z = np.array([0.0, 1.0, 2.0, 3.0])
    u = np.array([-1.0, -0.5, 0.5, -0.2])
    assert neutral_plane(z, u) == 1.5
    assert neutral_plane(z, np.ones(4)) is None
