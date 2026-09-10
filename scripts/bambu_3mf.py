# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "trimesh>=4.4",
#   "numpy>=1.26",
# ]
# ///
"""
Write a Bambu-Studio-compatible 3MF project directly from brep-generated
piece meshes -- one printable piece per plate, no bin-packing.

Extracted from the old scripts/pack_plates.py + scripts/add_floor_magnets.py
pipeline. That pipeline existed to un-combine GridFlock's single OpenSCAD
mesh (segments spaced ~10mm apart in one STL) into separate, individually
plated bodies -- hence the mesh-splitting and shelf-packing. brep/*.py
already emits separate, correctly-shaped per-piece meshes directly
(scripts/generate.py's piece_stls), so there's nothing left
to split or pack: every piece just gets centered on its own plate.

The XML-writing code (`_mesh_xml`, `_plate_centre`, `write_bambu_project_3mf`)
is carried over unchanged from `pack_plates.py` -- same format, still
"meets Bambu Lab's standards" the same way it always did; only the
packing/splitting is gone.

Usage (standalone):
    uv run scripts/bambu_3mf.py OUT.3mf NAME SEG1.stl [SEG2.stl ...] [--pause-z Z] [--layout single]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import uuid
import xml.sax.saxutils as sax
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh

# Producer string Bambu Studio stamps on its own projects. Bambu Studio only
# honours plates/custom-gcode from a project it recognises as its own; it
# identifies one by this producer metadata.
_BBS_APP = "BambuStudio-02.02.01.60"

# Bambu project settings seed (X1 Carbon 0.4 nozzle, validated PETG recipe --
# see ../PRINT-SETTINGS.md). Its presence is what makes Bambu Studio load the
# file as a PROJECT (keeping plate layout + baked-in pause) instead of
# importing geometry only.
_PROJECT_SETTINGS = Path(__file__).resolve().parent / "templates" / "bambu_project_settings.json"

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


def recentre_xy_floor(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Copy of the mesh centred in X/Y with its base sitting on z=0."""
    m = mesh.copy()
    b = m.bounds
    cx = (b[0][0] + b[1][0]) / 2.0
    cy = (b[0][1] + b[1][1]) / 2.0
    m.apply_translation([-cx, -cy, -b[0][2]])
    return m


def _open_edges(mesh: trimesh.Trimesh, weld_digits: int = 6) -> int:
    """Count boundary (open) edges after welding -- the holes slicers flag."""
    m = mesh.copy()
    m.merge_vertices(digits_vertex=weld_digits)
    edges = np.sort(m.edges_sorted, axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    return int((counts == 1).sum())


def _mesh_xml(mesh: trimesh.Trimesh, paint: dict | None = None, label: str = "") -> str:
    """Serialise a mesh as indexed 3MF geometry.

    The mesh MUST be welded first: an STL is a triangle soup with 3 unshared
    vertices per face, so writing it verbatim gives every triangle its own
    vertices, no edge is shared, and Bambu reports "N*3 open edges", treats
    the model as broken, and -- critically -- can't see sealed cavities
    (e.g. the captive magnet pockets), filling them with solid material.

    `paint` is a support-paint asset (scripts/support_paint.py) captured
    from a Bambu-saved project; its painted triangles are matched onto this
    mesh by geometry and written back as Bambu's own per-triangle
    `paint_supports` attribute, so hand-painted supports survive
    regeneration. Every painted triangle must match or this raises.
    """
    m = mesh.copy()
    m.merge_vertices(digits_vertex=6)
    v = m.vertices
    f = m.faces
    painted: dict[int, str] = {}
    if paint:
        import support_paint
        painted = support_paint.match_paint(m, paint, label=label)
    vtx = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in v)
    tri = "".join(
        f'<triangle v1="{a}" v2="{b}" v3="{c}"'
        + (f' paint_supports="{sax.escape(painted[i])}"' if i in painted else "")
        + "/>"
        for i, (a, b, c) in enumerate(f)
    )
    return f"<mesh><vertices>{vtx}</vertices><triangles>{tri}</triangles></mesh>"


def _uid() -> str:
    return str(uuid.uuid4())


def _plate_centre(k: int, plate: float, cols: int):
    """Global bed-centre of plate k (0-based) in BambuStudio's plate grid.

    Plate 0 sits at the bed centre (plate/2, plate/2); further plates tile
    east (+x) and south (-y) on a square grid. Stride measured from a
    Bambu-saved multi-plate project: plate 1 centre x=128, plate 2 centre
    x=435.2 -> 307.2mm for a 256mm bed (bed + 51.2).
    """
    stride = plate * 1.2
    row, col = divmod(k, cols)
    return col * stride + plate / 2.0, -row * stride + plate / 2.0


