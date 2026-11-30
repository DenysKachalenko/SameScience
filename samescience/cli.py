"""Command line: `python -m samescience check ...` and `python -m samescience lock ...`.

Exit codes: 0 = every declared result bit-identical or within tolerance (lock satisfied);
1 = a declared result moved beyond tolerance, changed shape or failed; 2 = the lock is violated;
3 = configuration or usage error (nothing was judged); 4 = internal error of this tool.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import tomllib
import traceback
from decimal import Decimal
from typing import Any

from .classify import BIT_IDENTICAL, WITHIN, compare_runs, worst
from .lock import LockConfigError, check_lock, load_config
from .report import render, render_lock
from .runner import diff_inventory, run_inventory, run_output, valid_name

EXIT_OK, EXIT_MOVED, EXIT_LOCK, EXIT_CONFIG, EXIT_INTERNAL = 0, 1, 2, 3, 4


class ConfigError(ValueError):
    """A configuration file cannot be used."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # usage errors are configuration errors, not "lock violated"
        self.print_usage(sys.stderr)
        self.exit(EXIT_CONFIG, f"{self.prog}: error: {message}\n")


def _load(path: str, what: str) -> dict[str, Any]:
    try:
        with open(path, "rb") as handle:
            return tomllib.load(handle)
    except OSError as exc:
        raise ConfigError(f"cannot read {what} file {path}: {exc.strerror or exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{what} file {path} is not valid TOML: {exc}") from exc


def _number(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ConfigError(f"{what} must be a finite number >= 0")
    return float(value)


def _string_list(value: Any, what: str) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{what} must be a non-empty list of strings")
    return value


def validate_outputs(data: dict[str, Any]) -> list[dict[str, Any]]:
    unknown = set(data) - {"output", "lock"}
    if unknown:
        raise ConfigError(f"outputs file: unknown top-level keys {', '.join(sorted(unknown))} "
                          "(declared outputs are [[output]] tables)")
    outputs = data.get("output")
    if not isinstance(outputs, list) or not outputs:
        raise ConfigError("outputs file declares no [[output]]")
    names = set()
    for index, output in enumerate(outputs):
        if not isinstance(output, dict):
            raise ConfigError(f"[[output]] #{index + 1} is not a table")
        name = output.get("name")
        if not valid_name(name):
            raise ConfigError(f"[[output]] #{index + 1}: name {name!r} must be ASCII letters and digits, "
                              "then letters, digits, '_' or '-', and not a Windows device name")
        if name in names:
            raise ConfigError(f"[[output]] name {name!r} is declared twice")
        names.add(name)
        _string_list(output.get("command"), f"[[output]] {name}: command")
        if "timeout" in output and _number(output["timeout"], f"[[output]] {name}: timeout") == 0:
            raise ConfigError(f"[[output]] {name}: timeout must be > 0")
        unknown = set(output) - {"name", "command", "timeout"}
        if unknown:
            raise ConfigError(f"[[output]] {name}: unknown keys {', '.join(sorted(unknown))}")
    return outputs


def _rules(value: Any, where: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"{where}.rules must be an array of tables ([[{where}.rules]])")
    for rule in value:
        if not isinstance(rule, dict) or not isinstance(rule.get("pattern"), str) or not rule["pattern"]:
            raise ConfigError(f"every [[{where}.rules]] needs a non-empty string 'pattern'")
        unknown = set(rule) - {"pattern", "rtol", "atol"}
        if unknown:
            raise ConfigError(f"[[{where}.rules]] {rule['pattern']!r}: unknown keys {', '.join(sorted(unknown))}")
        for key in ("rtol", "atol"):
            if key in rule:
                _number(rule[key], f"[[{where}.rules]] {rule['pattern']!r}: {key}")
    return value


def _scalars(table: dict[str, Any], where: str) -> dict[str, float]:
    unknown = set(table) - {"rtol", "atol", "rules"}
    if unknown:
        raise ConfigError(f"[{where}]: unknown keys {', '.join(sorted(unknown))}")
    return {k: _number(table[k], f"[{where}] {k}") for k in ("rtol", "atol") if k in table}


def validate_tolerances(data: dict[str, Any], names: set[str]) -> dict[str, Any]:
    unknown = set(data) - {"default", "output"}
    if unknown:
        raise ConfigError(f"tolerances file: unknown tables {', '.join(sorted(unknown))}")
    default = data.get("default", {})
    if not isinstance(default, dict):
        raise ConfigError("[default] must be a table")
    _scalars(default, "default")
    _rules(default.get("rules"), "default")
    per_output = data.get("output", {})
    if not isinstance(per_output, dict):
        raise ConfigError("[output.NAME] entries must be tables")
    for name, table in per_output.items():
        if name not in names:
            raise ConfigError(f"[output.{name}] does not match any declared output")
        if not isinstance(table, dict):
            raise ConfigError(f"[output.{name}] must be a table")
        _scalars(table, f"output.{name}")
        _rules(table.get("rules"), f"output.{name}")
    return data


def validate_envs(data: dict[str, Any]) -> dict[str, Any]:
    for name in ("base", "head"):
        env = data.get(name)
        if not isinstance(env, dict):
            raise ConfigError(f"envs file needs a [{name}] table")
        _string_list(env.get("runner"), f"[{name}] runner")
        if "inventory" in env:
            _string_list(env["inventory"], f"[{name}] inventory")
        env_vars = env.get("env_vars", {})
        if not isinstance(env_vars, dict) or not all(isinstance(v, (str, int, float)) for v in env_vars.values()):
            raise ConfigError(f"[{name}.env_vars] must map names to strings")
        for key, value in env_vars.items():
            if not key or "=" in key or "\0" in key or "\0" in str(value):
                raise ConfigError(f"[{name}.env_vars]: invalid variable {key!r}")
        unknown = set(env) - {"runner", "inventory", "env_vars"}
        if unknown:
            raise ConfigError(f"[{name}]: unknown keys {', '.join(sorted(unknown))}")
    return data


def policy_for(tolerances: dict[str, Any], output: str) -> dict[str, Any]:
    """Merge the policy for one output. Precedence, lowest to highest:
    [default] rtol/atol < [[default.rules]] < [output.NAME] rtol/atol < [[output.NAME.rules]].
    """
    default = tolerances.get("default", {})
    specific = tolerances.get("output", {}).get(output, {})
    rules = list(default.get("rules", []))
    scalars = {k: specific[k] for k in ("rtol", "atol") if k in specific}
    if scalars:
        rules.append({"pattern": "*", **scalars})
    rules += list(specific.get("rules", []))
    return {"rtol": default.get("rtol", 0.0), "atol": default.get("atol", 0.0), "rules": rules}


def _plain(value: Any) -> Any:
    """Make the record strict JSON: non-finite floats become the strings 'inf', '-inf', 'nan'."""
    if isinstance(value, float) and not math.isfinite(value):
        text = getattr(value, "text", None)  # a JSON number beyond the double range keeps its text
        if text is not None:
            return text
        return "nan" if math.isnan(value) else ("inf" if value > 0 else "-inf")
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (bytes, pathlib.Path, Decimal)):
        return str(value)
    return value


