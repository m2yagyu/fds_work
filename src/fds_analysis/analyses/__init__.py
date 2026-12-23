"""Analyses run by `report`. Each one finds where it applies from the .fds file and the output,
so no per-case settings are needed.

To add an analysis, write find_xxx(data) -> list of keyword dicts and xxx(data, **kw) ->
AnalysisResult, and add the pair to ANALYSES.
"""

from fds_analysis.analyses.base import AnalysisResult
from fds_analysis.analyses.doorway import doorway_flow, find_doorways

ANALYSES = [
    (find_doorways, doorway_flow),
]


def run_all(data) -> list[AnalysisResult]:
    results = []
    for find, run in ANALYSES:
        for kw in find(data):
            results.append(run(data, **kw))
    return results


__all__ = ["AnalysisResult", "ANALYSES", "run_all", "doorway_flow", "find_doorways"]
