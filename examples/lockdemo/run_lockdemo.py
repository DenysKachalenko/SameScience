"""Lock demo through the command line, modelled on a public environment-update pull request.

The pattern (cited neutrally): tardis-sn/tardis #3596 updated the environment lockfile
(numba 0.61.2 -> 0.65.1, pandas 2.2.3 -> 3.0.3 among others) and, in the same pull request,
widened a test tolerance (rtol 1e-11 -> 2e-11). The maintainers did this openly and two
reviewers approved it. The lock does not forbid that decision; it asks for it to be recorded.

Writes a base tree and one head tree per case into an empty work directory and runs
`samescience lock` on each pair, with the lock configuration read from the base tree.
Exit code 0 only if every case gets its expected outcome.

Usage (from the repository root): python examples/lockdemo/run_lockdemo.py <work_dir>
"""
import pathlib
import shutil
import subprocess
import sys

BASE = {
    "conda-linux-64.lock": "numba==0.61.2\npandas==2.2.3\n",
    "src/spectrum.py": "def luminosity():\n    ...\n",
    "outputs.toml": "[[output]]\nname = 'spectrum'\ncommand = ['{runner}', 'declared_spectrum.py']\n",
    "declared_spectrum.py": "print('{}')\n",
    "tolerances.toml": "[default]\nrtol = 1e-11\natol = 0.0\n",
    "lock.toml": "[lock]\nprotected = ['outputs.toml', 'declared_spectrum.py', 'tolerances.toml', 'lock.toml']\n",
    "blessings/0001.toml": "files = ['tolerances.toml']\nreason = 'initial policy'\napproved_by = 'code-owner'\n",
}
UPDATE = {"conda-linux-64.lock": "numba==0.65.1\npandas==3.0.3\n"}
WIDEN = {"tolerances.toml": "[default]\nrtol = 2e-11\natol = 0.0\n"}
BLESS = {"blessings/0002.toml": (
    "files = ['tolerances.toml']\n"
    "reason = 'environment update moves the spectrum by about 1.05e-11 relative; rtol widened to 2e-11 after review'\n"
    "approved_by = 'code-owner'\n")}
UNPROTECT = {"lock.toml": "[lock]\nprotected = ['outputs.toml']\n"}
REUSE_OLD = {"blessings/0001.toml": BASE["blessings/0001.toml"] + "# touched\n"}

CASES = [  # (name, head changes, strict, expected exit code)
    ("update only", UPDATE, False, 0),
    ("update + widened tolerance, no record", {**UPDATE, **WIDEN}, False, 2),
    ("update + widened tolerance + new bless record", {**UPDATE, **WIDEN, **BLESS}, False, 0),
    ("same, strict mode (record must come separately)", {**UPDATE, **WIDEN, **BLESS}, True, 2),
    ("separate bless change, strict mode", {**WIDEN, **BLESS}, True, 0),
    ("change also edits lock.toml to unprotect itself", {**UPDATE, **WIDEN, **UNPROTECT}, False, 2),
    ("change touches an old bless record instead of adding one", {**UPDATE, **WIDEN, **REUSE_OLD}, False, 2),
]


def write(root: pathlib.Path, files: dict) -> pathlib.Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


MARKER = ".samescience-demo"


def prepare(work: pathlib.Path) -> None:
    """Start from an empty work directory, deleting only one this script created earlier."""
    if pathlib.Path.cwd().resolve().is_relative_to(work):
        sys.exit(f"refusing to use {work}: it contains the current directory")
    if work.exists():
        if any(work.iterdir()) and not (work / MARKER).is_file():
            sys.exit(f"refusing to empty {work}: it is not empty and was not created by this script")
        shutil.rmtree(work)
    work.mkdir(parents=True)
    (work / MARKER).write_text("created by a SameScience demo script; safe to delete\n", encoding="utf-8")


work = pathlib.Path(sys.argv[1]).resolve()
prepare(work)
base = write(work / "base", BASE)
failures = 0
for index, (name, changes, strict, expected) in enumerate(CASES):
    head = write(work / f"head{index}", {**BASE, **changes})
    words = [sys.executable, "-m", "samescience", "lock", "--base", str(base), "--head", str(head),
             "--config", "lock.toml"] + (["--strict"] if strict else [])
    proc = subprocess.run(words, capture_output=True, text=True, encoding="utf-8", errors="backslashreplace")
    ok = proc.returncode == expected
    failures += not ok
    first = (proc.stdout.strip() or proc.stderr.strip()).splitlines()[0]
    print(f"[{'OK' if ok else 'MISMATCH'}] {name}: exit {proc.returncode} (expected {expected})")
    print("    " + first)
sys.exit(1 if failures else 0)
