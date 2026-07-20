# /// script
# requires-python = ">=3.11"
# dependencies = ["trimesh>=4.4", "numpy>=1.26", "manifold3d>=2.3"]
# ///
"""
Generate a small diagnostic print-test coupon as an STL.

These are the throwaway parts we use to isolate print-quality problems quickly
(minutes, not the full ~1h40m baseplate) — e.g. the ones that pinned the
under-extrusion down to volumetric flow. Two shapes:

  waffle  outer frame + internal cross-walls forming an NxN grid of open cells
          (reproduces thin walls, open cells the nozzle travels across, and
          top surfaces — the failure conditions of the real baseplate)
  pad     a solid block (big, uniform sparse-infill region to inspect; pause the
          print just before the top layers cap it — see bambu_printer.py watch)

Run with `uv` so deps auto-install:
    uv run scripts/make_test_coupon.py --shape waffle --out dist/coupon.stl
    uv run scripts/make_test_coupon.py --shape pad --size 50 --height 4 --out dist/pad.stl

Then wrap the STL into a printable Bambu project with the existing packer:
    uv run scripts/pack_plates.py <config.toml> --stl dist/coupon.stl --outdir dist
...and slice / print it with scripts/bambu_printer.py (see scripts/README.md).
"""
import argparse
import numpy as np
import trimesh


def _box(sx, sy, sz, cx, cy, cz):
    b = trimesh.creation.box(extents=(sx, sy, sz))
    b.apply_translation((cx, cy, cz))
    return b


def make_pad(size, height):
    return _box(size, size, height, 0, 0, height / 2)


def make_waffle(size, height, wall, cells, floor):
    parts = [_box(size, size, floor, 0, 0, floor / 2)]        # floor slab
    off = size / 2 - wall / 2
    parts += [_box(wall, size, height, -off, 0, height / 2),  # outer frame
              _box(wall, size, height, off, 0, height / 2),
              _box(size, wall, height, 0, -off, height / 2),
              _box(size, wall, height, 0, off, height / 2)]
    for i in range(1, cells):                                 # internal cross walls
        pos = -size / 2 + i * (size / cells)
        parts += [_box(wall, size, height, pos, 0, height / 2),
                  _box(size, wall, height, 0, pos, height / 2)]
    # union into ONE watertight body so pack_plates treats it as a single segment
    return trimesh.boolean.union(parts, engine="manifold")


def main():
    ap = argparse.ArgumentParser(description="Generate a diagnostic print-test coupon STL")
    ap.add_argument("--shape", choices=["waffle", "pad"], default="waffle")
    ap.add_argument("--out", default="test-coupon.stl")
    ap.add_argument("--size", type=float, default=45.0, help="footprint XY (mm)")
    ap.add_argument("--height", type=float, default=5.0, help="total height (mm)")
    ap.add_argument("--wall", type=float, default=3.0, help="waffle wall thickness (mm)")
    ap.add_argument("--cells", type=int, default=2, help="waffle grid = cells x cells")
    ap.add_argument("--floor", type=float, default=1.0, help="waffle floor thickness (mm)")
    a = ap.parse_args()

    if a.shape == "pad":
        mesh = make_pad(a.size, a.height)
    else:
        mesh = make_waffle(a.size, a.height, a.wall, a.cells, a.floor)

    mesh.export(a.out)
    print(f"wrote {a.out}  shape={a.shape}  bounds(mm)={np.round(mesh.bounds, 2).tolist()}  "
          f"watertight={mesh.is_watertight}")


if __name__ == "__main__":
    main()
