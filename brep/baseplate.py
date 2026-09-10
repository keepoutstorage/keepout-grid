# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9"]
# ///
"""
build123d port of the GridFlock-generated Billconch baseplate
(models/baseplate.scad -> vendor/gridflock/gridflock.scad), restricted to
the feature set `config/billconch-50mm-v1.toml` actually uses -- see
`gridflock_layout.validate_supported()` and docs/brep-architecture.md for
the exact scope boundary (no puzzle connectors, click latches, magnets,
thumbscrews, vertical screws, stacked printing, or plate walls; those raise
NotImplementedError rather than silently building wrong geometry).

Unlike `bottle_holder.py` (one printable piece), a baseplate config typically
produces MULTIPLE physical segments (this drawer splits into 2, since the
plate doesn't fit the printer bed) -- `build()` returns one named piece per
segment, which `scripts/generate.py`'s already-multi-piece-capable STEP/mesh
export (Phase 2) handles unmodified.
"""
from __future__ import annotations

from pathlib import Path

from build123d import Part, Pos

from gridfinity_baseplate_profile import load_baseplate_profile_constants
from gridflock_constants import load_gridflock_constants
from gridflock_layout import plan_baseplate
from gridflock_segment import build_segment

REPO = Path(__file__).resolve().parent.parent
_PC = load_baseplate_profile_constants(REPO / "vendor")
_GC = load_gridflock_constants(REPO / "vendor")


def build(params: dict) -> dict[str, Part]:
    """One piece per physical segment, positioned exactly where GridFlock's
    `main()` would place it (including the `_segment_gap` between pieces),
    so a whole-assembly mesh comparison against the OpenSCAD reference is
    meaningful (see scripts/parity_check.py).
    """
    plan = plan_baseplate(params, _GC.segment_gap)
    cell_dims = tuple(params.get("BASEPLATE_DIMENSIONS", [50, 50]))

    pieces: dict[str, Part] = {}
    for seg in plan.segments:
        part = build_segment(seg, _PC, cell_dims, _GC.profile_height_raw, params)
        part = Pos(seg.position[0], seg.position[1], 0) * part
        part.label = f"segment_{seg.global_segment_index}"
        pieces[f"segment_{seg.global_segment_index}"] = part
    return pieces


if __name__ == "__main__":
    import sys
    import tomllib

    from build123d import export_step, export_stl

    config = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "config" / "billconch-50mm-v1.toml"
    with open(config, "rb") as f:
        doc = tomllib.load(f)
    params: dict = {}
    for section, value in doc.items():
        if section in ("meta", "floor_magnets"):
            continue
        if isinstance(value, dict):
            params.update(value)
        else:
            params[section] = value
    if "floor_magnets" in doc:
        params["floor_magnets"] = doc["floor_magnets"]

    pieces = build(params)
    outdir = REPO / "dist" / "dev"
    outdir.mkdir(parents=True, exist_ok=True)
    name = config.stem
    for piece_name, part in pieces.items():
        print(f"{piece_name}: faces={len(part.faces())} volume={part.volume:.3f} mm^3")
        export_stl(part, str(outdir / f"{name}.{piece_name}.brep.stl"))
        export_step(part, str(outdir / f"{name}.{piece_name}.step"))
    print(f"wrote {len(pieces)} piece(s) to {outdir}")
