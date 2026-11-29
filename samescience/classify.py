"""Classify the difference between a base result and a head result.

A result is JSON data. It is flattened to leaves keyed by their path (a tuple of dict keys and
list indices, so a key that contains "." or "[" cannot collide with a nested key), and every
leaf is compared:

- bit-identical: same structure and every leaf identical: numbers written identically (for
  floats that did not come from JSON text: equal bits), equal strings, booleans and nulls.
- within tolerance: same structure; at least one number changed, and every changed number is
  within its tolerance, |head - base| <= atol + rtol * |base|. A number written differently with
  the same value also counts as within tolerance: 2 vs 2.0, 1.0 vs 1.00, 0.0 vs -0.0, and two
  texts of at most 17 significant digits that denote the same double (0.1 vs 0.10000000000000001).
- beyond tolerance: same structure; a number moved beyond its tolerance, two integers differ
  (two integers compare exactly), a non-finite value changed or appeared, or a string or boolean
  changed.
- structurally different: a path was added or removed (keys, list lengths), a leaf changed kind
  (number, string, boolean, null, empty list, empty dict), or the output failed in one or both
  environments.

Numbers are compared as written: integers as integers, and numbers read from JSON as the decimal
text they were written in (Python's Decimal), so precision beyond a double (texts longer than 17
significant digits) and the range of a double do not limit the comparison. JSON's NaN, Infinity
and -Infinity tokens keep their text too, so 1e400 against Infinity is a change. A text whose
exponent is too large even for Decimal is compared as text. The class of an output is the worst
class over its leaves.
"""

from __future__ import annotations

import fnmatch
import math
import struct
import sys
from dataclasses import dataclass, field
from decimal import (MAX_EMAX, MIN_EMIN, Context, Decimal, DecimalException, Inexact, InvalidOperation,
                     Subnormal, Underflow, localcontext)
from typing import Any

BIT_IDENTICAL = "bit-identical"
WITHIN = "within tolerance"
BEYOND = "beyond tolerance"
STRUCTURAL = "structurally different"
CLASSES = (BIT_IDENTICAL, WITHIN, BEYOND, STRUCTURAL)
_RANK = {name: rank for rank, name in enumerate(CLASSES)}
_EXACT = Context(prec=1000, Emax=MAX_EMAX, Emin=MIN_EMIN)  # for display values only
# For decisions: any rounding, underflow or overflow raises, and the change is then beyond tolerance.
_DECIDE = Context(prec=1000, Emax=MAX_EMAX, Emin=MIN_EMIN, traps=[Inexact, Underflow, Subnormal, InvalidOperation])

Path = tuple  # of str (dict key) and int (list index)


def rank(cls: str) -> int:
    return _RANK[cls]


def worst(classes: list[str]) -> str:
    """Return the most severe class in the list (bit-identical if the list is empty)."""
    return max(classes, key=rank, default=BIT_IDENTICAL)


class JsonFloat(float):
    """A float read from JSON that remembers the text it was written as."""

    text: str

    def __new__(cls, text: str) -> "JsonFloat":
        value = super().__new__(cls, text)
        value.text = text
        return value


def show_path(path: Path) -> str:
    """Display form of a path: keys joined with '.', list indices as [i], the root as '$'.

    This is also the string that tolerance rules match against.
    """
    if not path:
        return "$"
    out = ""
    for position, part in enumerate(path):
        out += f"[{part}]" if isinstance(part, int) else (str(part) if position == 0 else f".{part}")
    return out


def _sort_key(path: Path) -> list:
    return [(1, part, "") if isinstance(part, int) else (0, 0, part) for part in path]


def flatten(data: Any, prefix: Path = ()) -> dict[Path, Any]:
    """Flatten JSON-like data into {path tuple: leaf}. Empty dicts and lists are leaves."""
    if isinstance(data, dict):
        if not data:
            return {prefix: {}}
        out: dict[Path, Any] = {}
        for key, value in data.items():
            out.update(flatten(value, prefix + (str(key),)))
        return out
    if isinstance(data, list):
        if not data:
            return {prefix: []}
        out = {}
        for index, item in enumerate(data):
            out.update(flatten(item, prefix + (index,)))
        return out
    return {prefix: data}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _kind(value: Any) -> str:
    if _is_number(value):
        return "number"
    if isinstance(value, dict):
        return "empty-dict"
    if isinstance(value, list):
        return "empty-list"
    return type(value).__name__


