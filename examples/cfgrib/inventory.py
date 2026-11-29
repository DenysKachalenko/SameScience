"""Inventory for a Python environment: the interpreter version and every installed distribution.

Prints 'python==X.Y.Z' and one 'name==version' line per distribution, sorted.
Usage: python -I inventory.py
"""
import importlib.metadata
import platform

lines = {f"python=={platform.python_version()}"}
for dist in importlib.metadata.distributions():
    name = dist.metadata.get("Name")
    if name:
        lines.add(f"{name.lower()}=={dist.version}")
print("\n".join(sorted(lines)))
