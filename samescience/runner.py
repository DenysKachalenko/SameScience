"""Run declared outputs and environment inventories in a base and a head environment.

An environment is described by a runner (the command prefix that executes code in it, for
example a venv's python or `julia --project=DIR`), optional environment variables and an
optional inventory command that prints installed packages and toolchain versions, one per line.

A declared output is a command whose standard output is one JSON document. Tokens in the
command are expanded: an argument that is exactly "{runner}" becomes the runner's words;
"{workdir}" (anywhere inside an argument) becomes a directory that is emptied before every run
of this output in this environment; "{env}" becomes "base" or "head". A relative runner path
that contains a directory separator is made absolute against the working directory (--cwd);
symbolic links are not followed, so a venv's interpreter link keeps pointing into the venv.
"""

from __future__ import annotations

import json
import locale
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
from typing import Any

from .classify import JsonFloat

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def valid_name(name: object) -> bool:
    """Output names: ASCII letters and digits, then '_' or '-'; not a Windows device name."""
    return isinstance(name, str) and NAME_RE.fullmatch(name) is not None and name.lower() not in _RESERVED
_GRACE = 10.0  # seconds to collect output after killing a timed-out process tree


def _runner_words(env: dict[str, Any], cwd: pathlib.Path) -> list[str]:
    """The runner with an absolute program path: a path with a separator is made absolute against
    cwd (links not followed); a bare name is looked up in this environment's PATH (its env_vars)."""
    words = list(env["runner"])
    first = words[0]
    if os.path.isabs(first):
        return words
    if "/" in first or "\\" in first:
        words[0] = os.path.abspath(os.path.join(cwd, first))  # no resolve(): keep venv symlinks
        return words
    found = shutil.which(first, path=_process_env(env).get("PATH", os.defpath))
    if found:
        words[0] = os.path.abspath(found)
    return words


def expand(command: list[str], env: dict[str, Any], workdir: pathlib.Path, name: str,
           cwd: pathlib.Path) -> list[str]:
    words: list[str] = []
    for token in command:
        if token == "{runner}":
            words.extend(_runner_words(env, cwd))
        else:
            words.append(token.replace("{workdir}", str(workdir)).replace("{env}", name))
    return words


def _process_env(env: dict[str, Any]) -> dict[str, str]:
    merged = dict(os.environ)
    merged.update({k: str(v) for k, v in env.get("env_vars", {}).items()})
    return merged


def decode_with(data: bytes) -> tuple[str, str] | None:
    """Decode a child's stdout without losing information: UTF-8, else the locale encoding.
    Returns (text, encoding) or None."""
    for encoding in ("utf-8", locale.getencoding()):  # getencoding ignores Python's UTF-8 mode
        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    return None


def decode_strict(data: bytes) -> str | None:
    decoded = decode_with(data)
    return None if decoded is None else decoded[0]


def _kill_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_process(words: list[str], cwd: pathlib.Path, env: dict[str, str], timeout: float) -> dict[str, Any]:
    """Run a command; return {"returncode", "stdout" (bytes), "stderr" (bytes)} or {"error": text}."""
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(words, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env, **kwargs)
    except (OSError, ValueError) as exc:
        return {"error": f"could not start {words[0]!r}: {exc}"}
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=_GRACE)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = b"", b""
        return {"error": f"timed out after {timeout:g} s", "stdout": out or b"", "stderr": err or b""}
    return {"returncode": proc.returncode, "stdout": out, "stderr": err}


