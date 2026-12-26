"""Generate the .fds inputs of case00_box ... case04_stairs from one shared definition.

Every case has the same fire room (5 x 5 x 2.6 m), fire and room outputs; only what is
attached to the room's opening (x = 1.6-3.4 m on the wall y = 5) differs:
  case00_box       nothing: the opening is open to the outside
  case01_straight  straight corridor, 30 m
  case02_lshape    L-shape corridor, one 90-degree turn, 30 m
  case03_ushape    U-shape corridor, two turns, 30 m
  case04_stairs    dogleg stairs, 180-degree turn at a landing
Usage (from fds_work/): python tools/gen_cases.py cases
  (writes cases/<case>/<case>.fds and cases/<case>/run.sh)

The .fds files are generated: change the shared settings here and regenerate, rather than
editing the five files by hand (they would drift apart).

`path` (corridor cases) is the corridor centerline from the room's opening to the exit, in plan
(x, y). It is written to the .fds as a comment line "CENTERLINE: x,y x,y ..." (FDS ignores it);
`python -m fds_analysis compare` reads it for the distance along the centerline, the turns and
the walking direction at each station.
"""
import sys
from pathlib import Path

DX = 0.1
H = 2.6          # room and corridor height


def f(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{v:.1f}"


def mesh(id_, x0, x1, y0, y1, z0, z1):
    ijk = [round((b - a) / DX) for a, b in ((x0, x1), (y0, y1), (z0, z1))]
    return (f"&MESH ID='{id_}', IJK={ijk[0]},{ijk[1]},{ijk[2]}, "
            f"XB={f(x0)},{f(x1)}, {f(y0)},{f(y1)}, {f(z0)},{f(z1)} /"), ijk[0] * ijk[1] * ijk[2]


ROOM_MESHES = [("ROOM1", 0.0, 1.7, 0.0, 5.0, 0.0, H), ("ROOM2", 1.7, 3.4, 0.0, 5.0, 0.0, H),
               ("ROOM3", 3.4, 5.0, 0.0, 5.0, 0.0, H)]

FIRE = """Fire: the same in every case and as in the research cases (fds-evacuation-visibility):
propane, 1 x 1 m floor burner, t-squared growth reaching 1 MW at 292 s (alpha = 0.0117 kW/s2).
Soot generation rate = SOOT_YIELD x fuel burning rate (MLR_PROPANE in the _hrr.csv file).
&REAC FUEL='PROPANE', SOOT_YIELD=0.10, CO_YIELD=0.05 /
&SURF ID='FIRE', COLOR='RED', HRRPUA=1000., TAU_Q=-292. /
&VENT XB=2.0,3.0, 2.0,3.0, 0.0,0.0, SURF_ID='FIRE' /"""


def point(id_, q, x, y, z):
    return f"&DEVC ID='{id_}', XYZ={f(x)},{f(y)},{f(z)}, QUANTITY='{q}' /"


def layer(tag, x, y, z0, z1):
    """Smoke layer height and the upper/lower layer temperatures on a vertical line."""
    xb = f"XB={f(x)},{f(x)}, {f(y)},{f(y)}, {f(z0)},{f(z1)}"
    return [f"&DEVC ID='LH_{tag}', {xb}, QUANTITY='LAYER HEIGHT' /",
            f"&DEVC ID='TU_{tag}', {xb}, QUANTITY='UPPER TEMPERATURE' /",
            f"&DEVC ID='TL_{tag}', {xb}, QUANTITY='LOWER TEMPERATURE' /"]


def window(tag, axis, pos, a0, a1, b0, b1):
    """Soot and total mass flow through a cross-section normal to `axis` (kg/s).

    SOOT_<tag>   net soot flow, advective + diffusive (TOTAL MASS FLUX)
    SOOTP/SOOTN  advective soot flow in the + / - direction of `axis`
    MP/MN        advective total gas flow in the + / - direction (for dilution)
    pos, a0..b1 are cell centers, so the window is unambiguous on the grid.
    """
    if axis == "X":
        xb = f"XB={f(pos)},{f(pos)}, {f(a0)},{f(a1)}, {f(b0)},{f(b1)}"
    elif axis == "Y":
        xb = f"XB={f(a0)},{f(a1)}, {f(pos)},{f(pos)}, {f(b0)},{f(b1)}"
    else:
        xb = f"XB={f(a0)},{f(a1)}, {f(b0)},{f(b1)}, {f(pos)},{f(pos)}"
    ai = "SPATIAL_STATISTIC='AREA INTEGRAL'"
    return [
        f"&DEVC ID='SOOT_{tag}',  {xb}, QUANTITY='TOTAL MASS FLUX {axis}', SPEC_ID='SOOT', {ai} /",
        f"&DEVC ID='SOOTP_{tag}', {xb}, QUANTITY='MASS FLUX {axis}', SPEC_ID='SOOT', {ai}, "
        f"QUANTITY_RANGE(1)=0. /",
        f"&DEVC ID='SOOTN_{tag}', {xb}, QUANTITY='MASS FLUX {axis}', SPEC_ID='SOOT', {ai}, "
        f"QUANTITY_RANGE(2)=0. /",
        f"&DEVC ID='MP_{tag}',    {xb}, QUANTITY='MASS FLUX {axis}', {ai}, QUANTITY_RANGE(1)=0. /",
        f"&DEVC ID='MN_{tag}',    {xb}, QUANTITY='MASS FLUX {axis}', {ai}, QUANTITY_RANGE(2)=0. /",
    ]


def room_outputs(door_x1):
    """Outputs in the fire room, identical in every case (so the room can be compared)."""
    out = ["Fire room (identical in every case): eye-height points, layer height, the soot",
           "stored in the room, and the flow through the room's opening (+y = out of the room)."]
    for tag, x, y in (("R1", 1.0, 1.0), ("R2", 4.0, 1.0), ("R3", 1.0, 4.0), ("R4", 4.0, 4.0),
                      ("RD", 2.5, 4.5)):
        out += [point(f"VIS_{tag}", "VISIBILITY", x, y, 1.7),
                point(f"EXT_{tag}", "EXTINCTION COEFFICIENT", x, y, 1.7)]
    out += layer("R1", 1.0, 1.0, 0.0, H) + layer("R4", 4.0, 4.0, 0.0, H)
    out.append("&DEVC ID='SOOTMASS_room', XB=0.0,5.0, 0.0,5.0, 0.0,2.6, QUANTITY='DENSITY', "
               "SPEC_ID='SOOT', SPATIAL_STATISTIC='VOLUME INTEGRAL' /")
    out += window("door", "Y", 4.95, 1.65, door_x1, 0.05, H - 0.05)
    return out


def station(d, x, y, axis, a0, a1, z0=0.0, z1=H, zeye=1.7, pos=None):
    """Outputs at path distance d (m) from the room: eye-height point, layer, cross-section."""
    tag = f"d{d:04.1f}"
    out = [point(f"VIS_{tag}", "VISIBILITY", x, y, zeye),
           point(f"EXT_{tag}", "EXTINCTION COEFFICIENT", x, y, zeye)]
    out += layer(tag, x, y, z0, z1)
    c = (y if axis == "Y" else x) + 0.05 if pos is None else pos
    out += window(tag, axis, c, a0 + 0.05, a1 - 0.05, z0 + 0.05, z1 - 0.05)
    return out


def slices(planes):
    out = []
    for p in planes:
        out += [f"&SLCF {p}, QUANTITY='TEMPERATURE', VECTOR=.TRUE. /",
                f"&SLCF {p}, QUANTITY='EXTINCTION COEFFICIENT' /",
                f"&SLCF {p}, QUANTITY='VISIBILITY' /"]
    return out


COMMON_SLICES = ["PBZ=1.7", "PBX=2.5", "PBY=2.5"]   # eye height; through fire and opening


CASES = {
    "case00_box": dict(
        title="Fire room alone (case00, base)",
        header="""Base case: the fire room alone. Its opening (x = 1.6-3.4 m on the wall y = 5,
full height) is open to the outside. Every other case attaches a corridor or stairs to this
opening, with the same room, fire and room outputs.

  Fire room : x=[0,5], y=[0,5], z=[0,2.6]""",
        meshes=ROOM_MESHES,
        vents=["Opening of the room, open to the outside",
               "&VENT XB=1.6,3.4, 5.0,5.0, 0.0,2.6, SURF_ID='OPEN' /"],
        stations=[], door_x1=3.35, extra_slices=[], obst=[],
    ),
    "case01_straight": dict(
        title="Straight corridor (case01)",
        header="""Straight corridor, 30 m, no turn. Same problem as the research case
fds-evacuation-visibility/fds_cases/case1_straight_dx010 (dx = 0.1 m).

  Fire room : x=[0,5],     y=[0,5]
  Corridor  : x=[1.6,3.4], y=[5,35]   (30 m, along +y), exit at y = 35""",
        meshes=ROOM_MESHES + [(f"COR{k + 1}", 1.6, 3.4, 5.0 + 6 * k, 11.0 + 6 * k, 0.0, H)
                              for k in range(5)],
        vents=["Open exit at the far end of the corridor",
               "&VENT XB=1.6,3.4, 35.0,35.0, 0.0,2.6, SURF_ID='OPEN' /"],
        stations=[(d, 2.5, 5.0 + d, "Y", 1.6, 3.4) for d in (2.5, 7.5, 12.5, 17.5, 22.5, 27.5)]
        + [(29.5, 2.5, 34.5, "Y", 1.6, 3.4)],
        direction="+y along the whole corridor",
        path=[(2.5, 5.0), (2.5, 35.0)],
        door_x1=3.35, extra_slices=[], obst=[],
    ),
    "case02_lshape": dict(
        title="L-shape corridor (case02)",
        header="""L-shape corridor, one 90-degree turn, two 15 m segments (~30 m). Same problem as the
research case fds-evacuation-visibility/fds_cases/case2_lshape_dx010 (dx = 0.1 m).

  Fire room : x=[0,5],       y=[0,5]
  Segment 1 : x=[1.6,3.4],   y=[5,20]      (along +y, to the corner)
  Segment 2 : x=[3.4,18.4],  y=[18.2,20]   (along +x), exit at x = 18.4""",
        meshes=ROOM_MESHES + [("SEG1A", 1.6, 3.4, 5.0, 11.6, 0.0, H),
                              ("SEG1B", 1.6, 3.4, 11.6, 18.2, 0.0, H),
                              ("SEG2A", 1.6, 7.2, 18.2, 20.0, 0.0, H),
                              ("SEG2B", 7.2, 12.8, 18.2, 20.0, 0.0, H),
                              ("SEG2C", 12.8, 18.4, 18.2, 20.0, 0.0, H)],
        vents=["Open exit at the far end of segment 2",
               "&VENT XB=18.4,18.4, 18.2,20.0, 0.0,2.6, SURF_ID='OPEN' /"],
        stations=[(2.5, 2.5, 7.5, "Y", 1.6, 3.4), (7.5, 2.5, 12.5, "Y", 1.6, 3.4),
                  (12.5, 2.5, 17.5, "Y", 1.6, 3.4), (17.5, 5.9, 19.1, "X", 18.2, 20.0),
                  (22.5, 10.9, 19.1, "X", 18.2, 20.0), (27.5, 15.9, 19.1, "X", 18.2, 20.0),
                  (29.5, 17.9, 19.1, "X", 18.2, 20.0)],
        direction="+y in segment 1 (d <= 12.5), +x in segment 2 (d >= 17.5)",
        path=[(2.5, 5.0), (2.5, 19.1), (18.4, 19.1)],
        door_x1=3.35, extra_slices=["PBY=19.1"], obst=[],
    ),
    "case03_ushape": dict(
        title="U-shape corridor (case03)",
        header="""U-shape (crank) corridor, two 90-degree turns (~30 m). Same problem as the research case
fds-evacuation-visibility/fds_cases/case3_ushape_dx010 (dx = 0.1 m).

  Fire room : x=[0,5],      y=[0,5]
  Segment A : x=[1.6,3.4],  y=[5,15]      (along +y, to corner 1)
  Segment B : x=[3.4,6.6],  y=[13.2,15]   (along +x, to corner 2)
  Segment C : x=[6.6,8.4],  y=[0,15]      (along -y), exit at y = 0""",
        meshes=ROOM_MESHES + [("SEGA1", 1.6, 3.4, 5.0, 9.1, 0.0, H),
                              ("SEGA2", 1.6, 3.4, 9.1, 13.2, 0.0, H),
                              ("SEGB", 1.6, 8.4, 13.2, 15.0, 0.0, H),
                              ("SEGC1", 6.6, 8.4, 6.6, 13.2, 0.0, H),
                              ("SEGC2", 6.6, 8.4, 0.0, 6.6, 0.0, H)],
        vents=["Open exit at the bottom end (y = 0) of segment C",
               "&VENT XB=6.6,8.4, 0.0,0.0, 0.0,2.6, SURF_ID='OPEN' /"],
        stations=[(2.5, 2.5, 7.5, "Y", 1.6, 3.4), (7.5, 2.5, 12.5, "Y", 1.6, 3.4),
                  (12.5, 5.9, 14.1, "X", 13.2, 15.0), (17.5, 7.5, 12.5, "Y", 6.6, 8.4),
                  (22.5, 7.5, 7.5, "Y", 6.6, 8.4), (27.5, 7.5, 2.5, "Y", 6.6, 8.4),
                  (29.5, 7.5, 0.5, "Y", 6.6, 8.4)],
        direction="+y in segment A (d <= 7.5), +x in B (d = 12.5), -y in C (d >= 17.5)",
        path=[(2.5, 5.0), (2.5, 14.1), (7.5, 14.1), (7.5, 0.0)],
        door_x1=3.35, extra_slices=["PBY=14.1", "PBX=7.5"], obst=[],
    ),
}

STAIR_OBST = """Flight 1 steps (rising +y, x=[1.6,3.4], z: 0 -> 1.8); same as case4_stairs
&OBST XB=1.6,3.4,5.0,8.6,0.0,0.20 /
&OBST XB=1.6,3.4,5.4,8.6,0.0,0.40 /
&OBST XB=1.6,3.4,5.8,8.6,0.0,0.60 /
&OBST XB=1.6,3.4,6.2,8.6,0.0,0.80 /
&OBST XB=1.6,3.4,6.6,8.6,0.0,1.00 /
&OBST XB=1.6,3.4,7.0,8.6,0.0,1.20 /
&OBST XB=1.6,3.4,7.4,8.6,0.0,1.40 /
&OBST XB=1.6,3.4,7.8,8.6,0.0,1.60 /
&OBST XB=1.6,3.4,8.2,8.6,0.0,1.80 /

Landing (flat, z = 1.8, across both flights, 180-degree turn)
&OBST XB=1.6,5.2,8.6,10.4,0.0,1.80 /

Flight 2 steps (rising -y towards the room, x=[3.4,5.2], z: 1.8 -> 3.6)
&OBST XB=3.4,5.2,5.0,8.6,0.0,2.00 /
&OBST XB=3.4,5.2,5.0,8.2,0.0,2.20 /
&OBST XB=3.4,5.2,5.0,7.8,0.0,2.40 /
&OBST XB=3.4,5.2,5.0,7.4,0.0,2.60 /
&OBST XB=3.4,5.2,5.0,7.0,0.0,2.80 /
&OBST XB=3.4,5.2,5.0,6.6,0.0,3.00 /
&OBST XB=3.4,5.2,5.0,6.2,0.0,3.20 /
&OBST XB=3.4,5.2,5.0,5.8,0.0,3.40 /
&OBST XB=3.4,5.2,5.0,5.4,0.0,3.60 /"""

CASES["case04_stairs"] = dict(
    title="Dogleg stairs (case04)",
    header="""Dogleg (switchback) stairs, one 180-degree turn at a landing. Same problem as the
research case fds-evacuation-visibility/fds_cases/case4_stairs, but with dx = 0.1 m
(0.2 m there; risers of 0.2 m are 2 cells, so the steps stay grid-conformal).

  Fire room   : x=[0,5],     y=[0,5],    z=[0,2.6]
  Stair shaft : x=[1.6,5.2], y=[5,10.4], z=[0,5.6], open at the top (smoke vent)
  Flight 1    : x=[1.6,3.4], rising +y from z = 0 to 1.8 (9 steps, riser 0.2 m, tread 0.4 m)
  Landing     : y=[8.6,10.4], z = 1.8
  Flight 2    : x=[3.4,5.2], rising -y from z = 1.8 to 3.6 (9 steps)
  Total walking (slope) distance ~9.85 m.""",
    meshes=ROOM_MESHES + [(f"SHAFT{k + 1}", 1.6, 5.2, 5.0, 10.4, 1.1 * k,
                           5.6 if k == 4 else 1.1 * (k + 1)) for k in range(5)],
    vents=["Smoke vent at the stairhead (open shaft roof)",
           "&VENT XB=1.6,5.2, 5.0,10.4, 5.6,5.6, SURF_ID='OPEN' /"],
    obst=[STAIR_OBST],
    door_x1=4.95,
    stairs=True,
    extra_slices=["PBX=4.3"],
)


def stair_outputs():
    """Stations of the research case4_stairs (eye height = tread + 1.5 m), with the layer
    line from the tread to the shaft top and a cross-section across the walking direction."""
    top = 5.6
    out = []
    for tag, (x, y, ze, floor) in {"flight1": (2.5, 5.6, 1.9, 0.4),
                                    "landing": (3.4, 9.5, 3.3, 1.8),
                                    "flight2": (4.3, 7.0, 4.3, 2.8),
                                    "top": (4.3, 5.2, 5.1, 3.6)}.items():
        out += [point(f"VIS_{tag}", "VISIBILITY", x, y, ze),
                point(f"EXT_{tag}", "EXTINCTION COEFFICIENT", x, y, ze)]
        out += layer(tag, x, y, floor, top)
    # Cross-sections (solid step cells inside a window carry no flow)
    out += ["Flight 1 (walking +y)"] + window("flight1", "Y", 5.65, 1.65, 3.35, 0.05, 5.55)
    out += ["Landing, between the flights (walking +x)"] + \
        window("landing", "X", 3.45, 8.65, 10.35, 1.85, 5.55)
    out += ["Flight 2 (walking -y)"] + window("flight2", "Y", 7.05, 3.45, 5.15, 0.05, 5.55)
    out += ["Smoke vent at the top (+z = out)"] + window("vent", "Z", 5.55, 1.65, 5.15, 5.05, 10.35)
    return out


def domain(meshes):
    """XB of the box enclosing all meshes (FDS writes the part inside each mesh)."""
    lo = [min(m[k] for m in meshes) for k in (1, 3, 5)]
    hi = [max(m[k] for m in meshes) for k in (2, 4, 6)]
    return ", ".join(f"{f(a)},{f(b)}" for a, b in zip(lo, hi))


def build(name, c):
    meshes = [mesh(*m) for m in c["meshes"]]
    cells = sum(n for _, n in meshes)
    lines = [f"Generated by fds_work/tools/gen_cases.py: edit that script and regenerate.", "",
             c["header"], "",
             f"Meshes: dx = {DX} m, {len(meshes)} meshes, {cells:,} cells (run with "
             f"{len(meshes)} MPI processes). Only the fluid region is meshed; the walls are the",
             "outer mesh boundaries (INERT).", "",
             f"&HEAD CHID='{name}', TITLE='{c['title']}' /", "",
             "&TIME T_END=300. /", ""]
    lines += [m for m, _ in meshes] + [""]
    for o in c.get("obst", []):
        lines += [o, ""]
    lines += [FIRE, ""] + c["vents"] + [""]
    lines += room_outputs(c["door_x1"]) + [""]
    if c.get("stairs"):
        lines += ["Stairs: eye height = tread + 1.5 m; layer line from the tread to the top."]
        lines += stair_outputs() + [""]
    elif c["stations"]:
        lines += ["Corridor stations at path distance d from the room, on the centerline: eye-height",
                  "point, layer height, and soot/gas flow through the corridor cross-section.",
                  f"Sign of the flows: {c['direction']} (the walking direction).",
                  "Station positions are those of the research case.",
                  "Corridor centerline in plan (x,y [m]), from the room's opening to the exit:",
                  "CENTERLINE: " + "  ".join(f"{x:g},{y:g}" for x, y in c["path"])]
        for s in c["stations"]:
            lines += station(*s)
        lines.append("")
    lines += ["Slices: eye height, and vertical planes through the fire and the room's opening;",
              "temperature with velocity, extinction coefficient (proportional to the soot",
              "density) and visibility."]
    lines += slices(COMMON_SLICES)
    if c["extra_slices"]:
        lines += ["Vertical slices along the other corridor segments / the second flight"]
        lines += slices(c["extra_slices"])
    lines += ["3D temperature over the whole domain (every cell; for the 3D animation)",
              f"&SLCF XB={domain(c['meshes'])}, QUANTITY='TEMPERATURE' /"]
    lines += ["", "&DUMP DT_DEVC=1.0, DT_SLCF=1.0, DT_SL3D=1.0 /", "", "&TAIL /", ""]
    return "\n".join(lines), len(meshes), cells


RUN_SH = """#!/bin/bash
# Run {name} with {n} MPI processes (one per mesh). Usage: bash run.sh
# Generated by fds_work/tools/gen_cases.py. FDS is taken from the NIST bundle in ~/FDS/FDS6
# (set FDSVARS to the bundle's FDS6VARS.sh if it is elsewhere).
#   Linux / WSL2: the bundle's Intel MPI (mpiexec)
#   macOS       : the bundle's Open MPI (mpirun; yield when idle, or the ranks spin)
cd "$(dirname "$0")"
FDSVARS=${{FDSVARS:-$HOME/FDS/FDS6/bin/FDS6VARS.sh}}
[ -f "$FDSVARS" ] && source "$FDSVARS"
export OMP_NUM_THREADS=1        # one thread per MPI process

NPROC={n}
if [ "$(uname)" = "Darwin" ]; then
    ulimit -s 65520 2>/dev/null || true
    mpirun -n $NPROC --mca mpi_yield_when_idle 1 fds {name}.fds
else
    ulimit -s unlimited 2>/dev/null || true
    mpiexec -n $NPROC fds {name}.fds
fi
"""


if __name__ == "__main__":
    out = Path(sys.argv[1])
    for name, c in CASES.items():
        text, n, cells = build(name, c)
        (out / name).mkdir(parents=True, exist_ok=True)
        (out / name / f"{name}.fds").write_text(text)
        (out / name / "run.sh").write_text(RUN_SH.format(name=name, n=n))
        print(f"{name:16s} {n} meshes {cells:8,d} cells")
