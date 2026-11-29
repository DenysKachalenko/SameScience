"""Register an unpacked cfgrib source tree in a venv without building it.

Equivalent of an editable install, done by hand to avoid downloading build tools
(setuptools, setuptools-scm). Writes into the venv's site-packages only:
  - cfgrib_src.pth            -> adds the source directory to sys.path
  - cfgrib-<ver>.dist-info/   -> METADATA and the entry points from cfgrib's setup.py
The source tree itself is not modified. Works with the Windows venv layout (Lib/site-packages)
and the POSIX one (lib/pythonX.Y/site-packages).

Usage: python -I register_source.py <venv_dir> <source_dir> <version>
"""
import pathlib
import sys

venv = pathlib.Path(sys.argv[1]).resolve()
src = pathlib.Path(sys.argv[2]).resolve()
version = sys.argv[3]

candidates = [venv / "Lib" / "site-packages", *sorted(venv.glob("lib/python*/site-packages"))]
sites = [c for c in candidates if c.is_dir()]
if len(sites) != 1:
    sys.exit(f"expected exactly one site-packages under {venv}, found {[str(s) for s in sites]}")
site = sites[0]
if not (src / "cfgrib" / "__init__.py").is_file():
    sys.exit(f"no cfgrib package under {src}")

(site / "cfgrib_src.pth").write_text(str(src) + "\n", encoding="utf-8")

info = site / f"cfgrib-{version}.dist-info"
info.mkdir(exist_ok=True)
(info / "METADATA").write_text(
    f"Metadata-Version: 2.1\nName: cfgrib\nVersion: {version}\n", encoding="utf-8"
)
# Copied from cfgrib setup.py (commit 5fb742c), entry_points.
(info / "entry_points.txt").write_text(
    "[console_scripts]\ncfgrib = cfgrib.__main__:cfgrib_cli\n\n"
    "[xarray.backends]\ncfgrib = cfgrib.xarray_plugin:CfGribBackend\n",
    encoding="utf-8",
)
(info / "top_level.txt").write_text("cf2cdm\ncfgrib\n", encoding="utf-8")
(info / "INSTALLER").write_text("register_source.py\n", encoding="utf-8")
print(f"registered {src} in {site}")
