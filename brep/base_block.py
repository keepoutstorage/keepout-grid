# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9"]
# ///
"""
build123d port of models/base_block.scad -- a blank Gridfinity base block:
feet plus a flat deck. The platform you build products on; supports
fractional sizes such as [3, 1.5] via brep/keepout_base.py.

First product ported per docs/brep-architecture.md #5.2 step 4. Parity
against the OpenSCAD original is gated by `just parity` (Phase 1); this file
just wires keepout_base_block() up to the config schema
scripts/generate.py's `[meta] brep` routing expects.

Render via the generic pipeline:
    uv run scripts/generate.py config/block-3x1.5.toml
Or standalone (mirrors modules/keepout_base.scad's port, useful for
iterating on this file without the full generate.py plumbing):
    uv run brep/base_block.py [config.toml]
"""
from __future__ import annotations

from pathlib import Path

from build123d import Part

from keepout_base import CELL, keepout_base_block

REPO = Path(__file__).resolve().parent.parent

# Mirrors models/base_block.scad's Customizer defaults.
DEFAULTS = {
    "units": (3, 1.5),
    "partial_first": (False, False),
    "deck": 1.2,
}


def build(params: dict) -> dict[str, Part]:
    """Return {piece_name: Part} -- one entry per printable piece (see
    scripts/generate.py's brep routing, docs/brep-architecture.md #5.2.2).
    `params` is the same flat dict generate.py turns into OpenSCAD -D flags;
    only the keys this model uses are read here, same as unused -D flags
    are silently ignored by the .scad Customizer.

    base_block is a single printed piece: feet and deck are fused into one
    solid, never shipped separately.
    """
    units = tuple(params.get("units", DEFAULTS["units"]))
    partial_first = tuple(params.get("partial_first", DEFAULTS["partial_first"]))
    deck = params.get("deck", DEFAULTS["deck"])

    block = keepout_base_block(units, deck, CELL, partial_first)
    block.label = "base_block"
    return {"base_block": block}


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build123d import export_step, export_stl

    from keepout_base import load_block_config

    config = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "config" / "block-3x1.5.toml"
    cfg = load_block_config(config)
    params = {"units": list(cfg.units), "partial_first": list(cfg.partial_first), "deck": cfg.deck}

    pieces = build(params)
    outdir = REPO / "dist"
    outdir.mkdir(parents=True, exist_ok=True)
    name = config.stem
    for piece_name, part in pieces.items():
        print(f"{piece_name}: faces={len(part.faces())} volume={part.volume:.3f} mm^3")
        export_stl(part, str(outdir / f"{name}.brep.stl"))
        export_step(part, str(outdir / f"{name}.step"))
    print(f"wrote dist/{name}.brep.stl, dist/{name}.step")