def fresh_workdir(root: pathlib.Path, env_name: str, output_name: str) -> pathlib.Path:
    """Empty and recreate root/env_name/output_name; refuse anything that leaves root."""
    if not valid_name(output_name):
        raise ValueError(f"invalid output name {output_name!r}")
    root = root.resolve()
    workdir = (root / env_name / output_name).resolve()
    if root not in workdir.parents:
        raise ValueError(f"workdir {workdir} is outside {root}")
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)
    return workdir


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A JSON object with a repeated key is rejected: json would silently keep only the last value."""
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r} in a JSON object")
        out[key] = value
    return out


def run_output(output: dict[str, Any], env: dict[str, Any], name: str, root: pathlib.Path,
               cwd: pathlib.Path) -> dict[str, Any]:
    """Run one declared output in one environment; return {"result": data} or {"error": text}."""
    workdir = fresh_workdir(root, name, output["name"])
    words = expand(output["command"], env, workdir, name, cwd)
    proc = run_process(words, cwd, _process_env(env), float(output.get("timeout", 3600)))
    stdout, stderr = proc.get("stdout", b""), proc.get("stderr", b"")
    (workdir / "stdout.bin").write_bytes(stdout)
    (workdir / "stderr.txt").write_text(stderr.decode("utf-8", "backslashreplace"), encoding="utf-8")
    if "error" in proc:
        return {"error": proc["error"], "command": words}
    if proc["returncode"] != 0:
        tail = stderr.decode("utf-8", "backslashreplace").strip().splitlines()[-1:] or ["(no stderr)"]
        return {"error": f"exit code {proc['returncode']}: {tail[0]}", "command": words}
    decoded = decode_with(stdout)
    if decoded is None:
        return {"error": "stdout is neither UTF-8 nor the locale encoding", "command": words}
    text, encoding = decoded
    try:
        result = json.loads(text, parse_float=JsonFloat, parse_constant=JsonFloat,
                            object_pairs_hook=_no_duplicate_keys)
        return {"result": result, "command": words, "encoding": encoding}
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        return {"error": f"stdout is not one JSON document this tool can read: {exc}", "command": words}


def run_inventory(env: dict[str, Any], name: str, cwd: pathlib.Path) -> dict[str, Any] | None:
    """Run the environment's inventory command: {"lines": [...]} or {"error": text}; None if not declared."""
    command = env.get("inventory")
    if not command:
        return None
    words = expand(command, env, cwd, name, cwd)
    proc = run_process(words, cwd, _process_env(env), 600.0)
    if "error" in proc:
        return {"error": proc["error"]}
    if proc["returncode"] != 0:
        return {"error": f"exit code {proc['returncode']}"}
    text = decode_strict(proc["stdout"])
    if text is None:
        return {"error": "inventory output is neither UTF-8 nor the locale encoding"}
    return {"lines": sorted(line.strip() for line in text.splitlines() if line.strip())}


def split_requirement(line: str) -> tuple[str, str]:
    """Split one inventory line into (key, version).

    'name==1.2' and 'name @ url' split at the separator; '-e ...#egg=name' is keyed by the egg
    name; any other line, including '#' comment lines, is its own key with an empty version
    (compared as a whole line).
    """
    if line.startswith("#"):
        return line, ""
    if line.startswith("-e "):
        match = re.search(r"[#&]egg=([^&#\s]+)", line)
        return (f"-e {match.group(1).lower()}", line) if match else (line, "")
    for sep in ("==", " @ "):
        if sep in line:
            name, _, version = line.partition(sep)
            return name.strip().lower(), version.strip()
    return line, ""


def _as_dict(lines: list[str]) -> dict[str, str]:
    pairs = [split_requirement(line) for line in lines]
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):  # ambiguous keys: compare whole lines instead
        return {line: "" for line in lines}
    return dict(pairs)


def diff_inventory(base: dict[str, Any] | None, head: dict[str, Any] | None) -> list[str]:
    """Human-readable changes between two inventories; inventory failures are reported, not hidden."""
    if base is None and head is None:
        return []
    problems = [f"inventory failed in {name}: {inv['error']}"
                for name, inv in (("base", base), ("head", head)) if inv is not None and "error" in inv]
    if problems or base is None or head is None:
        return problems or ["inventory declared in only one environment"]
    old, new = _as_dict(base["lines"]), _as_dict(head["lines"])
    changes = []
    for key in sorted(set(old) | set(new)):
        if key not in new:
            changes.append(f"{key} {old[key]}".strip() + " (removed)")
        elif key not in old:
            changes.append(f"{key} {new[key]}".strip() + " (added)")
        elif old[key] != new[key]:
            changes.append(f"{key} {old[key]} -> {new[key]}")
    return changes
