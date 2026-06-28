"""
Convert a mesh (STL/OBJ) to STEP using FreeCAD's CLI.

Run with FreeCAD's interpreter:
    freecadcmd scripts/mesh_to_step.py -- input.stl output.step

NOTE: OpenSCAD is a mesh kernel and cannot emit STEP. This produces a
*tessellated* solid (every print facet becomes a planar face), which is valid
STEP and imports into any CAD package, but it is NOT a parametric B-rep. Treat
the STL/3MF as the authoritative print geometry; the STEP is for CAD interchange.
"""
import sys

try:
    import Mesh
    import Part
except Exception as e:  # noqa: BLE001
    sys.exit(f"This script must run under FreeCAD (freecadcmd). Import failed: {e}")


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if len(argv) != 2:
        sys.exit("usage: freecadcmd mesh_to_step.py -- <input mesh> <output.step>")
    src, dst = argv
    mesh = Mesh.Mesh(src)
    shape = Part.Shape()
    # sewing tolerance in mm; small relative to a 42mm cell
    shape.makeShapeFromMesh(mesh.Topology, 0.05)
    try:
        shape = Part.makeSolid(shape)
    except Exception:  # noqa: BLE001
        pass  # fall back to exporting the (open) shell if it can't be solidified
    shape.exportStep(dst)
    print(f"wrote {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
