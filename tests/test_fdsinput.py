from fds_analysis.io import parse_fds_input

TEXT = """Free text outside namelists is ignored, even with & or / in it.
&HEAD CHID='demo', TITLE='a=b, c/d' /
&MESH IJK=9,24,24, XB=0.0,0.9, 0.0,2.4, 0.0,2.4 /
&MESH IJK=9,24,24, XB=0.9,1.8, 0.0,2.4, 0.0,2.4 /
&SURF ID='BURNER', HRRPUA=1000., COLOR='RED' /      comment after the slash
&OBST XB=0.0,0.4, 1.0,1.4, 0.0,0.2 /
&VENT XB=0.0,0.4, 1.0,1.4, 0.2,0.2, SURF_ID='BURNER' /
&VENT XB=1.8,1.8, 0.8,1.6, 0.0,2.0, SURF_ID='OPEN' /
&DEVC ID='T1', XYZ=1.0,1.2,2.2, QUANTITY='TEMPERATURE' /
&SLCF PBY=1.2, QUANTITY='TEMPERATURE', VECTOR=.TRUE. /
&MISC RAMP_Q(1:2)=2*0.5 /
&TAIL /
&OBST XB=9,9,9,9,9,9 /
"""


def test_groups_and_values():
    f = parse_fds_input(TEXT)
    assert f.chid == "demo"
    assert f.all("HEAD")[0].get("TITLE") == "a=b, c/d"
    assert len(f.all("MESH")) == 2
    assert f.all("MESH")[0].get("IJK") == [9, 24, 24]
    assert f.all("SLCF")[0].get("VECTOR") is True
    assert f.all("DEVC")[0].get("XYZ") == [1.0, 1.2, 2.2]
    assert f.all("MISC")[0].get("RAMP_Q(1:2)") == [0.5, 0.5]


def test_stops_at_tail():
    assert len(parse_fds_input(TEXT).all("OBST")) == 1


def test_domain_and_nominal_hrr():
    f = parse_fds_input(TEXT)
    assert f.domain == [0.0, 1.8, 0.0, 2.4, 0.0, 2.4]
    assert abs(f.nominal_hrr() - 160.0) < 1e-9
