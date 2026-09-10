# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9"]
# ///
"""
Bottle holder: a parametric Gridfinity-pitch base block (brep/keepout_base.py)
topped with a static, hand-modeled body imported from a captured STEP asset.

The grid stays fully parametric (units/partial_first/deck, same as every
other product). The mount body itself is NOT re-derived from parameters --
it's a real design (built in Fusion 360, exported to STEP, isolated from its
own copy of the base block via `scripts/step_import.py split` -- see
.claude/skills/step-to-brep/SKILL.md) captured once as brep/assets/<name>.step
and fused on as-is. `top_geometry` in config/*.toml names that asset
(repo-relative path); omitted, this renders just the base block -- the same
staged behavior the old placeholder pocket code used to provide before a
real design existed.

`[corner_magnets]` (optional, same keys as the baseplate's `[floor_magnets]`
-- see keepout_base.corner_magnet_pockets()) cuts one captive magnet pocket
into each of the block's 4 corner feet.

First real use case for the fractional (3, 1.5) base -- see
brep/keepout_base.py.
"""
from __future__ import annotations

from pathlib import Path

from build123d import Part, import_step

from keepout_base import CELL, corner_magnet_pockets, keepout_base_block

REPO = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "units": (3, 1.5),
    "partial_first": (False, False),
    "deck": 1.2,
    "top_geometry": None,
}


def build(params: dict) -> dict[str, Part]:
    """Single printable piece: the base block, optionally fused with a
    static top-geometry asset. `params` is the same flat dict
    scripts/generate.py turns into OpenSCAD -D flags.
    """
    units = tuple(params.get("units", DEFAULTS["units"]))
    partial_first = tuple(params.get("partial_first", DEFAULTS["partial_first"]))
    deck = params.get("deck", DEFAULTS["deck"])
    top_geometry = params.get("top_geometry", DEFAULTS["top_geometry"])

    block = keepout_base_block(units, deck, CELL, partial_first)

    if top_geometry:
        asset_path = (REPO / top_geometry).resolve()
        if not asset_path.exists():
            raise FileNotFoundError(
                f"bottle_holder: top_geometry asset not found: {asset_path} "
                f"(config value: {top_geometry!r})"
            )
        block = block + import_step(str(asset_path))

    corner_magnets = params.get("corner_magnets", {})
    if corner_magnets.get("enabled", False):
        for cut in corner_magnet_pockets(units, CELL, partial_first, corner_magnets):
            block = block - cut

    block.label = "bottle_holder"
    return {"bottle_holder": block}


if __name__ == "__main__":
    import sys
    import tomllib

    from build123d import export_step, export_stl

    config = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "config" / "bottle-holder-3x1.5.toml"
    with open(config, "rb") as f:
        doc = tomllib.load(f)
    # [corner_magnets] stays nested (matches scripts/generate.py's
    # skip_sections treatment) -- corner_magnet_pockets() reads it as a
    # dict, not flattened top-level keys.
    nested_sections = {"corner_magnets"}
    params: dict = {}
    for section, value in doc.items():
        if section == "meta":
            continue
        if section in nested_sections:
            params[section] = value
        elif isinstance(value, dict):
            params.update(value)
        else:
            params[section] = value

    pieces = build(params)
    outdir = REPO / "dist" / "dev"
    outdir.mkdir(parents=True, exist_ok=True)
    name = config.stem
    for piece_name, part in pieces.items():
        print(f"{piece_name}: faces={len(part.faces())} volume={part.volume:.3f} mm^3")
        export_stl(part, str(outdir / f"{name}.brep.stl"))
        export_step(part, str(outdir / f"{name}.step"))
    print(f"wrote dist/dev/{name}.brep.stl, dist/dev/{name}.step")