def _text(value: Any) -> Any:
    """The number as written, for the record (a float alone would lose digits beyond a double)."""
    return getattr(value, "text", None)


def _check_ancestors(flag: str, target: pathlib.Path) -> None:
    for parent in target.absolute().parents:
        if parent.exists():
            if not parent.is_dir():
                raise ConfigError(f"{flag} {target}: {parent} is not a directory")
            return


def _prepare_outputs(args: argparse.Namespace) -> None:
    """Create --workdir and check that --report and --json can be written, before anything runs."""
    try:
        pathlib.Path(args.workdir).mkdir(parents=True, exist_ok=True)
        for target in (args.report, args.json):
            if target:
                path = pathlib.Path(target)
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "a", encoding="utf-8"):
                    pass
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot prepare the output paths: {exc}") from exc


def write_record(path: str, record: dict[str, Any]) -> None:
    pathlib.Path(path).write_text(json.dumps(_plain(record), indent=1, allow_nan=False), encoding="utf-8")


def write_report(path: str, markdown: str) -> None:
    pathlib.Path(path).write_text(markdown, encoding="utf-8")


def _emit(text: str) -> None:
    """Print without ever failing on characters the console encoding lacks."""
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is not None:
        sys.stdout.flush()
        buffer.write(text.encode("utf-8", "backslashreplace"))
        buffer.flush()
    else:
        sys.stdout.write(text)


