"""A small, safe condition language used by every configurable rule.

Rules are data (YAML), never executable code, so governance teams can change
triage floors, routing and obligation applicability without touching Python and
without the security risk of ``eval``.

Grammar::

    cond := {"all": [cond, ...]}
          | {"any": [cond, ...]}
          | {"not": cond}
          | {"field": name, "op": OP, "value": v}
          | {}                       # always true

    OP   := eq | ne | in | nin | gt | gte | lt | lte | truthy | falsy
          | startswith | nonempty
"""
from __future__ import annotations

from typing import Any, Mapping

_OPS = {
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
    "in": lambda a, b: a in b,
    "nin": lambda a, b: a not in b,
    "gt": lambda a, b: a is not None and a > b,
    "gte": lambda a, b: a is not None and a >= b,
    "lt": lambda a, b: a is not None and a < b,
    "lte": lambda a, b: a is not None and a <= b,
    "truthy": lambda a, _b: bool(a),
    "falsy": lambda a, _b: not bool(a),
    "startswith": lambda a, b: isinstance(a, str) and any(a.startswith(p) for p in (b if isinstance(b, list) else [b])),
    "nonempty": lambda a, _b: bool(a) and len(a) > 0,
}


class ConditionError(ValueError):
    pass


def evaluate(cond: Mapping[str, Any] | None, facts: Mapping[str, Any]) -> bool:
    """Evaluate ``cond`` against ``facts``. Unknown fields evaluate as ``None``."""
    if not cond:
        return True
    if "all" in cond:
        return all(evaluate(c, facts) for c in cond["all"])
    if "any" in cond:
        return any(evaluate(c, facts) for c in cond["any"])
    if "not" in cond:
        return not evaluate(cond["not"], facts)
    if "field" in cond:
        op = cond.get("op", "eq")
        if op not in _OPS:
            raise ConditionError(f"unknown operator {op!r}")
        return _OPS[op](facts.get(cond["field"]), cond.get("value"))
    raise ConditionError(f"malformed condition: {cond!r}")


def validate(cond: Mapping[str, Any] | None) -> None:
    """Raise ``ConditionError`` if a condition is malformed (used when loading config)."""
    if not cond:
        return
    if "all" in cond or "any" in cond:
        key = "all" if "all" in cond else "any"
        if not isinstance(cond[key], list):
            raise ConditionError(f"{key} must be a list")
        for c in cond[key]:
            validate(c)
        return
    if "not" in cond:
        validate(cond["not"])
        return
    if "field" in cond:
        if cond.get("op", "eq") not in _OPS:
            raise ConditionError(f"unknown operator {cond.get('op')!r}")
        return
    raise ConditionError(f"malformed condition: {cond!r}")
