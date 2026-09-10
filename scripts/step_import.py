# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9", "cairosvg"]
# ///
"""
Inspect, render, and split a hand-modeled STEP file (e.g. a Fusion 360
export) built on top of a keepout-grid base block.

Part of the step-to-brep workflow (.claude/skills/step-to-brep/SKILL.md):
capture a real design's non-parametric "topper" geometry once, as a static
brep/assets/<name>.step, while the grid/base stays fully parametric via
brep/keepout_base.py. Read docs/brep-architecture.md before changing this --
its Constraints section (one geometry kernel: build123d, no FreeCAD/CadQuery)
is binding.

Subcommands:
  inspect <step>
      Solid count, bounding box, volume -- the first thing to look at.
  faces <step>
      Every face with its analytic geometry (plane normal, cylinder/cone
      axis + radius, torus radii; splines flagged), sorted by z. The
      measurement tool for REMODELING a part parametrically from a
      reference STEP: read wall thicknesses, hole diameters, corner radii
      and feature positions straight off the B-rep instead of estimating
      from bounding boxes (which lie -- a quarter-cylinder's bbox is one
      radius wide, but that says nothing about where its axis is).
  render <step> [--out-dir DIR] [--views iso,front,top,right] [--name NAME]
      Headless multi-view line-art PNGs (build123d's HLR projection +
      ExportSVG, rasterized via cairosvg). Read every one before trusting
      any number.
  split <step> --units W,H [--partial-first X,Y] [--deck D] --out ASSET.step
      Builds keepout_base_block(units, deck, CELL, partial_first) and
      verifies it is FULLY CONTAINED in the STEP (base - mount must be
      empty) before writing (mount - base) to --out. Refuses -- does not
      guess an offset -- if the frames don't match.

Usage:
  uv run scripts/step_import.py inspect ~/Desktop/prints/bottle_mount.step
  uv run scripts/step_import.py faces   ~/Desktop/prints/"1x1 dispenser.step"
  uv run scripts/step_import.py render  ~/Desktop/prints/bottle_mount.step --out-dir dist/previews
  uv run scripts/step_import.py split   ~/Desktop/prints/bottle_mount.step \
      --units 3,1.5 --partial-first false,false --deck 1.2 \
      --out brep/assets/bottle_mount_top.step
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# cairosvg's cairocffi dlopen()s the system cairo lib by name; on macOS with
# Homebrew's cairo (not on the default dyld search path for a uv-managed
# venv), it isn't found unless this is set BEFORE cairosvg is imported.
# Harmless where cairo is already resolvable (e.g. Linux CI with libcairo2).
os.environ.setdefault("DYLD_FALLBACK_LIBRARY_PATH", "/opt/homebrew/lib")


def _load_keepout_base():
    """brep/*.py modules import each other with bare names, so brep/ must be
    on sys.path -- same trick scripts/generate.py's load_brep_module uses.
    """
    sys.path.insert(0, str(REPO / "brep"))
    import keepout_base

    return keepout_base


def cmd_inspect(args: argparse.Namespace) -> int:
    from build123d import import_step

    shape = import_step(args.step)
    solids = list(shape.solids())
    bb = shape.bounding_box()
    print(f"file: {args.step}")
    print(f"solids: {len(solids)}")
    print(f"bbox: min={bb.min} max={bb.max} size={bb.size}")
    print(f"volume: {shape.volume:.3f} mm^3")
    if len(solids) > 1:
        for i, s in enumerate(solids):
            sbb = s.bounding_box()
            print(f"  solid {i}: volume={s.volume:.3f} mm^3 bbox min={sbb.min} max={sbb.max}")
    return 0


def cmd_faces(args: argparse.Namespace) -> int:
    import math

    from build123d import import_step

    shape = import_step(args.step)
    rows = []
    for f in shape.faces():
        kind = str(f.geom_type).split(".")[-1]
        bb = f.bounding_box()
        ad = f.geom_adaptor()
        info = ""
        try:
            if kind == "PLANE":
                n = ad.Position().Direction()
                p = ad.Position().Location()
                info = f"n=({n.X():+.2f},{n.Y():+.2f},{n.Z():+.2f}) at=({p.X():.3f},{p.Y():.3f},{p.Z():.3f})"
            elif kind == "CYLINDER":
                c = ad.Cylinder()
                a, l = c.Axis().Direction(), c.Axis().Location()
                info = f"r={c.Radius():.4f} axis=({a.X():+.2f},{a.Y():+.2f},{a.Z():+.2f}) at=({l.X():.3f},{l.Y():.3f},{l.Z():.3f})"
            elif kind == "CONE":
                c = ad.Cone()
                a, l = c.Axis().Direction(), c.Axis().Location()
                info = (
                    f"half_angle={math.degrees(c.SemiAngle()):.2f} ref_r={c.RefRadius():.4f} "
                    f"axis=({a.X():+.2f},{a.Y():+.2f},{a.Z():+.2f}) at=({l.X():.3f},{l.Y():.3f},{l.Z():.3f})"
                )
            elif kind == "TORUS":
                t = ad.Torus()
                l = t.Axis().Location()
                info = f"R={t.MajorRadius():.4f} r={t.MinorRadius():.4f} at=({l.X():.3f},{l.Y():.3f},{l.Z():.3f})"
        except Exception as e:  # noqa: BLE001
            info = f"({e})"
        rows.append((bb.min.Z, kind, bb, f.area, info))
    rows.sort(key=lambda r: (r[0], r[1]))
    print(f"file: {args.step}\nfaces: {len(rows)}")
    for _, kind, bb, area, info in rows:
        print(
            f"{kind:9s} z=[{bb.min.Z:8.3f},{bb.max.Z:8.3f}] x=[{bb.min.X:7.2f},{bb.max.X:7.2f}] "
            f"y=[{bb.min.Y:7.2f},{bb.max.Y:7.2f}] A={area:9.2f}  {info}"
        )
    return 0


VIEW_DIRECTIONS = {
    "iso": (1, -1, 1),
    "front": (0, -1, 0),
    "top": (0, 0, 1),
    "right": (1, 0, 0),
}

# project_to_viewport's default viewport_up (0, 0, 1) is parallel to a
# straight-down/up view direction -- degenerate camera (zero-norm cross
# product). Only "top" needs an override among the views above.
VIEW_UP_OVERRIDES = {
    "top": (0, 1, 0),
}


def cmd_render(args: argparse.Namespace) -> int:
    from build123d import ExportSVG, LineType, import_step

    import cairosvg

    shape = import_step(args.step)
    center = shape.bounding_box().center()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = args.name or Path(args.step).stem
    views = [v.strip() for v in args.views.split(",") if v.strip()]

    written = []
    for view in views:
        direction = VIEW_DIRECTIONS.get(view)
        if direction is None:
            sys.exit(f"ERROR: unknown view {view!r} (known: {', '.join(VIEW_DIRECTIONS)})")
        origin = (
            center.X + direction[0] * 300,
            center.Y + direction[1] * 300,
            center.Z + direction[2] * 300,
        )
        viewport_up = VIEW_UP_OVERRIDES.get(view, (0, 0, 1))
        visible, hidden = shape.project_to_viewport(
            viewport_origin=origin, viewport_up=viewport_up, look_at=center
        )

        exporter = ExportSVG(line_weight=0.3)
        exporter.add_layer("visible", line_color=(0, 0, 0))
        exporter.add_layer("hidden", line_color=(160, 160, 160), line_type=LineType.DASHED)
        exporter.add_shape(visible, layer="visible")
        exporter.add_shape(hidden, layer="hidden")

        svg_path = out_dir / f"{name}_{view}.svg"
        png_path = out_dir / f"{name}_{view}.png"
        exporter.write(str(svg_path))
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=3, background_color="white")
        written.append(png_path)
        print(f"[render] -> {png_path}")

    print(f"\n{len(written)} view(s) written to {out_dir}. Read each PNG before trusting it.")
    return 0


def _parse_pair(s: str, cast=float):
    parts = s.split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"expected 'a,b', got {s!r}")
    return tuple(cast(p) for p in parts)


def _parse_bool_pair(s: str):
    parts = s.split(",")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError(f"expected 'a,b', got {s!r}")
    return tuple(p.strip().lower() in ("true", "1", "yes") for p in parts)


# brep/bottle_holder.py (and any future top_geometry consumer) fuses this
# asset onto keepout_base_block(...) with a plain `+`. top_only's bottom
# face is, by construction, EXACTLY coincident with the base's deck-top
# face (zero gap, zero overlap) -- and OCCT's boolean fuse does not merge
# two solids that only share a face into one solid, no matter the glue/
# tolerance options (verified empirically: it stays a valid but separate
# 2-solid compound). This mirrors a documented lesson from a prior project
# in this workspace (Harappa Gate Connector: "coincident faces break
# booleans") -- the fix is the same one: a thin, genuine 3D overlap across
# the seam, not a bigger/fuzzier touch. WELD_MARGIN extends top_only's own
# real bottom face (whatever its shape -- never a full-rectangle guess,
# which would risk plugging a void the real design left open) by a hair in
# BOTH directions, so it truly interpenetrates both base and its own body.
# Verified (scratch testing, see chat history) to survive a STEP export/
# re-import round trip and to introduce <0.02 mm^3 of excess material
# (out of ~150,000 mm^3) -- far below anything an FDM printer resolves.
WELD_MARGIN = 0.01


def _welded(top_only, deck_top: float):
    from build123d import extrude

    bottom_faces = [f for f in top_only.faces() if abs(f.center().Z - deck_top) < 1e-3]
    if not bottom_faces:
        sys.exit(
            "ERROR: could not find top_only's bottom face at z="
            f"{deck_top} to weld -- inspect the geometry before proceeding."
        )
    slab = None
    for face in bottom_faces:
        # face.normal_at() points -Z (downward, out of the solid); +amount
        # extrudes INTO the base, -amount extrudes UP into top_only's own
        # body -- both needed for genuine overlap on each side of the seam.
        piece = extrude(face, amount=WELD_MARGIN) + extrude(face, amount=-WELD_MARGIN)
        slab = piece if slab is None else slab + piece
    return top_only + slab


def cmd_split(args: argparse.Namespace) -> int:
    from build123d import export_step, import_step

    keepout_base = _load_keepout_base()

    units = _parse_pair(args.units)
    partial_first = _parse_bool_pair(args.partial_first)

    mount = import_step(args.step)
    base = keepout_base.keepout_base_block(units, args.deck, keepout_base.CELL, partial_first)
    deck_top = keepout_base.keepout_deck_top(args.deck)

    leftover = base - mount
    leftover_volume = leftover.volume
    if leftover_volume > 1e-6:
        sys.exit(
            "ERROR: the parametric base block is NOT fully contained in "
            f"{args.step} (base - mount leftover volume = {leftover_volume:.6f} mm^3, "
            f"{len(list(leftover.solids()))} solid(s)). This means the STEP's "
            "coordinate frame doesn't match keepout_base_block()'s -- do not "
            "guess an offset; re-check the source model's origin/orientation "
            "against --units/--partial-first/--deck before retrying."
        )

    top_only = mount - base
    solids = list(top_only.solids())
    if len(solids) != 1:
        sys.exit(
            f"ERROR: expected exactly one solid after subtracting the base, got "
            f"{len(solids)}. Inspect the result before writing an asset from it."
        )

    top_only = _welded(top_only, deck_top)
    welded_solids = list(top_only.solids())
    if len(welded_solids) != 1:
        sys.exit(
            f"ERROR: welding the seam produced {len(welded_solids)} solids, "
            "expected 1 -- inspect before writing an asset from it."
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    top_only.label = out.stem
    export_step(top_only, str(out))

    bb = top_only.bounding_box()
    print(f"base volume:      {base.volume:.3f} mm^3")
    print(f"mount volume:     {mount.volume:.3f} mm^3")
    print(f"top_only volume:  {top_only.volume:.3f} mm^3  (includes a {WELD_MARGIN} mm weld overlap)")
    print(f"top_only bbox:    min={bb.min} max={bb.max}")
    print(f"wrote {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="solid count, bbox, volume")
    p_inspect.add_argument("step")
    p_inspect.set_defaults(func=cmd_inspect)

    p_faces = sub.add_parser("faces", help="every face with its analytic geometry, sorted by z")
    p_faces.add_argument("step")
    p_faces.set_defaults(func=cmd_faces)

    p_render = sub.add_parser("render", help="headless multi-view PNGs")
    p_render.add_argument("step")
    p_render.add_argument("--out-dir", default=str(REPO / "dist" / "previews"))
    p_render.add_argument("--views", default="iso,front,top,right")
    p_render.add_argument("--name", default=None)
    p_render.set_defaults(func=cmd_render)

    p_split = sub.add_parser(
        "split", help="verify + isolate the static top-only geometry above a keepout base block"
    )
    p_split.add_argument("step")
    p_split.add_argument("--units", required=True, help="e.g. 3,1.5")
    p_split.add_argument("--partial-first", default="false,false", help="e.g. false,false")
    p_split.add_argument("--deck", type=float, default=1.2)
    p_split.add_argument("--out", required=True)
    p_split.set_defaults(func=cmd_split)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
