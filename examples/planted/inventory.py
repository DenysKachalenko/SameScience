"""Inventory for the planted environments: print 'toydep==<version>' and the Python version."""
import os
import platform
import sys

sys.path.insert(0, os.environ["TOYDEP_PATH"])
import toydep  # noqa: E402

print(f"toydep=={toydep.__version__}")
print(f"python=={platform.python_version()}")
