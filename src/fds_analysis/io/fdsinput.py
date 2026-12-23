"""A small reader for FDS input files (.fds).

It extracts the namelist groups (&HEAD, &MESH, &OBST, &VENT, &SURF, &DEVC, &SLCF, ...) and their
parameters, so that analyses can take geometry, devices and the burner directly from the input
instead of repeating them by hand. Text outside namelists is ignored, as in FDS. Not supported:
MULT replication, &INIT/&GEOM geometry, and burners defined on OBST faces (see nominal_hrr).
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_GROUP_START = re.compile(r"^[ \t]*&([A-Za-z_]+)", re.M)
_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_]*(?:\([0-9:,\s]*\))?)\s*=")


@dataclass
class Namelist:
    """One namelist record, e.g. group='OBST', params={'XB': [...], 'SURF_ID': 'INERT'}."""

    group: str
    params: dict[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        return self.params.get(key.upper(), default)


def _mask_strings(s: str) -> str:
    """Replace characters inside quoted strings by 'x' so that '=', ',' and '/' there are inert."""
    out, quote = [], None
    for c in s:
        if quote:
            out.append(c if c == quote else "x")
            if c == quote:
                quote = None
        else:
            if c in "'\"":
                quote = c
            out.append(c)
    return "".join(out)


def _blocks(text: str):
    """Yield (group, body) for each namelist; the body ends at the first '/' outside quotes."""
    for m in _GROUP_START.finditer(text):
        group = m.group(1).upper()
        i, quote = m.end(), None
        while i < len(text):
            c = text[i]
            if quote:
                if c == quote:
                    quote = None
            elif c in "'\"":
                quote = c
            elif c == "/":
                break
            i += 1
        yield group, text[m.end():i]
        if group == "TAIL":
            return


def _token(t: str) -> Any:
    if t[0] in "'\"":
        return t[1:-1]
    u = t.upper()
    if u in (".TRUE.", ".T.", "T"):
        return True
    if u in (".FALSE.", ".F.", "F"):
        return False
    rep = re.fullmatch(r"(\d+)\*(.+)", t)
    if rep:
        return [_token(rep.group(2))] * int(rep.group(1))
    if re.fullmatch(r"[+-]?\d+", t):
        return int(t)
    try:
        return float(t.replace("d", "e").replace("D", "e"))
    except ValueError:
        return t


def _value(raw: str, masked: str) -> Any:
    values = []
    for m in re.finditer(r"[^,\s]+", masked):
        v = _token(raw[m.start():m.end()])
        values.extend(v if isinstance(v, list) else [v])
    if not values:
        return None
    return values[0] if len(values) == 1 else values


def _params(body: str) -> dict[str, Any]:
    masked = _mask_strings(body)
    keys = list(_KEY.finditer(masked))
    params = {}
    for k, nxt in zip(keys, keys[1:] + [None]):
        end = nxt.start() if nxt else len(body)
        name = re.sub(r"\s+", "", k.group(1)).upper()
        params[name] = _value(body[k.end():end], masked[k.end():end])
    return params


@dataclass
class FdsInput:
    """Parsed FDS input file."""

    namelists: list[Namelist]
    path: Path | None = None
    text: str = ""

    def all(self, group: str) -> list[Namelist]:
        return [n for n in self.namelists if n.group == group.upper()]

    def tagged_line(self, tag: str) -> str | None:
        """Rest of the first comment line that starts with "TAG:" (outside namelists), or None.

        FDS ignores text outside namelists; generated inputs use such lines to carry facts that
        FDS has no keyword for (e.g. "CENTERLINE: 2.5,5 2.5,35").
        """
        m = re.search(rf"^[ \t]*{re.escape(tag)}:(.*)$", self.text, re.M)
        return m.group(1).strip() if m else None

    @property
    def chid(self) -> str | None:
        head = self.all("HEAD")
        return head[0].get("CHID") if head else None

    @property
    def domain(self) -> list[float]:
        """Bounding box [x0, x1, y0, y1, z0, z1] of all meshes."""
        xbs = [m.get("XB") for m in self.all("MESH")]
        return [min(xb[0] for xb in xbs), max(xb[1] for xb in xbs),
                min(xb[2] for xb in xbs), max(xb[3] for xb in xbs),
                min(xb[4] for xb in xbs), max(xb[5] for xb in xbs)]

    @property
    def surfaces(self) -> dict[str, Namelist]:
        return {s.get("ID"): s for s in self.all("SURF")}

    def nominal_hrr(self) -> float | None:
        """Sum of HRRPUA x area over VENTs whose SURF has HRRPUA [kW] (peak value if ramped).

        Burners applied to OBST faces are not counted; returns None when no VENT burner exists.
        """
        surfs = self.surfaces
        total = 0.0
        for v in self.all("VENT"):
            s = surfs.get(v.get("SURF_ID"))
            xb = v.get("XB")
            if s is None or s.get("HRRPUA") is None or xb is None:
                continue
            sides = sorted([abs(xb[1] - xb[0]), abs(xb[3] - xb[2]), abs(xb[5] - xb[4])])
            area = sides[1] * sides[2]          # a vent is a plane: the two non-zero sides
            total += s.get("HRRPUA") * area
        return total or None


def parse_fds_input(text: str, path: Path | None = None) -> FdsInput:
    return FdsInput([Namelist(g, _params(b)) for g, b in _blocks(text)], path, text)


def read_fds_input(path: str | Path) -> FdsInput:
    path = Path(path)
    return parse_fds_input(path.read_text(errors="replace"), path)
