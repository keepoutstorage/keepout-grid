"""
Parse GridFlock's own hardcoded layout literals out of the vendored generator.

GridFlock (`vendor/gridflock/gridflock.scad`) restates a couple of numbers
that happen to match the vendored Gridfinity engine rather than deriving them
(`_profile_height_raw = 4.65`, matching the engine's baseplate profile
height) plus its own layout constant (`_segment_gap = 10`, the mm gap it
puts between adjacent printed segments). Per docs/brep-architecture.md #6's
binding rule, extended one layer up: parse these from GridFlock itself
rather than hand-transcribing them, so a GridFlock vendor bump can't
silently desync this port.

Reuses `gridfinity_profile.parse_scad_constants()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from gridfinity_profile import parse_scad_constants

REQUIRED = (
    "_profile_height_raw",
    "_segment_gap",
)


@dataclass(frozen=True)
class GridflockConstants:
    profile_height_raw: float
    segment_gap: float


def load_gridflock_constants(vendor_root: Path) -> GridflockConstants:
    """`vendor_root` is the repo's `vendor/` directory."""
    scad = vendor_root / "gridflock" / "gridflock.scad"
    if not scad.exists():
        raise FileNotFoundError(scad)
    c = parse_scad_constants(scad, names=REQUIRED)
    return GridflockConstants(
        profile_height_raw=c["_profile_height_raw"],
        segment_gap=c["_segment_gap"],
    )


if __name__ == "__main__":
    import sys

    repo = Path(__file__).resolve().parent.parent
    gc = load_gridflock_constants(repo / "vendor")
    for field in gc.__dataclass_fields__:
        print(f"{field:20} {getattr(gc, field)}")

    expected = {"profile_height_raw": 4.65, "segment_gap": 10}
    ok = True
    for k, v in expected.items():
        got = getattr(gc, k)
        if got != v:
            print(f"MISMATCH: {k} parsed={got} expected={v}", file=sys.stderr)
            ok = False
    sys.exit(0 if ok else 1)
