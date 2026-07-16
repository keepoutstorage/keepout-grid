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
Split a generated GridFlock baseplate into its individual printable segments and
lay them out onto printer plates.

GridFlock renders the whole baseplate as a SINGLE mesh in which the segments are
spaced ~10 mm apart but are otherwise disjoint solids. This script:

  1. Loads the combined mesh (dist/<name>.stl by default),
  2. welds coincident vertices and splits it into its separate segment bodies,
  3. writes each segment to its own file with a numeric suffix
     (dist/<name>-1.stl, dist/<name>-2.stl, ...), each recentred on the origin,
  4. bin-packs the segment footprints onto build plates (default 256x256 mm, the
     Bambu Lab X1 Carbon) fitting the MAXIMUM number of segments per plate, and
  5. writes one Bambu-compatible 3MF per plate
     (dist/<name>-plate-1.3mf, ...), each containing that plate's segments
     arranged non-overlapping and centred on the bed, ready to slice.

Usage:
    uv run scripts/pack_plates.py [config.toml]
                                  [--stl PATH] [--outdir dist]
                                  [--plate 256] [--margin 5] [--gap 5]

The config is read only for `design_name` (output naming) and `bed_size`
(informational). Pass --stl to point at a specific combined mesh.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import tomllib
import uuid
import xml.sax.saxutils as sax
import zipfile
from pathlib import Path

# Producer string Bambu Studio stamps on its own projects.
_BBS_APP = "BambuStudio-02.02.01.60"

# Bambu project settings seed, lifted from the validated magnet-fit-tester
# project (X1 Carbon 0.4 nozzle, 0.08mm Extra Fine, its filament set + Textured
# PEI plate). Its presence is also what makes Bambu Studio load the file as a
# PROJECT — keeping the plate layout and the baked-in pause — instead of
# importing geometry only.
_PROJECT_SETTINGS = Path(__file__).resolve().parent / "templates" / "bambu_project_settings.json"

import numpy as np
import trimesh

REPO = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Splitting
# ---------------------------------------------------------------------------
def split_segments(stl_path: Path, weld_digits: int = 6):
    """Return the real segment bodies, largest first, recentred to z=0.

    weld_digits controls the vertex-merge tolerance (10**-digits mm). It must be
    fine enough NOT to collapse the fine puzzle-connector vertices: OpenSCAD emits
    a manifold mesh, and a coarse weld (e.g. digits=4 = 0.1 µm) fuses distinct
    connector vertices, corrupting a segment into a non-watertight shell with open
    edges. digits=6 (1 nm) welds OpenSCAD's coincident duplicates cleanly while
    leaving real geometry intact.
    """
    mesh = trimesh.load(stl_path, process=False)
    mesh.merge_vertices(digits_vertex=weld_digits)
    parts = mesh.split(only_watertight=False)
    if not len(parts):
        parts = [mesh]
    # Drop weld/triangulation slivers: keep anything within 5% of the largest area.
    areas = [float(p.area) for p in parts]
    keep_threshold = max(areas) * 0.05
    segs = [p for p, a in zip(parts, areas) if a >= keep_threshold]
    # Light cleanup so each segment is a clean closed solid (drop duplicate faces,
    # fix winding). GridFlock's connector unions leave coincident faces; this keeps
    # the shells watertight instead of non-manifold.
    for s in segs:
        s.update_faces(s.unique_faces())
        s.remove_unreferenced_vertices()
        trimesh.repair.fix_normals(s)
    # Largest footprint first (nicer numbering + better packing).
    segs.sort(key=lambda p: -(p.extents[0] * p.extents[1]))
    return segs


