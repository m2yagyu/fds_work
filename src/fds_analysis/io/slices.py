"""2D slice (SLCF) output read with fdsreader and merged over all meshes.

fdsreader stores a slice as one subslice per mesh. Slice.to_global() merges the scalar data,
but not the velocity components written with VECTOR=.TRUE., so the merge is done here for both.
"""

from dataclasses import dataclass

import fdsreader
import numpy as np

AXIS_OF_ORIENTATION = {1: "x", 2: "y", 3: "z"}


@dataclass
class Slice2D:
    """A 2D slice merged over all meshes.

    The slice is normal to `normal` at `position` [m]. data has shape (n_t, n_a, n_b), where a, b
    are the in-plane directions `axes`, e.g. ('x', 'z') for a slice at constant y. Coordinates
    are node positions. `vector` holds 'u', 'v', 'w' when the slice was written with VECTOR.
    """

    quantity: str
    unit: str
    normal: str
    position: float
    times: np.ndarray
    axes: tuple[str, str]
    coords: dict[str, np.ndarray]
    data: np.ndarray
    vector: dict[str, np.ndarray]

    def _field(self, component: str | None) -> np.ndarray:
        return self.data if component is None else self.vector[component]

    def time_mean(self, t0: float, t1: float, component: str | None = None) -> np.ndarray:
        """Time average over t0 <= t <= t1 of the scalar (component=None) or of 'u', 'v', 'w'."""
        m = (self.times >= t0) & (self.times <= t1)
        return self._field(component)[m].mean(axis=0)

    def at_time(self, t: float, component: str | None = None) -> np.ndarray:
        """Field at the output time nearest to t."""
        return self._field(component)[np.argmin(np.abs(self.times - t))]


def load_slice(sim: fdsreader.Simulation, quantity: str, axis: str, value: float) -> Slice2D:
    """Load the slice of `quantity` normal to `axis` ('x', 'y' or 'z') nearest to `value` [m]."""
    cands = [s for s in sim.slices
             if s.quantity.name == quantity and AXIS_OF_ORIENTATION.get(s.orientation) == axis]
    if not cands:
        found = sorted({(s.quantity.name, AXIS_OF_ORIENTATION.get(s.orientation))
                        for s in sim.slices})
        raise ValueError(f"no {quantity} slice normal to {axis}; available: {found}")
    slc = min(cands, key=lambda s: abs(getattr(s.extent, f"{axis}_start") - value))
    axes = tuple(d for d in "xyz" if d != axis)

    subs = slc.subslices
    sub_coords = [ss.get_coordinates() for ss in subs]
    coords = {d: np.unique(np.concatenate([c[d] for c in sub_coords])) for d in axes}
    shape = (len(slc.times), len(coords[axes[0]]), len(coords[axes[1]]))
    comps = list(subs[0].vector_data) if subs[0].vector_data else []
    data = np.full(shape, np.nan)
    vector = {k: np.full(shape, np.nan) for k in comps}
    for ss, c in zip(subs, sub_coords):
        ia = np.searchsorted(coords[axes[0]], c[axes[0]])
        ib = np.searchsorted(coords[axes[1]], c[axes[1]])
        idx = (slice(None), ia[:, None], ib[None, :])
        data[idx] = ss.data
        for k in comps:
            vector[k][idx] = ss.vector_data[k]

    return Slice2D(quantity=slc.quantity.name, unit=slc.quantity.unit, normal=axis,
                   position=float(getattr(slc.extent, f"{axis}_start")),
                   times=np.asarray(slc.times), axes=axes, coords=coords, data=data,
                   vector=vector)
