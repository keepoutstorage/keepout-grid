"""
Parse Gridfinity BASEPLATE-pocket profile constants out of the vendored engine.

Sibling to `gridfinity_profile.py` (which parses the BLOCK-foot profile from
`standard.scad`/`base.scad`) -- this parses the separate, structurally similar
but numerically different profile GridFlock's baseplate pockets use, defined
in `vendor/gridfinity-rebuilt/src/core/gridfinity-baseplate.scad`. Same
binding rule applies (docs/brep-architecture.md #6): never hand-transcribe a
profile constant, always parse it from the engine.

Reuses `gridfinity_profile.parse_scad_constants()` -- same restricted
expression parser, different file and constant names.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from gridfinity_profile import Vec2, parse_scad_constants

REQUIRED = (
    "_BASEPLATE_PROFILE",
    "BASEPLATE_HEIGHT",
    "BASEPLATE_OUTER_DIAMETER",
    "BASEPLATE_OUTER_RADIUS",
    "BASEPLATE_INNER_RADIUS",
    "BASEPLATE_INNER_DIAMETER",
)


@dataclass(frozen=True)
class BaseplateProfileConstants:
    baseplate_profile: list[Vec2]
    baseplate_height: float
    baseplate_outer_diameter: float
    baseplate_outer_radius: float
    baseplate_inner_radius: float
    baseplate_inner_diameter: float


def load_baseplate_profile_constants(vendor_root: Path) -> BaseplateProfileConstants:
    """`vendor_root` is the repo's `vendor/` directory."""
    scad = vendor_root / "gridfinity-rebuilt" / "src" / "core" / "gridfinity-baseplate.scad"
    if not scad.exists():
        raise FileNotFoundError(scad)
    c = parse_scad_constants(scad, names=REQUIRED)
    return BaseplateProfileConstants(
        baseplate_profile=c["_BASEPLATE_PROFILE"],
        baseplate_height=c["BASEPLATE_HEIGHT"],
        baseplate_outer_diameter=c["BASEPLATE_OUTER_DIAMETER"],
        baseplate_outer_radius=c["BASEPLATE_OUTER_RADIUS"],
        baseplate_inner_radius=c["BASEPLATE_INNER_RADIUS"],
        baseplate_inner_diameter=c["BASEPLATE_INNER_DIAMETER"],
    )


if __name__ == "__main__":
    import sys

    repo = Path(__file__).resolve().parent.parent
    pc = load_baseplate_profile_constants(repo / "vendor")
    for field in pc.__dataclass_fields__:
        print(f"{field:24} {getattr(pc, field)}")

    # Sanity check: BASEPLATE_OUTER_RADIUS = 4.0 (8mm outer diameter, per the
    # Gridfinity spec), profile height = 4.65mm (matches the block foot's
    # own BASE_PROFILE_HEIGHT numerically, though the two profiles are
    # otherwise different curves).
    expected = {
        "baseplate_outer_radius": 4.0,
        "baseplate_height": 5,
    }
    ok = True
    for k, v in expected.items():
        got = getattr(pc, k)
        if got != v:
            print(f"MISMATCH: {k} parsed={got} expected={v}", file=sys.stderr)
            ok = False
    profile_height = pc.baseplate_profile[3][1]
    if abs(profile_height - 4.65) > 1e-9:
        print(f"MISMATCH: profile height parsed={profile_height} expected=4.65", file=sys.stderr)
        ok = False
    sys.exit(0 if ok else 1)