def _float_bits(value: float) -> bytes:
    return struct.pack("<d", float(value))


def _exact(value: int | float) -> Decimal | str:
    """Exact value of a number: a finite Decimal, or 'nan', 'inf', '-inf', or 'text:<text>' when
    the written text cannot be represented even as a Decimal."""
    if isinstance(value, int):
        return Decimal(value)
    text = getattr(value, "text", None)
    if text is not None:
        try:
            exact = Decimal(text)
        except InvalidOperation:
            return "text:" + text
        if exact.is_finite():
            return exact
        return "nan" if exact.is_nan() else ("inf" if exact > 0 else "-inf")
    if math.isnan(value):
        return "nan"
    if math.isinf(value):
        return "inf" if value > 0 else "-inf"
    return Decimal(value)


def _identical(a: int | float, b: int | float) -> bool:
    if isinstance(a, int) or isinstance(b, int):
        return isinstance(a, int) and isinstance(b, int) and a == b
    text_a, text_b = getattr(a, "text", None), getattr(b, "text", None)
    if text_a is not None and text_b is not None:
        return text_a == text_b
    if (text_a is None) != (text_b is None):  # one written, one not: compare exact values, never bits
        return False
    return _float_bits(a) == _float_bits(b)


def _to_float(value: Decimal) -> float:
    return float(value)  # Decimal beyond the double range converts to inf, never raises


@dataclass(frozen=True)
class Tolerance:
    rtol: float = 0.0
    atol: float = 0.0


def rule_matches(pattern: str, shown: str) -> bool:
    """A rule matches a path if the pattern equals the shown path, or matches it as a glob."""
    return pattern == shown or fnmatch.fnmatchcase(shown, pattern)


def tolerance_for(shown: str, policy: dict[str, Any]) -> Tolerance:
    """Tolerance for one leaf.

    Start from the policy's rtol/atol; then every matching rule, in order, overrides the fields
    it sets (rtol, atol, or both), so later rules win field by field.
    policy = {"rtol": float, "atol": float, "rules": [{"pattern": str, "rtol": .., "atol": ..}]}
    """
    tol = Tolerance(float(policy.get("rtol", 0.0)), float(policy.get("atol", 0.0)))
    for rule in policy.get("rules", []):
        if rule_matches(rule["pattern"], shown):
            tol = Tolerance(float(rule.get("rtol", tol.rtol)), float(rule.get("atol", tol.atol)))
    return tol


@dataclass
class LeafChange:
    path: str
    base: Any
    head: Any
    cls: str
    abs_diff: Decimal | float | None = None  # exact where both values are exact
    rel_diff: float | None = None
    tolerance: Tolerance | None = None
    sort_key: list = field(default_factory=list, repr=False)


@dataclass
class Comparison:
    cls: str
    n_base: int = 0
    n_head: int = 0
    changes: list[LeafChange] = field(default_factory=list)
    note: str = ""
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def max_abs_diff(self) -> Decimal | float | None:
        return max((c.abs_diff for c in self.changes if c.abs_diff is not None), default=None)

    @property
    def max_rel_diff(self) -> float | None:
        return max((c.rel_diff for c in self.changes if c.rel_diff is not None), default=None)


def compare_numbers(shown: str, base: int | float, head: int | float, policy: dict[str, Any]) -> LeafChange | None:
    if _identical(base, head):
        return None
    exact_a, exact_b = _exact(base), _exact(head)
    if isinstance(base, int) and isinstance(head, int):
        diff = Decimal(abs(head - base))  # exact integer arithmetic, then an exact Decimal
        return LeafChange(shown, base, head, BEYOND, diff, _relative(diff, exact_a))  # integers compare exactly
    tol = tolerance_for(shown, policy)
    if isinstance(exact_a, str) or isinstance(exact_b, str):
        same = exact_a == exact_b and not str(exact_a).startswith("text:")
        return LeafChange(shown, base, head, WITHIN if same else BEYOND, None, None, tol)
    try:
        with localcontext(_EXACT):
            shown_diff = abs(exact_b - exact_a)  # for the report; may be rounded
    except DecimalException:
        shown_diff = None  # beyond even Decimal's range: shown without a difference
    if exact_a == exact_b or _same_double(base, head, exact_a, exact_b):
        cls = WITHIN  # the same value, written differently (Decimal equality is exact)
    else:
        try:
            with localcontext(_DECIDE):
                diff = abs(exact_b - exact_a)
                bound = Decimal(repr(float(tol.atol))) + Decimal(repr(float(tol.rtol))) * abs(exact_a)
                cls = WITHIN if diff <= bound else BEYOND
        except DecimalException:
            cls = BEYOND  # cannot be decided exactly: a person decides
    rel = _relative(shown_diff, exact_a) if shown_diff is not None else None
    return LeafChange(shown, base, head, cls, shown_diff, rel, tol)


