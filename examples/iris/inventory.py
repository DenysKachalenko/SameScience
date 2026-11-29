"""Inventory for a conda environment: every package in conda-meta, including native libraries.

Prints 'python==X.Y.Z' and one 'name==version' line per package, sorted. Native libraries such as
PROJ, GEOS or GDAL appear here even when no Python distribution changes. Outside a conda
environment (no conda-meta folder) it falls back to the installed Python distributions.
Usage: python -I inventory.py
"""
import importlib.metadata
import json
import pathlib
import platform
import sys

lines = {f"python=={platform.python_version()}"}
meta = pathlib.Path(sys.prefix) / "conda-meta"
records = sorted(meta.glob("*.json")) if meta.is_dir() else []
if records:
    for record in records:
        data = json.loads(record.read_text(encoding="utf-8"))
        lines.add(f"{data['name'].lower()}=={data['version']}")
else:
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name")
        if name:
            lines.add(f"{name.lower()}=={dist.version}")
print("\n".join(sorted(lines)))
