"""Command line: python -m fds_analysis <command> CASE_DIR [options].

  quicklook CASE_DIR   figures in OUT_DIR/quicklook/ (one per DEVC quantity and per slice
                       plane) and summary
  report CASE_DIR      quicklook plus the analyses that apply to the run (e.g. doorway flow)
  animate CASE_DIR     MP4 animations of the slices (2D) and of the smoke (3D)
  compare CASE_DIR...  several runs together: the fire room alone in detail, and smoke
                       arrival and soot transport along the corridor (see compare.py)

Everything is read from the .fds file and the FDS output; there is no per-case settings file.
Options: --chid (several runs in one folder), --name, --t-avg, --out-dir.
"""

import argparse
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from fds_analysis.analyses import run_all
from fds_analysis.animations import available_animations, run_animation
from fds_analysis.case import CaseData
from fds_analysis.config import load_config
from fds_analysis.report import quicklook_figures, summary


def _parser():
    p = argparse.ArgumentParser(prog="python -m fds_analysis",
                                description="Post-processing of FDS runs.")
    sub = p.add_subparsers(dest="command", required=True)
    for cmd, help_ in [("quicklook", "figures per DEVC quantity and slice plane, and summary"),
                       ("report", "quicklook plus the analyses that apply to the run"),
                       ("animate", "MP4 animations (2D slices, 3D smoke)")]:
        s = sub.add_parser(cmd, help=help_)
        s.add_argument("case_dir", help="case directory (FDS input and output)")
        s.add_argument("--chid", help="which run (.fds name without extension), if several")
        s.add_argument("--name", help="case name in titles (default: &HEAD TITLE, else CHID)")
        s.add_argument("--t-avg", nargs=2, type=float, metavar=("T0", "T1"),
                       help="averaging window [s] (default: second half of the run)")
        s.add_argument("--out-dir", help="output directory (default: CASE_DIR/figures)")
        if cmd == "animate":
            s.add_argument("--list", action="store_true", help="list the animations and exit")
            s.add_argument("--only", action="append", metavar="NAME",
                           help="make only this animation (repeatable; see --list)")
            s.add_argument("--t", nargs=2, type=float, metavar=("T0", "T1"),
                           help="time range shown [s] (default: whole run)")
            s.add_argument("--dt", type=float, help="time between frames [s] (default: <=240 frames)")
            s.add_argument("--fps", type=float, default=12, help="frames per second (default 12)")
    s = sub.add_parser("compare", help="several runs together (room in detail, corridor transport)")
    s.add_argument("case_dirs", nargs="+", metavar="CASE_DIR",
                   help="case directories, in the order of the legends and colors")
    s.add_argument("--names", nargs="+", metavar="NAME",
                   help="labels in the figures, one per case (default: &HEAD TITLE)")
    s.add_argument("--t-avg", nargs=2, type=float, metavar=("T0", "T1"),
                   help="averaging window [s] for all runs (default: second half of the first)")
    s.add_argument("--out-dir", help="output directory (default: <parent of the cases>/compare)")
    return p


def _print_summary(s: dict):
    t0, t1 = s["t_avg_s"]
    print(f"{s['name']} ({s['chid']}): t_end = {s['t_end_s']:.1f} s, "
          f"means over {t0:.0f}-{t1:.0f} s")
    h = s["hrr_kW"]
    nominal = f" (nominal {h['nominal_from_fds']:.1f})" if h["nominal_from_fds"] else ""
    print(f"  HRR {h['mean']:.1f} kW{nominal}")
    e = s["energy_budget_kW"]
    if "Q_TOTAL" in e and "Q_ENTH" in e:
        print(f"  energy check: Q_TOTAL {e['Q_TOTAL']:.2f} vs Q_ENTH {e['Q_ENTH']:.2f} kW")
    for k, v in s.get("devc_mean", {}).items():
        print(f"  {k}: {v['value']:.4g} {v['unit']}")


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.3g}"
    if isinstance(v, list):
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    return str(v)


def _animate(data, args):
    specs = available_animations(data)
    names = [s["name"] for s in specs]
    if args.list or not specs:
        print("\n".join(f"  {s['name']:32s} {s['type']}" for s in specs) or "  (none)")
        return
    if args.only:
        unknown = set(args.only) - set(names)
        if unknown:
            sys.exit(f"fds_analysis: no animation named {sorted(unknown)}; available: {names}")
        specs = [s for s in specs if s["name"] in args.only]
    options = {"t": args.t, "dt": args.dt, "fps": args.fps}
    for spec in specs:
        print(f"  [{spec['name']}] {spec['type']} ...", flush=True)
        try:
            out = run_animation(data, spec, data.config.output_dir, **options)
        except (ValueError, FileNotFoundError, RuntimeError) as e:
            sys.exit(f"fds_analysis: {e}")
        print(f"  wrote {out}")


def main(argv=None):
    args = _parser().parse_args(argv)
    if args.command == "compare":
        from fds_analysis.compare import compare
        try:
            compare(args.case_dirs, names=args.names, t_avg=args.t_avg, out_dir=args.out_dir)
        except (ValueError, FileNotFoundError) as e:
            sys.exit(f"fds_analysis: {e}")
        return
    try:
        cfg = load_config(args.case_dir, chid=args.chid, name=args.name,
                          t_avg=tuple(args.t_avg) if args.t_avg else None,
                          output_dir=args.out_dir)
        data = CaseData(cfg)
        data.t_avg
    except (ValueError, FileNotFoundError) as e:
        sys.exit(f"fds_analysis: {e}")

    if args.command == "animate" and args.list:
        _animate(data, args)
        return
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    if args.command == "animate":
        _animate(data, args)
        return

    prefix = cfg.output_dir / cfg.chid
    ql_dir = cfg.output_dir / "quicklook"
    ql_dir.mkdir(exist_ok=True)
    figures = quicklook_figures(data)
    for name, fig in figures:
        fig.savefig(ql_dir / f"{cfg.chid}_{name}.png", dpi=130)
        plt.close(fig)
    s = summary(data)
    _print_summary(s)
    written = [f"{ql_dir}/{cfg.chid}_*.png ({len(figures)} figures)"]

    if args.command == "report":
        s["analyses"] = {}
        for res in run_all(data):
            s["analyses"][res.name] = res.metrics
            print(f"  [{res.name}] " + ", ".join(f"{k} = {_fmt(v)}"
                                                 for k, v in res.metrics.items()))
            if res.figure is not None:
                res.figure.savefig(f"{prefix}_{res.name}.png", dpi=130)
                plt.close(res.figure)
                written.append(f"{prefix}_{res.name}.png")

    with open(f"{prefix}_summary.json", "w") as f:
        json.dump(s, f, indent=2, ensure_ascii=False)
    written.append(f"{prefix}_summary.json")
    for w in written:
        print(f"  wrote {w}")


if __name__ == "__main__":
    main()
