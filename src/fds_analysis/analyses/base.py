from dataclasses import dataclass, field
from typing import Any

from matplotlib.figure import Figure


@dataclass
class AnalysisResult:
    name: str                                   # used in output file names
    metrics: dict[str, Any] = field(default_factory=dict)
    figure: Figure | None = None
