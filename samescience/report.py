"""Render the check as Markdown: what a reviewer of an update pull request would read."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .classify import BEYOND, BIT_IDENTICAL, STRUCTURAL, WITHIN, Comparison, LeafChange, rank

_ACTION = {
    BIT_IDENTICAL: "no declared result moved (behaviour that is not declared was not checked)",
    WITHIN: "declared results moved only within their tolerances (behaviour that is not declared "
            "was not checked)",
    BEYOND: "a declared result moved beyond its tolerance: needs a person",
    STRUCTURAL: "a declared result changed shape or failed: needs a person",
}


def _fmt(value: Decimal | float | None) -> str:
    if value is None:
        return ""
    return format(value, ".3g") if isinstance(value, Decimal) else f"{value:.3g}"


def _cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def _path(path: str) -> str:
    """A leaf path for Markdown: control characters and backticks escaped, so a key cannot add lines."""
    if path.isprintable() and "`" not in path:
        return path
    return repr(path)[1:-1].replace("`", "\\`")


def _display(value: Any) -> str:
    """How a value is shown: numbers as written (their JSON text), everything else as repr."""
    return getattr(value, "text", None) or repr(value)


def _show(value: Any, other: Any = None, limit: int = 60) -> str:
    """A value as shown; a long one is cut around its first difference from the other value."""
    text = _display(value)
    if len(text) <= limit:
        return text
    start = 0
    if other is not None:
        other_text = _display(other)
        first = next((i for i, (a, b) in enumerate(zip(text, other_text)) if a != b),
                     min(len(text), len(other_text)))
        start = max(0, first - limit // 3)
    end = start + limit - 6
    return ("..." if start else "") + text[start:end] + ("..." if end < len(text) else "")


def _ordered(changes: list[LeafChange]) -> list[LeafChange]:
    """Most severe changes first, then by path, so the leaf that set the class is always shown."""
    return sorted(changes, key=lambda c: (-rank(c.cls), c.sort_key))


def render(verdict: str, rows: list[tuple[str, Comparison]], env_changes: list[str] | None,
           max_examples: int = 5) -> str:
    """env_changes: None when no inventory is declared; [] when the inventories show no difference."""
    lines = [f"## Result check: {verdict}", "", f"Verdict: {_ACTION[verdict]}.", ""]
    lines += ["| Output | Class | Values changed | Max abs diff | Max rel diff |", "|---|---|---|---|---|"]
    for name, comp in rows:
        counts = f"{len(comp.changes)} (base {comp.n_base} leaves, head {comp.n_head})"
        lines.append(f"| {_cell(name)} | {comp.cls} | {counts} | {_fmt(comp.max_abs_diff)} | {_fmt(comp.max_rel_diff)} |")
    for name, comp in rows:
        if not comp.changes and not comp.note:
            continue
        lines += ["", f"### {_cell(name)}: {comp.cls}"]
        if comp.note:
            lines.append(f"- {comp.note}")
        for env, error in comp.errors.items():
            message = " ".join(str(error).split())
            lines.append(f"- {env}: {message[:500]}{' ...' if len(message) > 500 else ''}")
        shown = _ordered(comp.changes)
        for change in shown[:max_examples]:
            tol = f" (rtol {change.tolerance.rtol:g}, atol {change.tolerance.atol:g})" if change.tolerance else ""
            lines.append(f"- `{_path(change.path)}`: {_show(change.base, change.head)} -> "
                         f"{_show(change.head, change.base)}: {change.cls}{tol}")
        if len(shown) > max_examples:
            lines.append(f"- ... {len(shown) - max_examples} more (all in the JSON record)")
    lines += ["", "### What changed in the environment"]
    if env_changes is None:
        lines.append("- (no inventory declared)")
    elif not env_changes:
        lines.append("- nothing in the listed packages and toolchain")
    else:
        lines += [f"- {c}" for c in env_changes]
    return "\n".join(lines) + "\n"


def render_lock(result: Any) -> str:
    lines = [("LOCK OK: " if result.ok else "LOCK VIOLATED: ") + result.message,
             f"  protected changed:    {result.protected_changed}",
             f"  other changed:        {result.other_changed}",
             f"  bless records added:  {result.bless_added}"]
    lines += [f"  warning: {w}" for w in result.warnings]
    return "\n".join(lines)