def _relative(diff: Decimal, base: Decimal) -> float:
    if not diff:
        return 0.0
    if not base:
        return math.inf
    try:
        with localcontext(_EXACT):
            return _to_float(diff / abs(base))
    except DecimalException:
        return math.inf


def _same_double(base: Any, head: Any, exact_a: Decimal, exact_b: Decimal) -> bool:
    """Two texts of at most 17 significant digits that parse to the same normal double.

    Texts that underflow to zero or into the subnormal range, or overflow, never count: there a
    double does not keep the value, so the decimal values decide.
    """
    if not (hasattr(base, "text") and hasattr(head, "text")):
        return False
    short = all(len(e.as_tuple().digits) <= 17 for e in (exact_a, exact_b))
    value = float(base)
    normal = math.isfinite(value) and abs(value) >= sys.float_info.min
    return short and normal and value == float(head)


def compare_leaf(shown: str, base: Any, head: Any, policy: dict[str, Any]) -> LeafChange | None:
    """Compare one leaf. Returns None when the leaf is bit-identical."""
    if _kind(base) != _kind(head):
        return LeafChange(shown, base, head, STRUCTURAL)
    if _is_number(base):
        return compare_numbers(shown, base, head, policy)
    if base == head and type(base) is type(head):
        return None
    return LeafChange(shown, base, head, BEYOND)


def compare(base: Any, head: Any, policy: dict[str, Any]) -> Comparison:
    """Compare two results under a tolerance policy and classify the difference."""
    flat_base, flat_head = flatten(base), flatten(head)
    changes: list[LeafChange] = []
    for path in sorted(set(flat_base) | set(flat_head), key=_sort_key):
        shown = show_path(path)
        if path not in flat_head:
            change = LeafChange(shown, flat_base[path], "<missing>", STRUCTURAL)
        elif path not in flat_base:
            change = LeafChange(shown, "<missing>", flat_head[path], STRUCTURAL)
        else:
            change = compare_leaf(shown, flat_base[path], flat_head[path], policy)
        if change is not None:
            change.sort_key = _sort_key(path)
            changes.append(change)
    return Comparison(worst([c.cls for c in changes]), len(flat_base), len(flat_head), changes)


def compare_runs(base_run: dict[str, Any], head_run: dict[str, Any], policy: dict[str, Any]) -> Comparison:
    """Compare two run records ({"result": ...} or {"error": ...})."""
    errors = {name: run["error"] for name, run in (("base", base_run), ("head", head_run)) if "error" in run}
    try:
        counts = [len(flatten(run["result"])) if "result" in run else 0 for run in (base_run, head_run)]
    except RecursionError:
        return Comparison(STRUCTURAL, note="a result is nested too deeply to compare", errors=errors)
    if len(errors) == 2:
        # Nothing can be compared; a declared output that never runs must reach a person.
        return Comparison(STRUCTURAL, *counts, note="the output failed in both environments", errors=errors)
    if errors:
        where = next(iter(errors))
        return Comparison(STRUCTURAL, *counts, note=f"the output failed only in the {where} environment",
                          errors=errors)
    codecs = (base_run.get("encoding"), head_run.get("encoding"))
    if codecs[0] != codecs[1]:
        return Comparison(STRUCTURAL, *counts, note=f"stdout was {codecs[0]} in base but {codecs[1]} in head")
    try:
        return compare(base_run["result"], head_run["result"], policy)
    except RecursionError:
        return Comparison(STRUCTURAL, *counts, note="a result is nested too deeply to compare")
