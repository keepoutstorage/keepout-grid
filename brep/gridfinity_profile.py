"""
Parse Gridfinity base-profile constants straight out of the vendored engine.

Per docs/brep-architecture.md #6 (binding): "The engine is the only source of
profile truth. No profile constant may be redefined by hand in `brep/`
without the desync test." This module parses the constants from
`vendor/gridfinity-rebuilt/src/core/standard.scad` at build time, so a vendor
SHA bump either carries the new numbers automatically or breaks loudly (a
constant this parser expects goes missing/unparseable).

Only handles the small subset of OpenSCAD expression syntax standard.scad
actually uses for these constants: numeric literals, 2-vectors `[a, b]`,
`+ - * /`, parens, `.x`/`.y` field access, and identifier references to
already-parsed constants. It does not (and does not need to) understand
OpenSCAD modules, control flow, or strings.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Union

Number = Union[int, float]
Vec2 = list  # [x, y], plain Python list

_COMMENT_BLOCK = re.compile(r"/\*.*?\*/", re.DOTALL)
_COMMENT_LINE = re.compile(r"//[^\n]*")
_ASSIGN = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*=\s*([^;]+);")
_FIELD = re.compile(r"(?<=[\w\]])\.(x|y)\b")
_FIELD_INDEX = {"x": 0, "y": 1}

# Constants Phase 1 needs, per docs/brep-architecture.md #5.2. Listed in the
# order standard.scad defines them; the parser resolves top to bottom so each
# RHS may only reference names defined earlier in the file (true of all of
# these as of the pinned vendor SHA).
REQUIRED = (
    "GRID_DIMENSIONS_MM",
    "BASE_PROFILE",
    "BASE_TOP_RADIUS",
    "BASE_TOP_DIMENSIONS",
    "BASE_GAP_MM",
    "_base_profile_max_mm",
    "BASE_PROFILE_HEIGHT",
    "BASE_HEIGHT",
    "BASE_BRIDGE_HEIGHT",
    "BASE_BOTTOM_RADIUS",
)


@dataclass(frozen=True)
class ProfileConstants:
    grid_dimensions_mm: Vec2
    base_profile: list[Vec2]
    base_top_radius: float
    base_top_dimensions: Vec2
    base_gap_mm: Vec2
    base_profile_height: float
    base_height: float
    base_bridge_height: float
    base_bottom_radius: float


class _UnsupportedExpr(ValueError):
    pass


def _to_python_expr(expr: str) -> str:
    """Rewrite OpenSCAD `.x`/`.y` field access to Python subscripts."""
    return _FIELD.sub(lambda m: f"[{_FIELD_INDEX[m.group(1)]}]", expr)


def _vec_or_scalar(op, a, b):
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            raise _UnsupportedExpr(f"vector length mismatch: {a} {b}")
        return [op(x, y) for x, y in zip(a, b)]
    if isinstance(a, list):
        return [op(x, b) for x in a]
    if isinstance(b, list):
        return [op(a, y) for y in b]
    return op(a, b)


_OPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
}


class _SafeEval(ast.NodeVisitor):
    """Evaluate a tiny arithmetic/list subset of Python, resolving Names
    against a fixed environment. Deliberately has no eval()/exec() escape
    hatch: unsupported nodes raise instead of silently doing something odd.
    """

    def __init__(self, env: dict):
        self.env = env

    def visit(self, node):  # noqa: D102 - dispatch table via generic_visit override
        if isinstance(node, ast.Expression):
            return self.visit(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                return node.value
            raise _UnsupportedExpr(f"non-numeric constant: {node.value!r}")
        if isinstance(node, (ast.List, ast.Tuple)):
            return [self.visit(e) for e in node.elts]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = self.visit(node.operand)
            return v if isinstance(node.op, ast.UAdd) else _vec_or_scalar(lambda x, _=None: -x, v, 0)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _vec_or_scalar(_OPS[type(node.op)], self.visit(node.left), self.visit(node.right))
        if isinstance(node, ast.Subscript):
            base = self.visit(node.value)
            idx_node = node.slice
            if not isinstance(idx_node, ast.Constant) or not isinstance(idx_node.value, int):
                raise _UnsupportedExpr("non-constant subscript")
            return base[idx_node.value]
        if isinstance(node, ast.Name):
            if node.id not in self.env:
                raise KeyError(node.id)
            return self.env[node.id]
        raise _UnsupportedExpr(f"unsupported syntax: {ast.dump(node)}")


def parse_scad_constants(path: Path, names=REQUIRED) -> dict[str, object]:
    """Extract a fixed set of top-level scalar/vector constants from a .scad
    file by parsing it as restricted arithmetic, in file order. Assignments
    this parser can't handle (control flow, function calls, strings, forward
    references) are silently skipped -- they're not in `names` and don't
    block resolution of what we actually need.
    """
    text = _COMMENT_LINE.sub("", _COMMENT_BLOCK.sub("", Path(path).read_text()))
    env: dict[str, object] = {}
    for m in _ASSIGN.finditer(text):
        name, raw_expr = m.group(1), m.group(2).strip()
        if name in env:
            continue  # OpenSCAD takes the first top-level assignment
        try:
            tree = ast.parse(_to_python_expr(raw_expr), mode="eval")
            env[name] = _SafeEval(env).visit(tree)
        except (SyntaxError, _UnsupportedExpr, KeyError, TypeError, IndexError):
            continue
    missing = [n for n in names if n not in env]
    if missing:
        raise ValueError(
            f"could not resolve required constant(s) {missing} from {path}. "
            "The vendored engine's standard.scad may have changed shape; "
            "update brep/gridfinity_profile.py's parser."
        )
    return {n: env[n] for n in names}


def load_profile_constants(vendor_root: Path) -> ProfileConstants:
    """`vendor_root` is the repo's `vendor/` directory."""
    standard_scad = vendor_root / "gridfinity-rebuilt" / "src" / "core" / "standard.scad"
    if not standard_scad.exists():
        raise FileNotFoundError(standard_scad)
    c = parse_scad_constants(standard_scad)
    return ProfileConstants(
        grid_dimensions_mm=c["GRID_DIMENSIONS_MM"],
        base_profile=c["BASE_PROFILE"],
        base_top_radius=c["BASE_TOP_RADIUS"],
        base_top_dimensions=c["BASE_TOP_DIMENSIONS"],
        base_gap_mm=c["BASE_GAP_MM"],
        base_profile_height=c["BASE_PROFILE_HEIGHT"],
        base_height=c["BASE_HEIGHT"],
        base_bridge_height=c["BASE_BRIDGE_HEIGHT"],
        base_bottom_radius=c["BASE_BOTTOM_RADIUS"],
    )


if __name__ == "__main__":
    import sys

    repo = Path(__file__).resolve().parent.parent
    pc = load_profile_constants(repo / "vendor")
    for field in pc.__dataclass_fields__:
        print(f"{field:22} {getattr(pc, field)}")

    # Sanity check against the values docs/module-architecture.md and
    # CLAUDE.md describe (3.75 mm corner radius, 0.5 mm gap): if the parser
    # is wrong these will visibly disagree.
    expected = {
        "base_top_radius": 3.75,
        "base_gap_mm": [0.5, 0.5],
    }
    ok = True
    for k, v in expected.items():
        got = getattr(pc, k)
        if got != v:
            print(f"MISMATCH: {k} parsed={got} expected={v}", file=sys.stderr)
            ok = False
    sys.exit(0 if ok else 1)