def _open_edges(mesh: trimesh.Trimesh, weld_digits: int = 6) -> int:
    """Count boundary (open) edges — edges used by exactly one face after welding.
    These are the holes slicers report; non-manifold edges (shared by >2 faces)
    are left out because GridFlock's connector unions create them harmlessly."""
    m = mesh.copy()
    m.merge_vertices(digits_vertex=weld_digits)
    edges = np.sort(m.edges_sorted, axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    return int((counts == 1).sum())


def recentre_xy_floor(seg: trimesh.Trimesh) -> trimesh.Trimesh:
    """Copy of the segment centred in X/Y with its base sitting on z=0."""
    s = seg.copy()
    b = s.bounds
    cx = (b[0][0] + b[1][0]) / 2.0
    cy = (b[0][1] + b[1][1]) / 2.0
    s.apply_translation([-cx, -cy, -b[0][2]])
    return s


# ---------------------------------------------------------------------------
# Plate packing (shelf / next-fit-decreasing, with optional 90° rotation)
# ---------------------------------------------------------------------------
class Placement:
    def __init__(self, seg, plate, x, y, w, h, rotated):
        self.seg = seg          # recentred Trimesh (z floored, xy centred)
        self.plate = plate      # 0-based plate index
        self.x = x              # min-corner position within the usable area
        self.y = y
        self.w = w              # footprint after optional rotation
        self.h = h
        self.rotated = rotated


def pack(segments, usable_w, usable_h, gap):
    """Shelf-pack footprints. Returns (placements, plate_count)."""
    items = []
    for seg in segments:
        w, h = float(seg.extents[0]), float(seg.extents[1])
        items.append((seg, w, h))
    # Tallest first.
    items.sort(key=lambda it: -max(it[1], it[2]))

    placements = []
    plate = 0
    cursor_x = 0.0           # left edge of next slot on current shelf
    shelf_y = 0.0            # bottom of current shelf
    shelf_h = 0.0            # tallest item on current shelf

    def fits_on_plate(w, h):
        return w <= usable_w + 1e-6 and h <= usable_h + 1e-6

    for seg, w0, h0 in items:
        # Choose orientation: prefer un-rotated, rotate only if it helps fit.
        options = [(w0, h0, False)]
        if abs(w0 - h0) > 1e-6:
            options.append((h0, w0, True))
        placed = False
        for w, h, rot in options:
            if not fits_on_plate(w, h):
                continue
            # Try current shelf.
            if cursor_x + w <= usable_w + 1e-6 and shelf_y + max(shelf_h, h) <= usable_h + 1e-6:
                placements.append(Placement(seg, plate, cursor_x, shelf_y, w, h, rot))
                cursor_x += w + gap
                shelf_h = max(shelf_h, h)
                placed = True
                break
            # Try a new shelf on the same plate.
            new_shelf_y = shelf_y + shelf_h + gap
            if new_shelf_y + h <= usable_h + 1e-6 and w <= usable_w + 1e-6:
                shelf_y, shelf_h, cursor_x = new_shelf_y, h, 0.0
                placements.append(Placement(seg, plate, cursor_x, shelf_y, w, h, rot))
                cursor_x += w + gap
                placed = True
                break
        if placed:
            continue
        # Doesn't fit on the current plate at all -> start a new plate.
        plate += 1
        cursor_x = shelf_y = shelf_h = 0.0
        w, h, rot = options[0]
        if not fits_on_plate(w, h) and len(options) > 1:
            w, h, rot = options[1]
        placements.append(Placement(seg, plate, 0.0, 0.0, w, h, rot))
        cursor_x = w + gap
        shelf_h = h

    return placements, plate + 1


# ---------------------------------------------------------------------------
# Bambu-compatible 3MF writing (one file per plate)
# ---------------------------------------------------------------------------
_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
    "</Types>"
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
    'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
    "</Relationships>"
)


def _mesh_xml(seg: trimesh.Trimesh) -> str:
    """Serialise a mesh as indexed 3MF geometry.

    The mesh MUST be welded first. Segments come from STLs (a triangle soup with
    3 unshared vertices per face); writing that verbatim gives every triangle its
    own vertices, so no edge is shared and Bambu reports "N*3 open edges", treats
    the model as broken, and — critically — cannot see the sealed magnet cavities,
    filling them with solid material. trimesh hides this because it welds on load;
    Bambu does not. Welding here makes the topology explicit and the voids real.
    """
    m = seg.copy()
    m.merge_vertices(digits_vertex=6)
    v = m.vertices
    f = m.faces
    vtx = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in v)
    tri = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f)
    return f"<mesh><vertices>{vtx}</vertices><triangles>{tri}</triangles></mesh>"


def _uid() -> str:
    return str(uuid.uuid4())


def _plate_centre(k: int, plate: float, cols: int):
    """Global bed-centre of plate k (0-based) in BambuStudio's plate grid.

    Plate 0 sits at the bed centre (plate/2, plate/2); further plates tile to the
    east (+x) and south (-y) on a square grid. The stride is measured from a
    Bambu-saved multi-plate project: plate 1 centre x=128, plate 2 centre
    x=435.2 -> 307.2 mm for a 256 mm bed (bed + 51.2)."""
    stride = plate * 1.2
    row, col = divmod(k, cols)
    return col * stride + plate / 2.0, -row * stride + plate / 2.0


