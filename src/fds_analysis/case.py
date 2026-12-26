"""All data of one FDS run, loaded lazily from the case directory."""

from functools import cached_property

import fdsreader

from fds_analysis.config import CaseConfig
from fds_analysis.io import (FdsCsv, FdsInput, Slice2D, load_slice, read_fds_csv,
                             read_fds_input)
from fds_analysis.io.slices import AXIS_OF_ORIENTATION


class CaseData:
    def __init__(self, config: CaseConfig):
        self.config = config
        self._slices: dict[tuple, Slice2D] = {}

    def _path(self, suffix: str):
        return self.config.case_dir / f"{self.config.chid}{suffix}"

    @cached_property
    def fds(self) -> FdsInput | None:
        p = self._path(".fds")
        return read_fds_input(p) if p.is_file() else None

    @cached_property
    def hrr(self) -> FdsCsv:
        p = self._path("_hrr.csv")
        if not p.is_file():
            raise FileNotFoundError(f"{p} not found (has the case been run?)")
        return read_fds_csv(p)

    @cached_property
    def devc(self) -> FdsCsv | None:
        p = self._path("_devc.csv")
        return read_fds_csv(p) if p.is_file() else None

    @cached_property
    def devc_quantities(self) -> dict[str, str]:
        """DEVC ID -> QUANTITY from the .fds file, with the SPEC_ID appended when there is one
        (e.g. "MASS FLUX Y (SOOT)"), so that soot and total gas flows are kept apart.
        Empty if there is no .fds file."""
        if self.fds is None:
            return {}
        out = {}
        for d in self.fds.all("DEVC"):
            if d.get("ID"):
                q, spec = d.get("QUANTITY", ""), d.get("SPEC_ID")
                out[d.get("ID")] = f"{q} ({spec})" if spec else q
        return out

    @cached_property
    def sim(self) -> fdsreader.Simulation:
        return fdsreader.Simulation(str(self._path(".smv")))

    @property
    def t_end(self) -> float:
        return float(self.hrr["Time"][-1])

    @property
    def t_avg(self) -> tuple[float, float]:
        """Averaging window; raises ValueError if it does not lie inside the run."""
        t0, t1 = self.config.t_avg or (self.t_end / 2, self.t_end)
        if not 0.0 <= t0 < t1 <= self.t_end + 1e-6:
            raise ValueError(f"averaging window {t0:g}-{t1:g} s is outside the run of "
                             f"{self.config.chid} (0-{self.t_end:g} s); set it with --t-avg")
        return t0, t1

    def slice(self, quantity: str, axis: str, value: float) -> Slice2D:
        key = (quantity, axis, round(float(value), 6))
        if key not in self._slices:
            self._slices[key] = load_slice(self.sim, quantity, axis, value)
        return self._slices[key]

    def volume_quantities(self) -> list[str]:
        """Quantities of the 3D slices in the output (e.g. ["TEMPERATURE"])."""
        out = []
        for s in self.sim.slices:
            if s.type == "3D" and s.quantity.name not in out:
                out.append(s.quantity.name)
        return out

    def planar_slices(self) -> list[dict]:
        """Every 2D slice in the output: {quantity, axis, value, vector}."""
        seen, out = set(), []
        for s in self.sim.slices:
            axis = AXIS_OF_ORIENTATION.get(s.orientation)
            if axis is None:            # 3D slices are not 2D maps
                continue
            value = round(float(getattr(s.extent, f"{axis}_start")), 6)
            key = (s.quantity.name, axis, value)
            if key in seen:
                continue
            seen.add(key)
            out.append({"quantity": s.quantity.name, "axis": axis, "value": value,
                        "vector": bool(s.subslices[0].vector_data)})
        return out
