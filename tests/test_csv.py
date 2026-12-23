from fds_analysis.io import read_fds_csv


def test_read_fds_csv(tmp_path):
    p = tmp_path / "x_devc.csv"
    p.write_text("s,C,m\nTime,T1,VIS\n0.0,20.0,30.0\n1.0,40.0,10.0\n2.0,60.0,5.0\n")
    d = read_fds_csv(p)
    assert d.columns == ["Time", "T1", "VIS"]
    assert d.units["VIS"] == "m"
    assert d.window_mean("T1", 1.0, 2.0) == 50.0
