# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "trimesh>=4.4",
#   "numpy>=1.26",
#   "scipy>=1.11",
#   "networkx>=3.0",
# ]
# ///
"""
Post-generation step: cut captive floor-magnet pockets into each baseplate segment.

Pipeline position (run AFTER generate.py has produced dist/<name>.stl):

    generate.py  ->  dist/<name>.stl            (whole plate, segments spaced apart)
    add_floor_magnets.py (this)  ->  dist/<name>-<i>-magnets.stl   (per segment)
                                     dist/<name>-magnets-plates.3mf (one Bambu project)

What it does:
  1. Loads the combined baseplate mesh and splits it into its segments (reusing
     pack_plates.split_segments, so seam vs. outer edges are known from world
     position — the seam is the split line at the plate centre).
  2. For each segment, places FOUR magnet pockets, one near each corner:
       * outer corners (true plate corners) are inset from the outer edges;
       * inner corners (the seam side) are pulled inboard off the fragile seam.
     The magnet DIAMETER can differ per edge (the front/south border is narrow),
     driven by the [floor_magnets] block in the config.
  3. Calls OpenSCAD on scripts/add_floor_magnets.scad to difference the captive
     cavities out of each segment (thin skin below + the plate's own top as cap).
  4. Re-packs the magnet segments onto printer plates (reusing pack_plates) and
     writes a single Bambu project.

The magnets grab the safe's steel floor, so polarity is irrelevant.

Usage:
    uv run scripts/add_floor_magnets.py [config.toml]
                                        [--stl PATH] [--outdir dist]
                                        [--plate 256] [--usable N] [--gap 5]

Environment:
    OPENSCAD   OpenSCAD binary (default "openscad"; the repo needs a dev/nightly
               build — the same one generate.py uses).
"""
from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import trimesh

REPO = Path(__file__).resolve().parent.parent
SCAD = REPO / "scripts" / "add_floor_magnets.scad"
OPENSCAD = os.environ.get("OPENSCAD", "openscad")
EDGE_TOL = 1.0  # mm: how close a segment edge must be to the plate edge to be "outer"

# Reuse the proven split / pack / 3MF helpers from pack_plates.py.
sys.path.insert(0, str(REPO / "scripts"))
import pack_plates as pp  # noqa: E402


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def load_cfg(cfg_path: Path):
    with open(cfg_path, "rb") as f:
        doc = tomllib.load(f)
    name = doc.get("meta", {}).get("design_name") or cfg_path.stem
    fm = doc.get("floor_magnets", {})
    # Defaults chosen for the Billconch 50 mm plate (4.65 mm thick; borders
    # N=15, S=7.5, E/W=16.6 mm). ⌀5×2 fits every border incl. the narrow front.
    defaults = dict(
        enabled=True,
        plate_height=4.65,
        magnet_diameter=5.0,
        front_magnet_diameter=5.0,   # south border is only 7.5 mm wide
        magnet_thickness=2.0,
        skin=0.4,
        depth_clearance=0.15,
        diameter_clearance=0.15,
        sealed=True,
        inset_north=6.0,
        inset_south=4.5,             # keep the ⌀5 pocket inside the 7.5 mm front border
        inset_east=6.0,
        inset_west=6.0,
        inner_offset=12.0,           # seam-side magnets, inboard from the split line
    )
    defaults.update({k: fm[k] for k in fm if k in defaults})
    return name, defaults


# ---------------------------------------------------------------------------
# Corner placement
# ---------------------------------------------------------------------------
def corner_points(seg_bounds, global_bounds, cfg):
    """Return four [x, y, diameter] pocket centres for one segment (world frame).

    A segment corner is 'outer' on an axis when its edge coincides with the whole
    plate's edge; otherwise that edge is the seam and the magnet is pulled inboard
    by `inner_offset`. The magnet diameter switches to `front_magnet_diameter` on
    the narrow south (front) border.
    """
    (sx0, sy0, _), (sx1, sy1, _) = seg_bounds[0], seg_bounds[1]
    (gx0, gy0, _), (gx1, gy1, _) = global_bounds[0], global_bounds[1]
    cx = (sx0 + sx1) / 2.0
    cy = (sy0 + sy1) / 2.0

    pts = []
    for xe in (sx0, sx1):                         # the two vertical (X) edges
        x_outer_w = abs(xe - gx0) <= EDGE_TOL
        x_outer_e = abs(xe - gx1) <= EDGE_TOL
        if x_outer_w:
            x_inset = cfg["inset_west"]
        elif x_outer_e:
            x_inset = cfg["inset_east"]
        else:
            x_inset = cfg["inner_offset"]         # seam side
        x = xe + math.copysign(x_inset, cx - xe)

        for ye in (sy0, sy1):                     # the two horizontal (Y) edges
            is_south = abs(ye - gy0) <= EDGE_TOL   # gy0 = plate front (south)
            y_inset = cfg["inset_south"] if is_south else cfg["inset_north"]
            y = ye + math.copysign(y_inset, cy - ye)
            dia = cfg["front_magnet_diameter"] if is_south else cfg["magnet_diameter"]
            pts.append([round(x, 4), round(y, 4), float(dia)])
    return pts


def scad_points_literal(points):
    inner = ", ".join(f"[{x}, {y}, {d}]" for x, y, d in points)
    return f"[{inner}]"


