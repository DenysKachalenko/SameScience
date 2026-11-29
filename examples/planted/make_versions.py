"""Write the planted 'toydep' dependency in five versions, each with a known effect.

Each version is a module toydep.py with summary(xs) -> dict. Relative to 1.0:
  1.0.post1  same code, new version string        -> expected: bit-identical
  1.1        sums in a different order            -> expected: within tolerance (last bits)
  2.0        std default changes ddof 0 -> 1      -> expected: beyond tolerance (~5e-4 relative)
  3.0        renames the 'std' key to 'stdev'     -> expected: structurally different

Usage: python -I make_versions.py <out_dir>
"""
import pathlib
import sys

COMMON = '''
import math

def _sum(xs):
{sum_body}

def summary(xs, ddof={ddof}):
    n = len(xs)
    mean = _sum(xs) / n
    var = _sum([(x - mean) ** 2 for x in xs]) / (n - ddof)
    return {{"n": n, "mean": mean, "{std_key}": math.sqrt(var)}}
'''

LEFT_TO_RIGHT = "    total = 0.0\n    for x in xs:\n        total += x\n    return total"
RIGHT_TO_LEFT = "    total = 0.0\n    for x in reversed(xs):\n        total += x\n    return total"

VERSIONS = {
    "1.0": dict(sum_body=LEFT_TO_RIGHT, ddof=0, std_key="std"),
    "1.0.post1": dict(sum_body=LEFT_TO_RIGHT, ddof=0, std_key="std"),
    "1.1": dict(sum_body=RIGHT_TO_LEFT, ddof=0, std_key="std"),
    "2.0": dict(sum_body=LEFT_TO_RIGHT, ddof=1, std_key="std"),
    "3.0": dict(sum_body=LEFT_TO_RIGHT, ddof=0, std_key="stdev"),
}

out = pathlib.Path(sys.argv[1])
for version, parts in VERSIONS.items():
    folder = out / version
    folder.mkdir(parents=True, exist_ok=True)
    code = f'"""toydep {version} (planted dependency for SameScience known-answer cases)."""\n'
    code += f'__version__ = "{version}"\n' + COMMON.format(**parts)
    (folder / "toydep.py").write_text(code, encoding="utf-8")
print("wrote", ", ".join(VERSIONS))
