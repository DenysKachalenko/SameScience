"""The lock: declarations, references and tolerances change only with a recorded decision.

The lock compares two directory trees, base and head: clean exports of the two commits, made
for example with `git worktree add` or `git archive`. Its configuration, the [lock] table of a
TOML file, is always read from the BASE tree, so a change cannot rewrite its own protection.

    [lock]
    protected = ["outputs.toml", "tolerances.toml", "declared_run.py", "references/"]
    bless_dir = "blessings"   # default
    strict = false            # default
    ignore = ["runs/*"]       # paths left out of the comparison; never applied to protected paths

Patterns are fnmatch globs on '/'-separated paths relative to the tree root. Matching is
case-sensitive and '*' also matches '/'. A leading '/' is dropped (paths are already relative to
the root). A pattern ending in '/', or naming a directory, means everything below that
directory. A pattern that equals a path matches it literally. The file holding the [lock] table
is always protected. '.git' entries (directories or the file of a linked worktree) are skipped
at any depth. A symbolic link to a file is compared by its target and, when the target is a file
inside the tree, by that file's content. Links to directories (symbolic links or Windows
junctions) are not supported: unless an ignore pattern leaves them out, the lock stops with a
configuration error, because what lies behind them could change without the lock seeing it.
bless_dir is never ignored and never protected; it must not lie inside a protected directory
(other than the whole tree), and declared code must not read it.

Rules:
- A change that touches a protected path must add a new bless record: a TOML file in bless_dir
  that is absent from base and names every changed protected path, a reason and an approver:

      files = ["tolerances.toml"]
      reason = "pandas 3 changes the default datetime resolution; values re-checked by hand"
      approved_by = "maintainer-handle"

- Bless records are append-only: modifying or deleting a record that exists in base is a
  violation, and so is any problem in an added record.
- Strict mode: a change that touches a protected path may touch nothing else, so references and
  tolerances change in a separate change, never together with code, lockfiles or toolchain.

In CI the approver would be checked against a code-owner review; this prototype only requires
the field to be present.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import pathlib
import re
import tomllib
from dataclasses import dataclass, field
from typing import Any

_LOCK_KEYS = {"protected", "bless_dir", "strict", "ignore"}
_RECORD_FIELDS = ("files", "reason", "approved_by")


class LockConfigError(ValueError):
    """The lock configuration or the trees cannot be used."""


def _normalise(pattern: str) -> str:
    """'\\' -> '/', '.' segments dropped, a leading '/' dropped; '', '.', './', '/' mean the whole
    tree ('*'); a trailing '/' means everything below ('dir/*')."""
    pattern = pattern.replace("\\", "/")
    trailing = pattern.endswith("/") or pattern.endswith("/.") or pattern in (".", "")
    parts = [part for part in pattern.split("/") if part not in ("", ".")]
    if not parts:
        return "*"
    body = "/".join(parts)
    return body + "/*" if trailing else body


def matches(path: str, patterns: list[str]) -> bool:
    """Literal match, fnmatch glob, or (for 'dir/*') the directory entry itself (a symbolic link named
    dir) or a literal directory prefix, so 'refs[v2]/*' works."""
    for pattern in patterns:
        if path == pattern or fnmatch.fnmatchcase(path, pattern):
            return True
        if pattern.endswith("/*") and (path == pattern[:-2] or path.startswith(pattern[:-1])):
            return True
    return False


def _exact_entry(base: pathlib.Path, rel: pathlib.PurePosixPath) -> bool:
    """Every component of rel is listed in its parent exactly as written (case included), none is a
    symbolic link, and the last one is a regular file."""
    current = base
    for part in rel.parts:
        try:
            names = os.listdir(current)
        except OSError:
            return False
        if part not in names:
            return False
        current = current / part
        if current.is_symlink():
            return False
    return current.is_file()


def _string_list(value: Any, what: str, allow_empty: bool = False) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise LockConfigError(f"{what} must be a list of non-empty strings")
    if not value and not allow_empty:
        raise LockConfigError(f"{what} must not be empty")
    for v in value:
        if ".." in v.replace("\\", "/").split("/"):
            raise LockConfigError(f"{what}: {v!r} contains '..'")
    return [_normalise(v.strip()) for v in value]


def load_config(base: pathlib.Path, relative: str) -> dict[str, Any]:
    """Read and validate the [lock] table from base/relative."""
    rel = pathlib.PurePosixPath(relative.replace("\\", "/"))
    windows = pathlib.PureWindowsPath(relative)
    if rel.is_absolute() or windows.is_absolute() or windows.drive or ".." in rel.parts or not rel.parts:
        raise LockConfigError(f"--config must be a path relative to the tree root, got {relative!r}")
    path = base / rel
    if not _exact_entry(base, rel):
        raise LockConfigError(f"lock config {rel} must be a regular file in the base tree {base}, spelled exactly "
                              "as there (same case, no trailing dot or space) and not reached through a symbolic link")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise LockConfigError(f"{rel} in base is not valid TOML: {exc}") from exc
    lock = data.get("lock")
    if not isinstance(lock, dict):
        raise LockConfigError(f"{rel} in base has no [lock] table")
    unknown = set(lock) - _LOCK_KEYS
    if unknown:
        raise LockConfigError(f"unknown keys in [lock]: {', '.join(sorted(unknown))}")
    bless_dir = lock.get("bless_dir", "blessings")
    if not isinstance(bless_dir, str) or not _normalise(bless_dir.strip()).strip("/*"):
        raise LockConfigError("[lock] bless_dir must be a non-empty directory path")
    strict = lock.get("strict", False)
    if not isinstance(strict, bool):
        raise LockConfigError("[lock] strict must be true or false")
    protected = _string_list(lock.get("protected"), "[lock] protected")
    if rel.as_posix() not in protected:
        protected.append(rel.as_posix())  # the lock configuration itself is always protected
    bless = _normalise(bless_dir.strip()).removesuffix("/*")
    probe = bless + "/record.toml"
    inside = [p for p in protected if p != "*" and (matches(probe, [p]) or matches(bless, [p]))]
    if inside:
        raise LockConfigError(f"[lock] bless_dir {bless!r} lies inside protected {inside[0]!r}; "
                              "keep bless records outside protected directories")
    return {
        "path": rel.as_posix(),
        "protected": protected,
        "bless_dir": bless,
        "strict": strict,
        "ignore": _string_list(lock.get("ignore", []), "[lock] ignore", allow_empty=True),
    }


def _is_link(path: pathlib.Path) -> bool:
    """A symbolic link or (on Windows) a junction or other directory reparse point."""
    if path.is_symlink():
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if isjunction is not None and isjunction(path):
        return True
    attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    return bool(attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _walk(root: pathlib.Path) -> dict[str, pathlib.Path]:
    """{relative posix path: path} for every file and link under root, without following links;
    '.git' entries are skipped at any depth; a directory that cannot be listed is an error."""
    def fail(error: OSError) -> None:
        raise LockConfigError(f"cannot list {error.filename}: {error.strerror or error}")

    out: dict[str, pathlib.Path] = {}
    for current, dirs, files in os.walk(root, followlinks=False, onerror=fail):
        here = pathlib.Path(current)
        links = [d for d in dirs if d != ".git" and _is_link(here / d)]
        dirs[:] = [d for d in dirs if d != ".git" and d not in links]
        for name in [f for f in files if f != ".git"] + links:
            out[(here / name).relative_to(root).as_posix()] = here / name
    return out


def _read(path: pathlib.Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise LockConfigError(f"cannot read {path}: {exc.strerror or exc}") from exc


def _digest(root: pathlib.Path, path: pathlib.Path) -> str:
    """Content hash. A link to a directory: 'dirlink:<target>' (rejected later unless ignored). A
    link to a file: its target, plus the content of the file it finally points to inside the tree."""
    if not _is_link(path):
        return hashlib.sha256(_read(path)).hexdigest()
    try:
        target_text = os.readlink(path)
    except OSError:
        target_text = "?"
    try:
        target = path.resolve()
    except OSError:
        return "link:" + target_text
    if target.is_dir():
        return "dirlink:" + target_text
    digest = "link:" + target_text
    if target.is_file() and target.is_relative_to(root.resolve()):
        digest += ":" + hashlib.sha256(_read(target)).hexdigest()
    return digest


def snapshot(root: pathlib.Path) -> dict[str, str]:
    """{relative posix path: digest} for every file and symbolic link under root."""
    return {rel: _digest(root, path) for rel, path in _walk(root).items()}


def _expand_directories(patterns: list[str], paths: set[str]) -> list[str]:
    """A pattern that names a directory, literally or as a glob ('ref?', '*/config'), also covers
    everything below that directory."""
    directories = {"/".join(p.split("/")[:i]) for p in paths for i in range(1, p.count("/") + 1)}
    out = list(patterns)
    for pattern in patterns:
        if pattern == "*" or pattern.endswith("/*"):
            continue
        hits = [d for d in directories if d == pattern or fnmatch.fnmatchcase(d, pattern)]
        out += [d + "/*" for d in sorted(hits)]
    return out


@dataclass
class LockResult:
    ok: bool
    message: str
    protected_changed: list[str] = field(default_factory=list)
    other_changed: list[str] = field(default_factory=list)
    bless_added: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _read_record(head: pathlib.Path, rel: str) -> tuple[dict[str, Any] | None, str | None]:
    if not rel.endswith(".toml"):
        return None, f"{rel}: bless records must be .toml files"
    path = head / rel
    if path.is_symlink() or not path.is_file():
        return None, f"{rel}: bless records must be regular files"
    try:
        record = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
        return None, f"{rel}: cannot be read as TOML ({exc})"
    files = record.get("files")
    if not isinstance(files, list) or not files or not all(isinstance(f, str) and f.strip() for f in files):
        return None, f"{rel}: files must be a non-empty list of paths"
    for key in ("reason", "approved_by"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            return None, f"{rel}: {key} must be a non-empty string"
    record["files"] = [_normalise(f.strip()) for f in files]
    record["_path"] = rel
    return record, None


def check_lock(base: pathlib.Path, head: pathlib.Path, config: dict[str, Any], strict: bool = False) -> LockResult:
    """Apply the lock to the change from the base tree to the head tree."""
    base_all, head_all = snapshot(base), snapshot(head)
    paths = set(base_all) | set(head_all)
    protected = _expand_directories(config["protected"], paths)  # decided before any ignore applies

    prefix = config["bless_dir"] + "/"

    def kept(path: str) -> bool:  # ignore never hides a protected path or a bless record
        return matches(path, protected) or path.startswith(prefix) or not matches(path, config["ignore"])

    base_files = {p: d for p, d in base_all.items() if kept(p)}
    head_files = {p: d for p, d in head_all.items() if kept(p)}
    links = sorted({p for files in (base_files, head_files) for p, d in files.items() if d.startswith("dirlink:")})
    if links:
        raise LockConfigError("links to directories are not supported by the lock (what lies behind them could "
                              f"change unseen): {', '.join(links)}; replace them, or leave them out with ignore")
    changed = sorted(p for p in set(base_files) | set(head_files) if base_files.get(p) != head_files.get(p))
    bless_changed = [p for p in changed if p.startswith(prefix)]
    protected_changed = [p for p in changed if p not in bless_changed and matches(p, protected)]
    other_changed = [p for p in changed if p not in bless_changed and p not in protected_changed]
    warnings = [f"protected pattern {p!r} matches no file in base or head"
                for p in config["protected"] if not any(matches(f, _expand_directories([p], paths)) for f in paths)]

    problems = [f"{p}: existing bless records may not be modified or deleted" for p in bless_changed if p in base_files]
    added = [p for p in bless_changed if p not in base_files]
    records = []
    for rel in added:
        record, problem = _read_record(head, rel)
        if problem:
            problems.append(problem)
        else:
            records.append(record)
    lists = dict(protected_changed=protected_changed, other_changed=other_changed, bless_added=added, warnings=warnings)

    if problems:
        return LockResult(False, "invalid bless records: " + "; ".join(problems), **lists)
    if not protected_changed:
        return LockResult(True, "no protected file changed", **lists)
    covered = {f for record in records for f in record["files"]}
    uncovered = [p for p in protected_changed if p not in covered]
    if uncovered:
        return LockResult(False, f"unrecorded change to protected files: {', '.join(uncovered)} "
                                 "(no added bless record names them)", **lists)
    if (strict or config["strict"]) and other_changed:
        return LockResult(False, "strict mode: protected files may change only in a separate change, "
                                 f"but this change also touches: {', '.join(other_changed)}", **lists)
    reasons = "; ".join(f"{r['_path']} by {r['approved_by'].strip()}: {r['reason'].strip()}" for r in records)
    return LockResult(True, f"protected change recorded ({reasons})", **lists)