def cmd_check(args: argparse.Namespace) -> int:
    try:
        outputs = validate_outputs(_load(args.outputs, "outputs"))
        tolerances = validate_tolerances(_load(args.tolerances, "tolerances"), {o["name"] for o in outputs})
        envs = validate_envs(_load(args.envs, "envs"))
        cwd = pathlib.Path(args.cwd).resolve()
        if not cwd.is_dir():
            raise ConfigError(f"--cwd {args.cwd} is not a directory")
        if not args.workdir or pathlib.Path(args.workdir).is_file():
            raise ConfigError(f"--workdir {args.workdir!r} must be a directory path")
        for flag, target in (("--report", args.report), ("--json", args.json)):
            if target is not None and (not target or pathlib.Path(target).is_dir()):
                raise ConfigError(f"{flag} {target!r} must be a file path")
        for flag, target in (("--workdir", args.workdir), ("--report", args.report), ("--json", args.json)):
            if target:
                _check_ancestors(flag, pathlib.Path(target))
        _prepare_outputs(args)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    root = pathlib.Path(args.workdir).resolve()

    rows, record = [], {"outputs": {}}
    for output in outputs:
        base = run_output(output, envs["base"], "base", root, cwd)
        head = run_output(output, envs["head"], "head", root, cwd)
        comp = compare_runs(base, head, policy_for(tolerances, output["name"]))
        rows.append((output["name"], comp))
        record["outputs"][output["name"]] = {
            "class": comp.cls, "note": comp.note, "errors": comp.errors, "base": base, "head": head,
            "changes": [{"path": c.path, "base": c.base, "head": c.head, "base_text": _text(c.base),
                         "head_text": _text(c.head), "class": c.cls,
                         "abs_diff": c.abs_diff, "rel_diff": c.rel_diff} for c in comp.changes],
        }

    inventories = (run_inventory(envs["base"], "base", cwd), run_inventory(envs["head"], "head", cwd))
    env_changes = None if inventories == (None, None) else diff_inventory(*inventories)
    verdict = worst([comp.cls for _, comp in rows])
    record.update({"verdict": verdict, "environment_changes": env_changes})
    markdown = render(verdict, rows, env_changes)
    if args.json:  # the record first: it holds everything, so it should survive a failing report write
        write_record(args.json, record)
    if args.report:
        write_report(args.report, markdown)
    _emit(markdown)
    return EXIT_OK if verdict in (BIT_IDENTICAL, WITHIN) else EXIT_MOVED


def cmd_lock(args: argparse.Namespace) -> int:
    base, head = pathlib.Path(args.base), pathlib.Path(args.head)
    try:
        if not args.base or not args.head:
            raise LockConfigError("--base and --head must not be empty")
        for flag, tree in (("--base", base), ("--head", head)):
            if not tree.is_dir():
                raise LockConfigError(f"{flag} {tree} is not a directory")
        b, h = base.resolve(), head.resolve()
        if b == h or b.is_relative_to(h) or h.is_relative_to(b):
            raise LockConfigError("--base and --head must be two separate trees, neither inside the other")
        config = load_config(base, args.config)
        result = check_lock(base, head, config, strict=args.strict)
    except LockConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    _emit(render_lock(result) + "\n")
    return EXIT_OK if result.ok else EXIT_LOCK


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="samescience", description="Know whether a dependency or toolchain update "
                                                     "changed your results.")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    check = sub.add_parser("check", help="re-run declared outputs in base and head and classify")
    check.add_argument("--outputs", required=True, help="declared outputs (TOML)")
    check.add_argument("--tolerances", required=True, help="tolerance policy (TOML)")
    check.add_argument("--envs", required=True, help="base and head environments (TOML)")
    check.add_argument("--workdir", required=True, help="where each run writes its files")
    check.add_argument("--cwd", default=".", help="working directory for the commands")
    check.add_argument("--report", help="write the Markdown report here")
    check.add_argument("--json", help="write the full record here (strict JSON)")
    check.set_defaults(func=cmd_check)

    lock = sub.add_parser("lock", help="check that protected files change only with a bless record")
    lock.add_argument("--base", required=True, help="base tree (a clean export of the base commit)")
    lock.add_argument("--head", required=True, help="head tree (a clean export of the head commit)")
    lock.add_argument("--config", required=True,
                      help="path, relative to the tree root, of the TOML file with the [lock] table; read from base")
    lock.add_argument("--strict", action="store_true", help="protected files only in a separate change")
    lock.set_defaults(func=cmd_lock)

    args = parser.parse_args(argv)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)  # integers of any length compare exactly
    try:
        return args.func(args)
    except Exception:  # anything not handled above is a defect of this tool, not a verdict
        traceback.print_exc()
        print("internal error (exit 4): this is a defect of samescience, not a verdict", file=sys.stderr)
        return EXIT_INTERNAL
