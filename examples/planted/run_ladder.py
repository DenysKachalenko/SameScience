"""Run the planted known-answer ladder: toydep 1.0 against each later version.

Writes the toydep versions and an envs file per pair, runs `samescience check` for each pair
and compares both the class it reports and its exit code with the answers planted in advance.
Each case starts from an empty work directory, so a stale record cannot pass for a new one.
Exit code 0 only if every case gets its expected class and exit code.

Usage (from the repository root): python examples/planted/run_ladder.py <work_dir>
"""
import json
import pathlib
import shutil
import subprocess
import sys

EXPECTED = {
    "1.0.post1": ("bit-identical", 0),
    "1.1": ("within tolerance", 0),
    "2.0": ("beyond tolerance", 1),
    "3.0": ("structurally different", 1),
}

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
versions = work / "versions"
subprocess.run([sys.executable, "-I", "examples/planted/make_versions.py", str(versions)], check=True)

python = pathlib.Path(sys.executable).as_posix()
failures = 0
for head, (expected_class, expected_exit) in EXPECTED.items():
    envs = work / f"envs_1.0_to_{head}.toml"
    envs.write_text(
        "".join(
            f'[{name}]\nrunner = ["{python}", "-I"]\n'
            f'inventory = ["{{runner}}", "examples/planted/inventory.py"]\n'
            f'[{name}.env_vars]\nTOYDEP_PATH = "{(versions / ver).as_posix()}"\n\n'
            for name, ver in (("base", "1.0"), ("head", head))
        ),
        encoding="utf-8",
    )
    record = work / f"record_1.0_to_{head}.json"
    proc = subprocess.run(
        [sys.executable, "-m", "samescience", "check", "--outputs", "examples/planted/outputs.toml",
         "--tolerances", "examples/planted/tolerances.toml", "--envs", str(envs),
         "--workdir", str(work / f"run_{head}"), "--cwd", ".", "--json", str(record)],
        capture_output=True, text=True, encoding="utf-8", errors="backslashreplace",
    )
    if not record.exists():
        failures += 1
        print(f"toydep 1.0 -> {head:9}  MISMATCH: no record written (exit {proc.returncode}): {proc.stderr.strip()[-300:]}")
        continue
    got = json.loads(record.read_text(encoding="utf-8"))
    changes = got["outputs"]["toydep_summary"]["changes"]
    worst_rel = max((c["rel_diff"] or 0.0 for c in changes if isinstance(c["rel_diff"], float)), default=0.0)
    ok = got["verdict"] == expected_class and proc.returncode == expected_exit
    failures += not ok
    print(f"toydep 1.0 -> {head:9}  expected {expected_class:22} exit {expected_exit}  "
          f"got {got['verdict']:22} exit {proc.returncode}  max rel diff {worst_rel:.3g}  "
          f"{'OK' if ok else 'MISMATCH'}  env: {got['environment_changes']}")
sys.exit(1 if failures else 0)
