"""Safe evaluation of the geometry expressions used in models (``"patch_W/2 + gap"``).

Models describe geometry with expressions over named variables, the way HFSS design variables
work, so a tuner can change one variable and the solver re-draws everything that depends on it.
This module evaluates those expressions in Python (for validation, previews and tests) without
``eval``: only arithmetic, a few math functions and known variable names are allowed.
"""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable, Mapping
from functools import lru_cache

from antenna_studio.core.errors import DesignInputError

Number = float | int
Expr = str | float | int

_BINARY: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_UNARY: dict[type[ast.unaryop], Callable[[float], float]] = {ast.UAdd: operator.pos, ast.USub: operator.neg}

# Functions HFSS also understands, so an expression means the same thing in both places.
FUNCTIONS: dict[str, Callable[..., float]] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "atan": math.atan,
    "abs": abs,
    "min": min,
    "max": max,
}
CONSTANTS: dict[str, float] = {"pi": math.pi}


@lru_cache(maxsize=4096)
def _parse(text: str) -> ast.expr:
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as e:
        raise DesignInputError(f"invalid expression {text!r}: {e.msg}") from None
    return tree.body


def names(expr: Expr) -> set[str]:
    """Variable names an expression refers to (functions and constants excluded)."""
    if not isinstance(expr, str):
        return set()
    return {
        n.id
        for n in ast.walk(_parse(expr))
        if isinstance(n, ast.Name) and n.id not in FUNCTIONS and n.id not in CONSTANTS
    }


def evaluate(expr: Expr, values: Mapping[str, Number]) -> float:
    """Value of ``expr`` given variable ``values``. Raises DesignInputError on anything unsafe or unknown."""
    if isinstance(expr, bool):
        raise DesignInputError("a boolean is not a geometry expression")
    if isinstance(expr, int | float):
        return float(expr)
    return float(_eval(_parse(expr), values, expr))


def _eval(node: ast.expr, values: Mapping[str, Number], src: str) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in values:
            return float(values[node.id])
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise DesignInputError(f"unknown variable {node.id!r} in {src!r}")
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _eval(node.left, values, src), _eval(node.right, values, src)
        try:
            return _BINARY[type(node.op)](left, right)
        except ZeroDivisionError:
            raise DesignInputError(f"division by zero in {src!r}") from None
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand, values, src))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in FUNCTIONS
        and not node.keywords
    ):
        args = [_eval(a, values, src) for a in node.args]
        try:
            return float(FUNCTIONS[node.func.id](*args))
        except (TypeError, ValueError) as e:
            raise DesignInputError(f"{node.func.id}() failed in {src!r}: {e}") from None
    raise DesignInputError(f"unsupported syntax in expression {src!r}")
