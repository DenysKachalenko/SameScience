"""Declared output for the planted cases: summary statistics of a fixed data set via toydep.

The toydep version comes from the TOYDEP_PATH environment variable (the environment's runner
runs Python in isolated mode, so PYTHONPATH is not used).

Usage: python -I declared_stats.py
"""
import json
import os
import sys

sys.path.insert(0, os.environ["TOYDEP_PATH"])
import toydep  # noqa: E402

data = [i * 0.1 + 1.0 / (i + 1) for i in range(1000)]
print(json.dumps(toydep.summary(data)))