def write_bambu_project_3mf(path: Path, placements, plate_count, plate, name, app_name,
                            pause_z=None, pause_gcode="M400 U1"):
    """Write ONE Bambu-Studio-compatible project holding every plate.

    Each segment becomes an object; build-item transforms place it at its packed
    spot on its plate (plates tiled in the BambuStudio grid); model_settings.config
    assigns each object to its plate so all plates load from this single file.

    If pause_z is given, a filament pause (Bambu custom_gcode type 1, default
    "M400 U1") is baked in at that layer top-Z on every plate — the same
    Metadata/custom_gcode_per_layer.xml a manual pause produces in Bambu Studio.
    """
    cols = max(1, math.ceil(math.sqrt(plate_count)))
    half = plate / 2.0

    # Per-plate: centre that plate's packed group, then resolve each object's
    # global translation (mesh is xy-centred on the origin, base on z=0).
    objects, items, ms_objects = [], [], []
    plate_members = {k: [] for k in range(plate_count)}
    for oid, pl in enumerate(placements, start=1):
        on = [q for q in placements if q.plate == pl.plate]
        minx = min(q.x for q in on); maxx = max(q.x + q.w for q in on)
        miny = min(q.y for q in on); maxy = max(q.y + q.h for q in on)
        off_x = (plate - (maxx - minx)) / 2.0 - minx
        off_y = (plate - (maxy - miny)) / 2.0 - miny

        seg = pl.seg.copy()
        if pl.rotated:
            seg.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 0, 1]))
        b = seg.bounds
        bed_cx = pl.x + off_x - b[0][0]      # object centre within this plate's bed (0..plate)
        bed_cy = pl.y + off_y - b[0][1]
        Cx, Cy = _plate_centre(pl.plate, plate, cols)
        tx = Cx - half + bed_cx
        ty = Cy - half + bed_cy

        u = _uid()
        objects.append(f'<object id="{oid}" p:UUID="{u}" type="model">{_mesh_xml(seg)}</object>')
        items.append(
            f'<item objectid="{oid}" p:UUID="{_uid()}" '
            f'transform="1 0 0 0 1 0 0 0 1 {tx:.5f} {ty:.5f} 0" printable="1"/>'
        )
        nm = sax.quoteattr(f"{name}-{oid}")
        # NOTE: deliberately no <mesh_stat> here. Bambu writes one on its own
        # saves to record a validated mesh; asserting it ourselves would claim a
        # clean bill of health we haven't earned and can mask Bambu's own model
        # error reporting. Let Bambu assess the mesh itself.
        ms_objects.append(
            f'<object id="{oid}"><metadata key="name" value={nm}/>'
            f'<metadata key="extruder" value="1"/>'
            f'<part id="1" subtype="normal_part"><metadata key="name" value={nm}/>'
            f'<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>'
            f'<metadata key="source_object_id" value="{oid - 1}"/>'
            f'<metadata key="source_volume_id" value="0"/></part></object>'
        )
        plate_members[pl.plate].append((oid, tx, ty))

    # model_settings.config: object table, one <plate> per plate, assemble list.
    plates_xml, assemble_xml = [], []
    for k in range(plate_count):
        insts = "".join(
            f'<model_instance><metadata key="object_id" value="{oid}"/>'
            f'<metadata key="instance_id" value="0"/></model_instance>'
            for oid, _, _ in plate_members[k]
        )
        plates_xml.append(
            f'<plate><metadata key="plater_id" value="{k + 1}"/>'
            f'<metadata key="plater_name" value=""/>'
            f'<metadata key="locked" value="false"/>{insts}</plate>'
        )
        for oid, tx, ty in plate_members[k]:
            assemble_xml.append(
                f'<assemble_item object_id="{oid}" instance_id="0" '
                f'transform="1 0 0 0 1 0 0 0 1 {tx:.5f} {ty:.5f} 0" offset="0 0 0"/>'
            )
    model_settings = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<config>'
        + "".join(ms_objects) + "".join(plates_xml)
        + "<assemble>" + "".join(assemble_xml) + "</assemble>"
        + "</config>"
    )

    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
        'requiredextensions="p">'
        # Bambu Studio only honours plates / custom gcode from a project it
        # recognises as its own; otherwise it shows "The 3mf is not from Bambu Lab,
        # load geometry data and color data only" and drops both. It identifies a
        # project by this producer metadata, so it must read as BambuStudio-<ver>.
        # Our own provenance goes in Designer instead.
        f'<metadata name="Application">{_BBS_APP}</metadata>'
        '<metadata name="BambuStudio:3mfVersion">1</metadata>'
        f"<metadata name=\"Designer\">{sax.escape(app_name)}</metadata>"
        f'<metadata name="CreationDate">{_dt.date.today().isoformat()}</metadata>'
        "<resources>" + "".join(objects) + "</resources>"
        f'<build p:UUID="{_uid()}">' + "".join(items) + "</build>"
        "</model>"
    )
    slice_info = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<config><header>'
        '<header_item key="X-BBL-Client-Type" value="slicer"/>'
        '<header_item key="X-BBL-Client-Version" value="02.00.00.00"/>'
        "</header></config>"
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", model_settings)
        z.writestr("Metadata/slice_info.config", slice_info)
        # REQUIRED: without a project_settings.config Bambu Studio does not treat
        # the file as its own project — it warns "The 3mf is not from Bambu Lab,
        # load geometry data and color data only" and silently drops BOTH the
        # plate layout and the custom-gcode pause. Verified by testing in the app.
        if _PROJECT_SETTINGS.exists():
            z.writestr("Metadata/project_settings.config",
                       _PROJECT_SETTINGS.read_text())
        # Per-plate filament sequence, mirroring what Bambu writes (empty = let
        # the slicer decide ordering).
        z.writestr("Metadata/filament_sequence.json", json.dumps(
            {f"plate_{k + 1}": {"nozzle_sequence": [], "optimal_assignment": [],
                                "sequence": []} for k in range(plate_count)}))
        if pause_z is not None:
            g = sax.escape(pause_gcode)
            plates_pause = "".join(
                f'<plate><plate_info id="{k + 1}"/>'
                f'<layer top_z="{pause_z:.6f}" type="1" extruder="1" color="" '
                f'extra="" gcode="{g}"/>'
                f'<mode value="MultiAsSingle"/></plate>'
                for k in range(plate_count)
            )
            custom_gcode = (
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<custom_gcodes_per_layer>" + plates_pause + "</custom_gcodes_per_layer>"
            )
            z.writestr("Metadata/custom_gcode_per_layer.xml", custom_gcode)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", nargs="?", default="config/billconch-v1.toml")
    ap.add_argument("--stl", default=None, help="combined mesh (default dist/<name>.stl)")
    ap.add_argument("--outdir", default="dist")
    ap.add_argument("--plate", type=float, default=256.0,
                    help="physical square plate size mm, for centring (X1C=256)")
    ap.add_argument("--usable", type=float, default=None,
                    help="usable packing area mm (default: the config's bed_size)")
    ap.add_argument("--gap", type=float, default=5.0, help="spacing between parts mm")
    args = ap.parse_args()

    cfg_path = (REPO / args.config) if not Path(args.config).is_absolute() else Path(args.config)
    with open(cfg_path, "rb") as f:
        doc = tomllib.load(f)
    name = doc.get("meta", {}).get("design_name") or cfg_path.stem

    outdir = (REPO / args.outdir) if not Path(args.outdir).is_absolute() else Path(args.outdir)
    stl = Path(args.stl) if args.stl else outdir / f"{name}.stl"
    if not stl.exists():
        raise SystemExit(f"ERROR: combined mesh not found: {stl}\n"
                         f"Run `just meshes {args.config}` (or generate.py) first.")

    # Pack within the same area the plate was segmented to fit (config bed_size),
    # so any segment that passed segmentation is guaranteed to fit a plate.
    bed = doc.get("size", {}).get("bed_size", [250, 250])
    usable_w = float(args.usable) if args.usable else float(bed[0])
    usable_h = float(args.usable) if args.usable else float(bed[1])

    segments = split_segments(stl)
    print(f"{name}: found {len(segments)} segment(s) in {stl.name}")

    # 1) per-segment files, numeric suffix
    seg_centred = []
    holed = []
    for i, seg in enumerate(segments, start=1):
        s = recentre_xy_floor(seg)
        seg_centred.append(s)
        out = outdir / f"{name}-{i}.stl"
        s.export(out)
        e = s.extents
        open_edges = _open_edges(s)   # holes = the real slicer blocker
        print(f"  segment {i}: {e[0]:.1f} x {e[1]:.1f} x {e[2]:.1f} mm, "
              f"{open_edges} open edge(s) -> {out.name}")
        if open_edges:
            holed.append(i)
    if holed:
        print(f"  WARNING: segment(s) {holed} have OPEN EDGES (holes) — slicers will flag "
              f"these. The vertex-weld tolerance (split_segments weld_digits) likely needs "
              f"adjusting.")

    # 2) pack onto plates and write ONE consolidated Bambu project (all plates)
    placements, plate_count = pack(seg_centred, usable_w, usable_h, args.gap)
    print(f"  packed into {plate_count} plate(s) of {args.plate:.0f}x{args.plate:.0f} mm "
          f"(usable {usable_w:.0f}x{usable_h:.0f}, {args.gap:.0f} mm gaps):")
    for k in range(plate_count):
        on_plate = [p for p in placements if p.plate == k]
        rots = sum(1 for p in on_plate if p.rotated)
        print(f"    plate {k + 1}: {len(on_plate)} segment(s)"
              f"{f', {rots} rotated 90°' if rots else ''}")

    out = outdir / f"{name}-plates.3mf"
    write_bambu_project_3mf(out, placements, plate_count, args.plate, name,
                            f"Keepout Storage pack_plates ({name})")
    print(f"  -> {out.name}  (single Bambu project, {plate_count} plate(s))")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
