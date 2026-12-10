"""Dimensions in specification expressions: which parts are lengths (mm) and which are plain numbers.

A specification may write ``"W/2 + 10"``: half a width plus 10 mm. HFSS would read that 10 in
metres (a plain number inside an expression that has units), so every plain number that is added
to, subtracted from, or compared with a length is rewritten as a multiple of the model variable
``UNIT_VAR`` (1 mm): ``"W/2 + 10*unit_mm"``. Python and HFSS then read it the same way.

Expressions that mix dimensions are refused with the reason: a length added to a plain number,
two lengths multiplied, a length inside sin().
"""

from __future__ import annotations

import ast
from collections.abc import Mapping

from antenna_studio.core import expr as ex
from antenna_studio.core.errors import DesignInputError

UNIT_VAR = "unit_mm"
LENGTH, PLAIN, NUMBER = 1, 0, -1  # NUMBER: a literal, which takes the dimension of what it meets

_SAME_DIM_FUNCS = {"abs", "min", "max"}


class _Rewriter:
    def __init__(self, dims: Mapping[str, int], text: str) -> None:
        self.dims = dims
        self.text = text
        self.used_unit = False

    def fail(self, why: str) -> DesignInputError:
        return DesignInputError(f"{self.text!r}: {why}")

    def as_length(self, node: ast.expr) -> ast.expr:
        """A literal that must be a length: number * unit_mm."""
        self.used_unit = True
        return ast.BinOp(node, ast.Mult(), ast.Name(UNIT_VAR, ast.Load()))

    def visit(self, node: ast.expr) -> tuple[ast.expr, int]:
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
            return node, NUMBER
        if isinstance(node, ast.Name):
            if node.id in ex.CONSTANTS:
                return node, PLAIN
            if node.id not in self.dims:
                raise self.fail(f"unknown name {node.id!r}")
            return node, self.dims[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
            operand, d = self.visit(node.operand)
            return ast.UnaryOp(node.op, operand), d
        if isinstance(node, ast.BinOp):
            left, dl = self.visit(node.left)
            right, dr = self.visit(node.right)
            if isinstance(node.op, ast.Add | ast.Sub):
                return self._add(node.op, left, dl, right, dr)
            if isinstance(node.op, ast.Mult):
                if dl == LENGTH and dr == LENGTH:
                    raise self.fail("multiplies two lengths; areas are not dimensions")
                return ast.BinOp(left, node.op, right), LENGTH if LENGTH in (dl, dr) else _plain(dl, dr)
            if isinstance(node.op, ast.Div):
                if dr == LENGTH:
                    if dl == LENGTH:
                        return ast.BinOp(left, node.op, right), PLAIN  # a ratio of lengths
                    raise self.fail("divides a plain number by a length")
                return ast.BinOp(left, node.op, right), dl if dl == LENGTH else _plain(dl, dr)
            if isinstance(node.op, ast.Pow):
                raise self.fail("powers are not allowed (HFSS writes them differently); use x*x")
            raise self.fail("only + - * / are allowed")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ex.FUNCTIONS:
            fn = node.func.id
            args = [self.visit(a) for a in node.args]
            if fn in _SAME_DIM_FUNCS:
                target = LENGTH if any(d == LENGTH for _, d in args) else PLAIN
                if target == LENGTH and any(d == PLAIN for _, d in args):
                    raise self.fail(f"{fn}() mixes lengths and plain numbers")
                new = [self.as_length(a) if d == NUMBER and target == LENGTH else a for a, d in args]
                d_out = target if any(d != NUMBER for _, d in args) else NUMBER
                return ast.Call(node.func, new, []), d_out
            if any(d == LENGTH for _, d in args):
                raise self.fail(f"{fn}() takes a plain number, not a length (divide by a length first)")
            return ast.Call(node.func, [a for a, _ in args], []), PLAIN
        raise self.fail("only numbers, variable names, + - * / ( ) and sqrt exp sin cos tan atan abs min max pi")

    def _add(self, op: ast.operator, left: ast.expr, dl: int, right: ast.expr, dr: int) -> tuple[ast.expr, int]:
        if {dl, dr} == {LENGTH, PLAIN}:
            raise self.fail("adds a length to a plain number")
        if dl == NUMBER and dr == LENGTH:
            left = self.as_length(left)
        if dr == NUMBER and dl == LENGTH:
            right = self.as_length(right)
        d = LENGTH if LENGTH in (dl, dr) else (PLAIN if PLAIN in (dl, dr) else NUMBER)
        return ast.BinOp(left, op, right), d


def _plain(a: int, b: int) -> int:
    return NUMBER if a == NUMBER and b == NUMBER else PLAIN


def to_model(value: str | float | int, dims: Mapping[str, int], want: int) -> tuple[str | float, bool]:
    """``value`` as a model expression of dimension ``want`` (LENGTH or PLAIN).

    Returns the expression (a float when it holds no names) and whether it uses ``UNIT_VAR``.
    """
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise DesignInputError(f"{value!r} is not a number or an expression")
    if not isinstance(value, str):
        return float(value), False
    text = value.strip()
    rw = _Rewriter(dims, text)
    tree, d = rw.visit(ex._parse(text))
    if d == NUMBER:  # no names at all: a constant in model units
        return float(ex.evaluate(text, {})), False
    if d != want:
        need = "a length" if want == LENGTH else "a plain number"
        got = "a length" if d == LENGTH else "a plain number"
        raise rw.fail(f"is {got} but {need} is needed here")
    return ast.unparse(tree), rw.used_unit