@dataclass
class Placement:
    seg: trimesh.Trimesh  # recentred (xy-centred, z-floored)
    plate: int             # 0-based plate index
    x: float               # min-corner position within the usable area
    y: float
    w: float                # footprint after optional rotation
    h: float
    rotated: bool


def one_per_plate(segments: list[trimesh.Trimesh]) -> tuple[list[Placement], int]:
    """No bin-packing: every segment gets its own plate, centered on it."""
    placements = []
    for i, seg in enumerate(segments):
        seg = recentre_xy_floor(seg)
        w, h = float(seg.extents[0]), float(seg.extents[1])
        placements.append(Placement(seg, i, 0.0, 0.0, w, h, False))
    return placements, len(segments)


def all_on_one_plate(segments: list[trimesh.Trimesh]) -> tuple[list[Placement], int]:
    """Every segment on plate 1, keeping the relative X/Y positions the
    brep source emitted them in (a multi-piece design parks its pieces
    beside each other already -- e.g. dispenser.py's lid next to its body)
    and centering the GROUP on the plate. Each piece is floored to z=0
    on its own.
    """
    floored = []
    for seg in segments:
        m = seg.copy()
        m.apply_translation([0.0, 0.0, -m.bounds[0][2]])
        floored.append(m)
    gminx = min(m.bounds[0][0] for m in floored)
    gminy = min(m.bounds[0][1] for m in floored)
    placements = []
    for m in floored:
        m.apply_translation([-gminx, -gminy, 0.0])
        b = m.bounds
        placements.append(Placement(m, 0, float(b[0][0]), float(b[0][1]),
                                    float(m.extents[0]), float(m.extents[1]), False))
    return placements, 1


LAYOUTS = {"one-per-piece": one_per_plate, "single": all_on_one_plate}


def write_bambu_project_3mf(path: Path, placements: list[Placement], plate_count: int,
                             plate: float, name: str, app_name: str,
                             pause_z: float | None = None, pause_gcode: str = "M400 U1",
                             settings_path: Path | None = None,
                             pause_plates: set[int] | None = None,
                             piece_settings: list[dict[str, str]] | None = None,
                             piece_paint: list[dict | None] | None = None) -> None:
    """Write ONE Bambu-Studio-compatible project holding every plate.

    Each segment becomes an object; build-item transforms place it at its
    packed spot on its plate (plates tiled in the BambuStudio grid);
    model_settings.config assigns each object to its plate so all plates
    load from this single file.

    If pause_z is given, a filament pause (Bambu custom_gcode type 1,
    default "M400 U1") is baked in at that layer top-Z on every plate (or
    only the 0-based plates in `pause_plates`, for a multi-piece design
    where not every piece has magnets) -- the same
    Metadata/custom_gcode_per_layer.xml a manual pause produces in Bambu
    Studio.

    `piece_settings[i]` (one dict per placement, in order) is written as
    per-object config overrides in model_settings.config -- the same
    `<metadata key="enable_support" value="0"/>` entries Bambu Studio
    stores when you right-click an object and add a setting to it -- so a
    piece can e.g. opt out of the project-wide supports.

    `piece_paint[i]` (one support-paint asset or None per placement, see
    scripts/support_paint.py) re-applies hand-painted support
    enforcers/blockers to that piece's mesh.
    """
    cols = max(1, math.ceil(math.sqrt(plate_count)))
    half = plate / 2.0

    objects, items, ms_objects = [], [], []
    plate_members: dict[int, list] = {k: [] for k in range(plate_count)}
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
        bed_cx = pl.x + off_x - b[0][0]
        bed_cy = pl.y + off_y - b[0][1]
        Cx, Cy = _plate_centre(pl.plate, plate, cols)
        tx = Cx - half + bed_cx
        ty = Cy - half + bed_cy

        u = _uid()
        paint = (piece_paint or [None] * len(placements))[oid - 1]
        mesh_xml = _mesh_xml(seg, paint, label=f"{name}-{oid}")
        objects.append(f'<object id="{oid}" p:UUID="{u}" type="model">{mesh_xml}</object>')
        items.append(
            f'<item objectid="{oid}" p:UUID="{_uid()}" '
            f'transform="1 0 0 0 1 0 0 0 1 {tx:.5f} {ty:.5f} 0" printable="1"/>'
        )
        nm = sax.quoteattr(f"{name}-{oid}")
        overrides = (piece_settings or [{}] * len(placements))[oid - 1] or {}
        override_xml = "".join(
            f"<metadata key={sax.quoteattr(str(k))} value={sax.quoteattr(str(v))}/>"
            for k, v in overrides.items()
        )
        # Deliberately no <mesh_stat>: let Bambu assess the mesh itself
        # rather than us asserting a clean bill of health we haven't earned.
        ms_objects.append(
            f'<object id="{oid}"><metadata key="name" value={nm}/>'
            f'<metadata key="extruder" value="1"/>{override_xml}'
            f'<part id="1" subtype="normal_part"><metadata key="name" value={nm}/>'
            f'<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>'
            f'<metadata key="source_object_id" value="{oid - 1}"/>'
            f'<metadata key="source_volume_id" value="0"/></part></object>'
        )
        plate_members[pl.plate].append((oid, tx, ty))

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
        # REQUIRED: without project_settings.config Bambu Studio doesn't
        # treat the file as its own project -- it warns "not from Bambu
        # Lab, loading geometry data only" and drops both plates and pause.
        settings_file = settings_path or _PROJECT_SETTINGS
        if settings_file.exists():
            z.writestr("Metadata/project_settings.config", settings_file.read_text())
        z.writestr("Metadata/filament_sequence.json", json.dumps(
            {f"plate_{k + 1}": {"nozzle_sequence": [], "optimal_assignment": [],
                                "sequence": []} for k in range(plate_count)}))
        if pause_z is not None:
            g = sax.escape(pause_gcode)
            paused = range(plate_count) if pause_plates is None else sorted(pause_plates)
            plates_pause = "".join(
                f'<plate><plate_info id="{k + 1}"/>'
                f'<layer top_z="{pause_z:.6f}" type="1" extruder="1" color="" '
                f'extra="" gcode="{g}"/>'
                f'<mode value="MultiAsSingle"/></plate>'
                for k in paused
            )
            custom_gcode = (
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<custom_gcodes_per_layer>" + plates_pause + "</custom_gcodes_per_layer>"
            )
            z.writestr("Metadata/custom_gcode_per_layer.xml", custom_gcode)


