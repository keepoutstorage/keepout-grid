# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9"]
# ///
"""
build123d port of modules/keepout_base.scad.

Names mirror the .scad module 1:1 (see docs/brep-architecture.md #5.1):
`keepout_feet`, `keepout_base_block`, `keepout_block_span`, `keepout_deck_top`,
`cell_split`, `CELL`. Every mating-critical number (profile, gap, corner
radius) is parsed from the vendored engine at import time via
`gridfinity_profile.load_profile_constants` -- see that module's docstring
and docs/brep-architecture.md #6 (binding constraints). Nothing here
hand-transcribes a profile constant.

The one piece of geometry this file authors itself is `base_solid()`: a
build123d reconstruction of the engine's `base_solid()` (vendor/gridfinity-
rebuilt/src/core/base.scad). The engine builds it by unioning 4 straight
wall extrusions with 4 quarter-circle corner revolves of the same profile
polyline (see `sweep_rounded()` in vendor .../helpers/generic-helpers.scad),
plus a inner fill cube. This port reproduces that construction directly
(rather than via a generic sweep-along-path) so the corner radius varies
with height exactly as the engine's does, and so every corner is one true
filleted/conical B-rep face rather than a faceted approximation.
"""
from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from build123d import (
    Align,
    Box,
    Part,
    Pos,
    RectangleRounded,
    Vector,
    Wire,
    extrude,
    make_face,
)

from gridfinity_profile import load_profile_constants
from sweep_rounded import sweep_rounded

REPO = Path(__file__).resolve().parent.parent
_PC = load_profile_constants(REPO / "vendor")

# Billconch cell pitch, in mm. Pitch sets cell SPACING only -- the profile is
# fixed in absolute mm by the engine and does not scale with this value.
CELL = (50.0, 50.0)

# Reference deck thickness matching upstream's BASE_BRIDGE_HEIGHT (2.25 mm).
KEEPOUT_STANDARD_DECK = _PC.base_bridge_height

# Profile constants used repeatedly below, pulled out for readability. These
# are VALUES parsed from the engine, not redefinitions of it.
_BBR = _PC.base_bottom_radius          # BASE_BOTTOM_RADIUS
_BTR = _PC.base_top_radius             # BASE_TOP_RADIUS
_BPH = _PC.base_profile_height         # BASE_PROFILE_HEIGHT
_PROFILE = _PC.base_profile            # BASE_PROFILE, 4 [r, z] points
_PROFILE_MAX_X = _PROFILE[3][0]        # _base_profile_max_mm.x
_GAP = _PC.base_gap_mm                 # BASE_GAP_MM, [dx, dy]


def _ones(n: int) -> list[float]:
    return [1.0] * n if n > 0 else []


def cell_split(units: float, partial_first: bool = False) -> list[float]:
    """Split a fractional unit count into per-cell fractions.

    3 -> [1, 1, 1]; 1.5 -> [1, 0.5]; 0.5 -> [0.5]
    """
    if not (isinstance(units, (int, float)) and units > 0):
        raise ValueError(f"cell_split: units must be a positive number, got {units!r}")
    full = math.floor(units + 1e-9)
    frac = units - full
    if frac < 1e-9:
        return _ones(full)
    return [frac] + _ones(full) if partial_first else _ones(full) + [frac]


def _cumsum(values: list[float]) -> list[float]:
    out = [0.0]
    acc = 0.0
    for v in values:
        acc += v
        out.append(acc)
    return out


def base_bottom_dimensions(top_dimensions: tuple[float, float]) -> tuple[float, float]:
    """Port of the engine's `base_bottom_dimensions()`."""
    return (top_dimensions[0] - 2 * _PROFILE_MAX_X, top_dimensions[1] - 2 * _PROFILE_MAX_X)


def _base_polygon_points() -> list[tuple[float, float]]:
    """Port of `_base_polygon()`: the solid (r, z) cross-section, translated
    so its innermost point sits at r = BASE_BOTTOM_RADIUS -- ready to be
    extruded (walls) or revolved (corners) around that radius, same as the
    engine's `sweep_rounded()` does with it."""
    translated = [(r + _BBR, z) for r, z in _PROFILE]
    return translated + [(0.0, _BPH), (0.0, 0.0)]


def _profile_face():
    """The base polygon as a Face, built directly in the world XZ plane
    (Y = 0): point (r, z) -> (r, 0, z). Building it in true 3D (rather than
    via a Plane multiply) sidesteps any assumption about a named Plane's
    basis convention -- extrude/revolve below are given explicit
    axes/directions instead of relying on face normals.
    """
    pts = _base_polygon_points()
    wire = Wire.make_polygon([Vector(r, 0.0, z) for r, z in pts], close=True)
    return make_face(wire)


_BASE_FACE = _profile_face()


