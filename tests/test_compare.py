"""compare: centerline, stations and conventions, checked on inputs from tools/gen_cases.py."""

import sys
from pathlib import Path

import numpy as np
import pytest

from fds_analysis.cli import _parser
from fds_analysis.compare import (along, corridor_stations, parse_centerline, room_tags, turns,
                                  window_axis)
from fds_analysis.io import parse_fds_input

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import gen_cases  # noqa: E402


def test_parse_centerline():
    p = parse_centerline("2.5,5  2.5,19.1  18.4,19.1")
    assert p.shape == (3, 2) and p[2, 0] == pytest.approx(18.4)
    assert parse_centerline(None) is None
    with pytest.raises(ValueError):
        parse_centerline("2.5,5")


def test_turns_and_along():
    path = np.array([[0.0, 0.0], [0.0, 10.0], [5.0, 10.0], [5.0, 0.0]])
    t, length = turns(path)
    assert t == pytest.approx([10.0, 15.0]) and length == pytest.approx(25.0)
    assert along(path, 0.3, 4.0, "Y") == pytest.approx((4.0, 1.0))
    assert along(path, 2.0, 10.2, "X") == pytest.approx((12.0, 1.0))
    assert along(path, 5.1, 3.0, "Y") == pytest.approx((22.0, -1.0))


def test_window_axis():
    assert window_axis([1.0, 1.0, 0.0, 2.0, 0.0, 2.6]) == "X"
    assert window_axis([0.0, 2.0, 4.95, 4.95, 0.0, 2.6]) == "Y"
    assert window_axis([0.0, 1.0, 0.0, 1.0, 0.0, 1.0]) is None


def test_tagged_line():
    fds = parse_fds_input("comment\nCENTERLINE: 1,2 3,4\n&HEAD CHID='a' /\n&TAIL /\n")
    assert fds.tagged_line("CENTERLINE") == "1,2 3,4"
    assert fds.tagged_line("MISSING") is None


@pytest.mark.parametrize("name", [n for n, c in gen_cases.CASES.items() if c.get("path")])
def test_stations_match_case_definition(name):
    """The centerline and stations read back from the generated .fds are those of gen_cases."""
    c = gen_cases.CASES[name]
    fds = parse_fds_input(gen_cases.build(name, c)[0])
    centerline, stations = corridor_stations(fds)
    assert centerline.tolist() == [list(p) for p in c["path"]]
    assert [st["tag"] for st in stations] == [f"d{s[0]:04.1f}" for s in c["stations"]]
    for st, (d, x, y, axis, *_) in zip(stations, c["stations"]):
        assert (st["s"], st["sign"]) == along(np.array(c["path"], float), x, y, axis)
    assert room_tags(fds) == ["R1", "R2", "R3", "R4"]


def test_walking_direction_signs():
    """Signs follow the walking direction: U-shape segment C walks along -y."""
    c = gen_cases.CASES["case03_ushape"]
    _, stations = corridor_stations(parse_fds_input(gen_cases.build("case03_ushape", c)[0]))
    sign = {st["tag"]: st["sign"] for st in stations}
    assert sign["d02.5"] == sign["d12.5"] == 1.0
    assert sign["d17.5"] == sign["d29.5"] == -1.0
    s = {st["tag"]: st["s"] for st in stations}
    assert s["d17.5"] == pytest.approx(15.7) and s["d29.5"] == pytest.approx(27.7)


def test_no_centerline_no_stations():
    c = gen_cases.CASES["case00_box"]
    assert corridor_stations(parse_fds_input(gen_cases.build("case00_box", c)[0])) == (None, [])


def test_cli_compare_arguments():
    args = _parser().parse_args(["compare", "a", "b", "--names", "A", "B", "--t-avg", "1", "2"])
    assert args.case_dirs == ["a", "b"] and args.names == ["A", "B"] and args.t_avg == [1.0, 2.0]
