"""Readers for the CSV files written by FDS (*_devc.csv, *_hrr.csv, ...).

FDS CSV files have two header rows: units on the first line, column names on the second.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class FdsCsv:
    """Columns of an FDS CSV file, keyed by column name (e.g. 'Time', 'HRR', a DEVC ID)."""

    data: dict[str, np.ndarray]
    units: dict[str, str]

    def __getitem__(self, name: str) -> np.ndarray:
        return self.data[name]

    def __contains__(self, name: str) -> bool:
        return name in self.data

    @property
    def columns(self) -> list[str]:
        return list(self.data)

    def window_mean(self, column: str, t0: float, t1: float) -> float:
        """Mean of a column over t0 <= Time <= t1."""
        t = self.data["Time"]
        m = (t >= t0) & (t <= t1)
        return float(self.data[column][m].mean())


def read_fds_csv(path: str | Path) -> FdsCsv:
    """Read an FDS CSV file (units row + names row + numeric data)."""
    with open(path) as f:
        units = [u.strip() for u in f.readline().split(",")]
        names = [n.strip() for n in f.readline().split(",")]
    values = np.loadtxt(path, delimiter=",", skiprows=2, ndmin=2)
    data = {name: values[:, j] for j, name in enumerate(names)}
    return FdsCsv(data=data, units=dict(zip(names, units)))
