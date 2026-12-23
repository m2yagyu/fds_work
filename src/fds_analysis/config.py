"""Settings of one run, taken from the FDS input and overridden by command-line arguments.

There is no per-case configuration file: what to analyze is read from the .fds file
(CHID, TITLE, T_END, DEVC, SLCF, OPEN vents). Only choices that are not in the .fds file are
given on the command line:

  chid       which run, if the case directory holds several .fds files
  name       case name in titles and the summary   (default: &HEAD TITLE, else CHID)
  t_avg      averaging window [s]                   (default: second half of the run)
  output_dir where outputs go                       (default: CASE_DIR/figures)
"""

from dataclasses import dataclass
from pathlib import Path

from fds_analysis.io import read_fds_input


@dataclass
class CaseConfig:
    case_dir: Path
    chid: str
    name: str
    output_dir: Path
    t_avg: tuple[float, float] | None = None


def infer_chid(case_dir: Path) -> str:
    """CHID of the single run in case_dir (from the .fds file, else the .smv file)."""
    for pattern in ("*.fds", "*.smv"):
        found = sorted(case_dir.glob(pattern))
        if len(found) == 1:
            return found[0].stem
        if len(found) > 1:
            names = ", ".join(f.stem for f in found)
            raise ValueError(f"several runs in {case_dir} ({names}); choose one with --chid")
    raise ValueError(f"no .fds or .smv file in {case_dir}")


def load_config(case_dir: str | Path, chid: str | None = None, name: str | None = None,
                t_avg: tuple[float, float] | None = None,
                output_dir: str | Path | None = None) -> CaseConfig:
    """Settings of one run; a relative output_dir is taken from the current directory."""
    case_dir = Path(case_dir).resolve()
    if not case_dir.is_dir():
        raise ValueError(f"case directory not found: {case_dir}")
    chid = chid or infer_chid(case_dir)
    if name is None:
        fds_path = case_dir / f"{chid}.fds"
        head = read_fds_input(fds_path).all("HEAD") if fds_path.is_file() else []
        name = (head[0].get("TITLE") if head else None) or chid
    out = Path(output_dir).resolve() if output_dir else case_dir / "figures"
    return CaseConfig(case_dir=case_dir, chid=chid, name=name, output_dir=out,
                      t_avg=tuple(float(t) for t in t_avg) if t_avg is not None else None)
