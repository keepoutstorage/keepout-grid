# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9", "trimesh>=4", "numpy", "rtree"]
# ///
"""
Parity gate (docs/brep-architecture.md #5.1 step 4): render the same config
through both pipelines -- OpenSCAD -> STL and the config's `[meta] brep`
module -> STL -- and compare the resulting meshes. Model-agnostic: works for
any config with both `[meta] model` and `[meta] brep` set (base blocks,
the baseplate, ...), not just the one it was first built for.

Metric: two-sided Hausdorff distance (point-to-surface, not vertex-to-vertex,
so differing tessellation density between the two pipelines doesn't bias the
result) restricted to the foot/pocket region (z <= a reference profile
height -- see --profile-height), plus a whole-model volume delta as a
secondary sanity check.

Pass threshold: max deviation < 0.05 mm (vs. the 0.25 mm/side clearance
budget parts mate against). This threshold is NOT tunable -- see
docs/brep-architecture.md #6. A failing parity check means the brep port is
wrong; fix the geometry.

Engraved text (e.g. the baseplate's segment numbers) is excluded from BOTH
renders for this comparison (`numbering` forced off, if the config/brep
module has that key) -- OpenSCAD's and OCCT's font backends render glyphs
differently and will never agree to 0.05mm even with the same nominal font,
so holding them to this gate would be meaningless. Numbering is unaffected
in normal (non-parity) renders; verify it visually instead.

Usage:
    uv run scripts/parity_check.py [config.toml]

Environment:
    OPENSCAD   OpenSCAD binary (default: "openscad")
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OPENSCAD = os.environ.get("OPENSCAD", "openscad")
THRESHOLD_MM = 0.05


def render_openscad_stl(main_scad: Path, params: dict, out_stl: Path) -> None:
    sys.path.insert(0, str(REPO / "scripts"))
    import generate as gen  # local import: scripts/generate.py, PEP723 script but importable as a module

    flags = gen.d_flags(params)
    cmd = [OPENSCAD, "-o", str(out_stl), "--export-format", "binstl", *flags, str(main_scad)]
    print("  $", " ".join(cmd))
    subprocess.run(cmd, check=True)


def render_brep_stl(brep_path: Path, params: dict, out_stl: Path) -> None:
    sys.path.insert(0, str(REPO / "scripts"))
    import generate as gen

    from build123d import export_stl

    pieces = gen.brep_pieces(brep_path, params)
    fused = gen.fuse_pieces(pieces)
    export_stl(fused, str(out_stl))


def foot_region_points(mesh, profile_height: float, count: int = 60_000):
    import numpy as np

    import trimesh

    pts, _ = trimesh.sample.sample_surface(mesh, count)
    mask = pts[:, 2] <= profile_height + 1e-6
    return pts[mask]


def two_sided_hausdorff(mesh_a, mesh_b, profile_height: float) -> dict:
    import trimesh

    pts_a = foot_region_points(mesh_a, profile_height)
    pts_b = foot_region_points(mesh_b, profile_height)

    _, dist_a_to_b, _ = trimesh.proximity.closest_point(mesh_b, pts_a)
    _, dist_b_to_a, _ = trimesh.proximity.closest_point(mesh_a, pts_b)

    return {
        "a_to_b_max": float(dist_a_to_b.max()),
        "b_to_a_max": float(dist_b_to_a.max()),
        "hausdorff_max": float(max(dist_a_to_b.max(), dist_b_to_a.max())),
        "a_to_b_mean": float(dist_a_to_b.mean()),
        "b_to_a_mean": float(dist_b_to_a.mean()),
        "n_samples": int(len(pts_a) + len(pts_b)),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", nargs="?", default=str(REPO / "config" / "block-3x1.5.toml"))
    ap.add_argument("--profile-height", type=float, default=None,
                     help="z cutoff for the Hausdorff sample (default: the block foot's "
                          "BASE_PROFILE_HEIGHT; pass the baseplate pocket's profile height "
                          "explicitly for baseplate configs)")
    args = ap.parse_args()
    config_path = Path(args.config).resolve()
    if not config_path.exists():
        sys.exit(f"ERROR: config not found: {config_path}")

    sys.path.insert(0, str(REPO / "scripts"))
    sys.path.insert(0, str(REPO / "brep"))
    import generate as gen

    meta, params = gen.load_params(config_path)
    model = meta.get("model")
    brep_rel = meta.get("brep")
    if not model or not brep_rel:
        sys.exit(f"ERROR: {config_path} needs both [meta] model and [meta] brep set for parity checking")
    main_scad = (REPO / model).resolve()
    brep_path = (REPO / brep_rel).resolve()

    # Numbering (or any engraved text) is excluded from the parity render --
    # see module docstring. Harmless no-op for configs without this key.
    parity_params = {**params, "numbering": False}

    profile_height = args.profile_height
    if profile_height is None:
        from gridfinity_profile import load_profile_constants

        profile_height = load_profile_constants(REPO / "vendor").base_profile_height

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        scad_stl = tmp / "openscad.stl"
        brep_stl = tmp / "brep.stl"

        print(f"[openscad] rendering {config_path.name}")
        render_openscad_stl(main_scad, parity_params, scad_stl)
        print(f"[brep]     rendering {config_path.name}")
        render_brep_stl(brep_path, parity_params, brep_stl)

        import trimesh

        mesh_scad = trimesh.load(scad_stl)
        mesh_brep = trimesh.load(brep_stl)

        print(f"openscad mesh: {len(mesh_scad.vertices)} verts, "
              f"watertight={mesh_scad.is_watertight}, volume={mesh_scad.volume:.4f} mm^3")
        print(f"brep     mesh: {len(mesh_brep.vertices)} verts, "
              f"watertight={mesh_brep.is_watertight}, volume={mesh_brep.volume:.4f} mm^3")

        volume_delta = abs(mesh_scad.volume - mesh_brep.volume)
        print(f"volume delta: {volume_delta:.4f} mm^3 "
              f"({100 * volume_delta / mesh_scad.volume:.4f}%)")

        result = two_sided_hausdorff(mesh_scad, mesh_brep, profile_height)
        print(f"z<={profile_height}mm-region Hausdorff distance: max={result['hausdorff_max']:.5f} mm "
              f"(a->b {result['a_to_b_max']:.5f}, b->a {result['b_to_a_max']:.5f}), "
              f"mean=({result['a_to_b_mean']:.5f}, {result['b_to_a_mean']:.5f}) mm, "
              f"n={result['n_samples']}")

        passed = result["hausdorff_max"] < THRESHOLD_MM
        status = "PASS" if passed else "FAIL"
        print(f"\n{status}: max deviation {result['hausdorff_max']:.5f} mm "
              f"({'<' if passed else '>='} {THRESHOLD_MM} mm threshold)")
        return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