# ---------------------------------------------------------------------------
# OpenSCAD invocation
# ---------------------------------------------------------------------------
def cut_pockets(seg_stl: Path, points, cfg, out_stl: Path):
    d = [
        "-D", f'segment_file="{seg_stl.as_posix()}"',
        "-D", f"points={scad_points_literal(points)}",
        "-D", f"plate_height={cfg['plate_height']}",
        "-D", f"magnet_thickness={cfg['magnet_thickness']}",
        "-D", f"skin={cfg['skin']}",
        "-D", f"depth_clearance={cfg['depth_clearance']}",
        "-D", f"diameter_clearance={cfg['diameter_clearance']}",
        "-D", f"sealed={'true' if cfg['sealed'] else 'false'}",
    ]
    cmd = [OPENSCAD, "-o", str(out_stl), "--export-format", "binstl", *d, str(SCAD)]
    print("  $", " ".join(cmd))
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", nargs="?", default="config/billconch-50mm-v1.toml")
    ap.add_argument("--stl", default=None, help="combined plate mesh (default dist/<name>.stl)")
    ap.add_argument("--outdir", default="dist")
    ap.add_argument("--plate", type=float, default=256.0)
    ap.add_argument("--usable", type=float, default=None)
    ap.add_argument("--gap", type=float, default=5.0)
    args = ap.parse_args()

    cfg_path = (REPO / args.config) if not Path(args.config).is_absolute() else Path(args.config)
    name, cfg = load_cfg(cfg_path)
    if not cfg["enabled"]:
        print(f"[floor_magnets] enabled = false in {cfg_path.name}; nothing to do.")
        return 0

    if not SCAD.exists():
        sys.exit(f"ERROR: missing {SCAD}")

    outdir = (REPO / args.outdir) if not Path(args.outdir).is_absolute() else Path(args.outdir)
    stl = Path(args.stl) if args.stl else outdir / f"{name}.stl"
    if not stl.exists():
        sys.exit(f"ERROR: combined mesh not found: {stl}\n"
                 f"Run `just generate {args.config}` (or generate.py) first.")

    combined = trimesh.load(stl, process=False)
    gbounds = combined.bounds
    segments = pp.split_segments(stl)
    print(f"{name}: {len(segments)} segment(s); plate bounds "
          f"X[{gbounds[0][0]:.1f},{gbounds[1][0]:.1f}] Y[{gbounds[0][1]:.1f},{gbounds[1][1]:.1f}]")

    magnet_segs = []
    tmp_files = []
    for i, seg in enumerate(segments, start=1):
        pts_world = corner_points(seg.bounds, gbounds, cfg)

        # Recentre the segment (and the points with it) into the frame the .scad
        # expects: xy-centred, base on z = 0.
        b = seg.bounds
        cxy = [(b[0][0] + b[1][0]) / 2.0, (b[0][1] + b[1][1]) / 2.0]
        seg_c = pp.recentre_xy_floor(seg)
        pts_c = [[round(x - cxy[0], 4), round(y - cxy[1], 4), d] for x, y, d in pts_world]

        tmp = outdir / f"{name}-{i}.__magsrc__.stl"
        seg_c.export(tmp)
        tmp_files.append(tmp)

        out_stl = outdir / f"{name}-{i}-magnets.stl"
        dias = sorted({p[2] for p in pts_c})
        print(f"  segment {i}: {seg_c.extents[0]:.1f} x {seg_c.extents[1]:.1f} mm, "
              f"4 pockets ⌀{'/'.join(f'{d:g}' for d in dias)} mm -> {out_stl.name}")
        cut_pockets(tmp, pts_c, cfg, out_stl)

        m = trimesh.load(out_stl, process=False)
        open_edges = pp._open_edges(m)
        if open_edges:
            print(f"    WARNING: {open_edges} open edge(s) after cut — check the mesh.")
        magnet_segs.append(pp.recentre_xy_floor(m))

    for t in tmp_files:
        t.unlink(missing_ok=True)

    # Re-pack the magnet segments onto plates (same logic as pack_plates).
    bed = tomllib.loads(cfg_path.read_text()).get("size", {}).get("bed_size", [250, 250])
    usable = float(args.usable) if args.usable else float(bed[0])
    placements, plate_count = pp.pack(magnet_segs, usable, usable, args.gap)
    # Auto-pause height = top of the magnet cavity (walls done, before the cap
    # bridges over) = skin + magnet_thickness + depth_clearance. Baking the pause
    # here means every generated magnet plate stops for magnet insertion.
    pause_z = cfg["skin"] + cfg["magnet_thickness"] + cfg["depth_clearance"]
    out_3mf = outdir / f"{name}-magnets-plates.3mf"
    pp.write_bambu_project_3mf(out_3mf, placements, plate_count, args.plate, f"{name}-magnets",
                               f"Keepout Storage add_floor_magnets ({name})",
                               pause_z=pause_z)
    print(f"  packed into {plate_count} plate(s), pause baked at top_z={pause_z:.2f} mm "
          f"-> {out_3mf.name}")
    print(f"\nDone. The print pauses at {pause_z:.2f} mm (pockets open) — insert the "
          f"magnets, then resume and the printer bridges the cap closed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
