"""Inventory for a conda environment: every package in conda-meta, including native libraries.

In a conda environment it prints one 'name==version=build' line per package record, sorted, so a
package rebuilt at the same version (for example against a new PROJ) shows up as a change. Native
libraries such as PROJ, GEOS or GDAL appear even when no Python distribution changes; the
interpreter is the 'python' record. Outside a conda environment (no conda-meta folder) it prints
'python==X.Y.Z' and one 'name==version' line per installed Python distribution.
Usage: python -I inventory.py
"""
import importlib.metadata
import json
import pathlib
import platform
import sys

lines = set()
meta = pathlib.Path(sys.prefix) / "conda-meta"
records = sorted(meta.glob("*.json")) if meta.is_dir() else []
if records:
    for record in records:
        data = json.loads(record.read_text(encoding="utf-8"))
        lines.add(f"{data['name'].lower()}=={data['version']}={data.get('build', '')}")
else:
    lines.add(f"python=={platform.python_version()}")
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name")
        if name:
            lines.add(f"{name.lower()}=={dist.version}")
print("\n".join(sorted(lines)))
