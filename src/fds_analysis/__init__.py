"""Post-processing tools for FDS calculations in fds_work.

Layout:
  io/        readers for .fds input, CSV output and slices
  config.py  run settings from the .fds file and command-line arguments
  defaults.py display conventions per quantity (color ranges, thresholds)
  case.py    CaseData: everything of one case, loaded lazily
  plots/     plotting building blocks
  analyses/  analyses that find where they apply (e.g. doorway flow at OPEN vents)
  animations/ 2D slice movies and 3D Smokeview movies, chosen from the output
  report.py  quick-look figure and numeric summary
  cli.py     command line, run as `python -m fds_analysis`
"""

__version__ = "0.5.0"