def base_solid(top_dimensions: tuple[float, float]) -> Part:
    """A single solid Gridfinity base foot, centered at the origin in X/Y,
    height BASE_PROFILE_HEIGHT. Port of the engine's `base_solid()`.

    `sweep_rounded()` (brep/sweep_rounded.py) does the 4-wall + 4-corner
    shell; this adds the engine's own inner fill cube on top, matching
    `base_solid()`'s `cube_size = base_bottom - BASE_BOTTOM_RADIUS` formula
    exactly (the baseplate pocket cutter uses a *different* fill-cube
    formula -- see brep/baseplate_cutter.py -- so that part isn't shared).
    """
    if min(top_dimensions) <= 2 * _BTR:
        raise ValueError(
            f"base_solid: top_dimensions {top_dimensions} must exceed "
            f"{2 * _BTR} mm per side (2 * BASE_TOP_RADIUS)"
        )

    base_bottom = base_bottom_dimensions(top_dimensions)
    sweep_inner = (base_bottom[0] - 2 * _BBR, base_bottom[1] - 2 * _BBR)
    cube_size = (base_bottom[0] - _BBR, base_bottom[1] - _BBR)

    shell = sweep_rounded(_BASE_FACE, sweep_inner)
    inner = Box(cube_size[0], cube_size[1], _BPH, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return shell + inner


def keepout_feet(
    units: tuple[float, float],
    pitch: tuple[float, float] = CELL,
    partial_first: tuple[bool, bool] = (False, False),
) -> Part:
    """One `base_solid()` per cell, full or partial. Origin is the block's
    lower-left corner; feet occupy z = [0, BASE_PROFILE_HEIGHT]. Port of
    `keepout_feet()`.
    """
    if not (units[0] > 0 and units[1] > 0):
        raise ValueError(f"keepout_feet: units must be positive, got {units!r}")
    if not (pitch[0] > 0 and pitch[1] > 0):
        raise ValueError(f"keepout_feet: pitch must be positive, got {pitch!r}")

    fx = cell_split(units[0], partial_first[0])
    fy = cell_split(units[1], partial_first[1])
    wx = [f * pitch[0] for f in fx]
    wy = [f * pitch[1] for f in fy]
    ox = _cumsum(wx)
    oy = _cumsum(wy)

    feet = []
    for i in range(len(wx)):
        for j in range(len(wy)):
            foot_dims = (wx[i] - _GAP[0], wy[j] - _GAP[1])
            if min(foot_dims) <= 2 * _BTR:
                raise ValueError(
                    f"keepout_feet: cell [{i},{j}] foot {foot_dims} has a side "
                    f"at or below the {2 * _BTR} mm minimum required by base_solid()."
                )
            cx = ox[i] + wx[i] / 2
            cy = oy[j] + wy[j] / 2
            feet.append(Pos(cx, cy, 0) * base_solid(foot_dims))

    result = feet[0]
    for f in feet[1:]:
        result = result + f
    return result


def keepout_block_span(
    units: tuple[float, float], pitch: tuple[float, float] = CELL
) -> tuple[float, float]:
    """Outer [x, y] footprint of a block, in mm. Port of `keepout_block_span()`."""
    return (units[0] * pitch[0] - _GAP[0], units[1] * pitch[1] - _GAP[1])


def keepout_deck_top(deck: float = 1.2) -> float:
    """Z of the base block's top face. Port of `keepout_deck_top()`."""
    return _BPH + deck


def keepout_base_block(
    units: tuple[float, float],
    deck: float = 1.2,
    pitch: tuple[float, float] = CELL,
    partial_first: tuple[bool, bool] = (False, False),
) -> Part:
    """Feet plus a solid deck -- the blank canvas. Port of `keepout_base_block()`."""
    if not deck > 0:
        raise ValueError(f"keepout_base_block: deck must be positive, got {deck!r}")

    feet = keepout_feet(units, pitch, partial_first)
    span = keepout_block_span(units, pitch)
    deck_sketch = Pos(units[0] * pitch[0] / 2, units[1] * pitch[1] / 2, _BPH) * RectangleRounded(
        span[0], span[1], _BTR
    )
    deck_solid = extrude(deck_sketch, amount=deck)
    return feet + deck_solid


@dataclass(frozen=True)
class BlockConfig:
    units: tuple[float, float]
    partial_first: tuple[bool, bool]
    deck: float


def load_block_config(config_path: Path) -> BlockConfig:
    """Read the `[grid]`/`[body]` keys a base-block TOML config sets, e.g.
    config/block-3x1.5.toml. Only understands the subset `base_block.scad`
    itself uses -- this is a Phase 1 convenience for parity_check.py, not a
    general config loader (that's scripts/generate.py's job; see Phase 2).
    """
    with open(config_path, "rb") as f:
        doc = tomllib.load(f)
    grid = doc.get("grid", {})
    body = doc.get("body", {})
    units = tuple(grid.get("units", [1, 1]))
    partial_first = tuple(grid.get("partial_first", [False, False]))
    deck = body.get("deck", 1.2)
    return BlockConfig(units=units, partial_first=partial_first, deck=deck)


def build_base_block_from_config(config_path: Path) -> Part:
    cfg = load_block_config(config_path)
    return keepout_base_block(cfg.units, cfg.deck, CELL, cfg.partial_first)


if __name__ == "__main__":
    import sys

    from build123d import export_step, export_stl

    config = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "config" / "block-3x1.5.toml"
    outdir = REPO / "dist"
    outdir.mkdir(parents=True, exist_ok=True)
    name = config.stem

    block = build_base_block_from_config(config)
    print(f"faces: {len(block.faces())}  volume: {block.volume:.3f} mm^3")
    export_stl(block, str(outdir / f"{name}.brep.stl"))
    export_step(block, str(outdir / f"{name}.brep.step"))
    print(f"wrote {outdir / (name + '.brep.stl')}")
    print(f"wrote {outdir / (name + '.brep.step')}")