def build_bambu_3mf(stl_paths: list[Path], out: Path, name: str, app_name: str,
                     plate: float = 256.0, pause_z: float | None = None,
                     settings_path: Path | None = None,
                     pause_pieces: set[int] | None = None,
                     layout: str = "one-per-piece",
                     piece_settings: list[dict[str, str]] | None = None,
                     piece_paint: list[dict | None] | None = None) -> set[int]:
    """Load each STL and write ONE Bambu project -- the module's main entry
    point. `layout` is "one-per-piece" (each STL centered on its own
    plate, no packing) or "single" (every STL on plate 1, keeping the
    relative positions the brep source emitted). `settings_path`
    (repo-relative, e.g. from [meta] print_settings) picks which
    project_settings.config template to embed; defaults to
    templates/bambu_project_settings.json (the validated PETG baseplate
    recipe, ../PRINT-SETTINGS.md) when not given, same as before this
    became configurable. `pause_pieces` (0-based STL indices, None = all)
    says which pieces carry the magnet pause; it lands on whichever plates
    those pieces end up on. `piece_settings` is one per-object override
    dict per STL (see write_bambu_project_3mf); `piece_paint` one
    support-paint asset (or None) per STL. Returns the 0-based plates the
    pause was written to (empty if pause_z is None).
    """
    if layout not in LAYOUTS:
        raise ValueError(f"unknown plate layout {layout!r}; expected one of {sorted(LAYOUTS)}")
    segments = []
    for p in stl_paths:
        m = trimesh.load(p, process=False)
        oe = _open_edges(m)
        if oe:
            print(f"  WARNING: {Path(p).name} has {oe} open edge(s) -- slicers will flag this.")
        segments.append(m)
    placements, plate_count = LAYOUTS[layout](segments)
    if pause_z is None:
        pause_plates: set[int] = set()
    elif pause_pieces is None:
        pause_plates = set(range(plate_count))
    else:
        pause_plates = {pl.plate for i, pl in enumerate(placements) if i in pause_pieces}
    write_bambu_project_3mf(
        out, placements, plate_count, plate, name, app_name, pause_z=pause_z,
        settings_path=settings_path, pause_plates=pause_plates, piece_settings=piece_settings,
        piece_paint=piece_paint,
    )
    return pause_plates


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", help="output .3mf path")
    ap.add_argument("name", help="design name (used in object naming)")
    ap.add_argument("stls", nargs="+", help="one or more piece STL files, one plate each")
    ap.add_argument("--plate", type=float, default=256.0, help="physical square plate size mm")
    ap.add_argument("--pause-z", type=float, default=None, help="bake a filament pause at this Z")
    ap.add_argument("--settings", type=Path, default=None,
                     help="project_settings.config template to embed (default: "
                          "templates/bambu_project_settings.json)")
    ap.add_argument("--layout", choices=sorted(LAYOUTS), default="one-per-piece",
                     help="one-per-piece (default) or single (all STLs on plate 1)")
    args = ap.parse_args()

    build_bambu_3mf(
        [Path(s) for s in args.stls], Path(args.out), args.name,
        f"Keepout Storage bambu_3mf ({args.name})", plate=args.plate, pause_z=args.pause_z,
        settings_path=args.settings, layout=args.layout,
    )
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
