# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9"]
# ///
"""
build123d port of models/bottle_holder.scad.

Staged exactly like the .scad, gated by `bottle_pockets`:
  bottle_pockets = false (current default, config/bottle-holder-3x1.5.toml)
      -> renders just the base block (identical to base_block.py) so the
         platform can be printed/inspected before any bottle geometry exists.
  bottle_pockets = true
      -> adds the holder body (an extruded rounded-rectangle on the deck,
         same RectangleRounded pattern keepout_base.keepout_base_block()
         uses for the deck itself) and `bottle_count` evenly-spaced
         cylindrical pockets. `bottle_d`, `bottle_count`, `body_height`,
         `pocket_floor` are still PLACEHOLDERS in the config -- measure a
         real bottle before flipping this on.

First use case for the fractional (3, 1.5) base -- see brep/keepout_base.py.
"""
from __future__ import annotations

from pathlib import Path

from build123d import Align, Cylinder, Part, Pos, RectangleRounded, extrude

from gridfinity_profile import load_profile_constants
from keepout_base import CELL, keepout_base_block, keepout_block_span, keepout_deck_top

REPO = Path(__file__).resolve().parent.parent
_BTR = load_profile_constants(REPO / "vendor").base_top_radius

# Mirrors models/bottle_holder.scad's Customizer defaults.
DEFAULTS = {
    "units": (3, 1.5),
    "partial_first": (False, False),
    "deck": 1.2,
    "bottle_pockets": False,
    "body_height": 60.0,
    "pocket_floor": 1.6,
    "bottle_d": 70.0,
    "bottle_count": 2,
}


def build(params: dict) -> dict[str, Part]:
    """Single printable piece: the base block, optionally fused with a
    holder body + bottle pockets on top. `params` is the same flat dict
    scripts/generate.py turns into OpenSCAD -D flags.
    """
    units = tuple(params.get("units", DEFAULTS["units"]))
    partial_first = tuple(params.get("partial_first", DEFAULTS["partial_first"]))
    deck = params.get("deck", DEFAULTS["deck"])
    bottle_pockets = params.get("bottle_pockets", DEFAULTS["bottle_pockets"])

    block = keepout_base_block(units, deck, CELL, partial_first)

    if bottle_pockets:
        body_height = params.get("body_height", DEFAULTS["body_height"])
        pocket_floor = params.get("pocket_floor", DEFAULTS["pocket_floor"])
        bottle_d = params.get("bottle_d", DEFAULTS["bottle_d"])
        bottle_count = int(params.get("bottle_count", DEFAULTS["bottle_count"]))

        span = keepout_block_span(units, CELL)
        deck_top = keepout_deck_top(deck)

        # Fail loudly rather than produce a holder with no side wall left --
        # port of the .scad's two assert()s.
        if not bottle_d < span[1]:
            raise ValueError(
                f"bottle_holder: bottle_d ({bottle_d}) must be less than the "
                f"block's {span[1]} mm depth."
            )
        if not bottle_d < span[0] / bottle_count:
            raise ValueError(
                f"bottle_holder: {bottle_count} pockets of {bottle_d} mm do not "
                f"fit across {span[0]} mm."
            )

        cx = units[0] * CELL[0] / 2
        cy = units[1] * CELL[1] / 2
        body_sketch = Pos(cx, cy, deck_top) * RectangleRounded(span[0], span[1], _BTR)
        body = extrude(body_sketch, amount=body_height)

        for i in range(bottle_count):
            px = cx - span[0] / 2 + span[0] * (i + 0.5) / bottle_count
            # Cylinder height matches the .scad exactly (body_height, starting
            # at pocket_floor above the deck) -- it deliberately overshoots
            # the body's own top for a clean boolean cut, same as the source.
            pocket = Pos(px, cy, deck_top + pocket_floor) * Cylinder(
                bottle_d / 2, body_height, align=(Align.CENTER, Align.CENTER, Align.MIN)
            )
            body = body - pocket

        block = block + body

    block.label = "bottle_holder"
    return {"bottle_holder": block}


if __name__ == "__main__":
    import sys
    import tomllib

    from build123d import export_step, export_stl

    config = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "config" / "bottle-holder-3x1.5.toml"
    with open(config, "rb") as f:
        doc = tomllib.load(f)
    params: dict = {}
    for section, value in doc.items():
        if section == "meta":
            continue
        if isinstance(value, dict):
            params.update(value)
        else:
            params[section] = value

    pieces = build(params)
    outdir = REPO / "dist"
    outdir.mkdir(parents=True, exist_ok=True)
    name = config.stem
    for piece_name, part in pieces.items():
        print(f"{piece_name}: faces={len(part.faces())} volume={part.volume:.3f} mm^3")
        export_stl(part, str(outdir / f"{name}.brep.stl"))
        export_step(part, str(outdir / f"{name}.step"))
    print(f"wrote dist/{name}.brep.stl, dist/{name}.step")
