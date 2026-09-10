# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "trimesh>=4.4",
#   "numpy>=1.26",
# ]
# ///
"""
Carry hand-painted Bambu Studio support paint across regenerations.

Bambu Studio stores painted support enforcers/blockers as a per-triangle
`paint_supports="..."` attribute on the object's mesh inside the saved
project (3D/Objects/object_N.model). That paint lives on the mesh, and
scripts/generate.py rewrites the mesh every run -- so painting once in the
GUI would be lost on the next `just generate`. This module captures the
paint ONCE from a saved project into a small JSON asset (keyed by triangle
geometry, not triangle index) and scripts/bambu_3mf.py re-applies it to the
freshly generated mesh on every build, matching triangles by position.

    uv run scripts/support_paint.py extract SAVED.3mf --object-name dispenser-1x1-2 \\
        --out config/support-paint/dispenser-1x1__dispenser_lid.json

The asset stores every painted triangle's three vertices in a canonical
frame -- the piece's bed orientation (the saved build item's rotation
applied) with the mesh bounding box centred on the origin -- plus the paint
string verbatim (Bambu's own TriangleSelector encoding; "4" = a whole
triangle painted as enforcer). Re-applying is exact-match only: every
painted triangle must find its twin (same three vertices within
`MATCH_TOL`) in the new mesh, or `match_paint` raises. A partial match
means the piece's geometry (or tessellation) changed since it was painted,
and silently dropping paint would print without supports where they were
meant to be -- so the build stops and says to re-paint and re-extract.

The mesh an asset matches is the one scripts/generate.py writes into the
.3mf (see generate.piece_stls: the fused compound is always meshed first,
which fixes the piece tessellation) -- NOT a loose STL exported some
other way, whose triangles can differ slightly. `check` therefore reads
the object straight out of a generated (or Bambu-saved) .3mf.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import trimesh

FORMAT = "keepout-support-paint/1"
MATCH_TOL = 1e-3  # mm; Bambu writes float32 (~7 significant digits)


class SupportPaintMismatch(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# extract
# ---------------------------------------------------------------------------

def _row_vector_transform(t: str) -> tuple[np.ndarray, np.ndarray]:
    """3MF `transform` = 12 numbers, row-major 4x3, applied to ROW vectors:
    p' = p @ M + t."""
    n = [float(x) for x in t.split()]
    if len(n) != 12:
        raise ValueError(f"bad 3MF transform: {t!r}")
    return np.array(n[:9]).reshape(3, 3), np.array(n[9:])


def _parse_object_model(xml: str) -> tuple[np.ndarray, list[tuple[int, int, int]], list[str]]:
    verts = np.array(
        [[float(a), float(b), float(c)] for a, b, c in
         re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', xml)]
    )
    faces, paint = [], []
    for a, b, c, p in re.findall(
        r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"([^/>]*)/?>', xml
    ):
        faces.append((int(a), int(b), int(c)))
        m = re.search(r'paint_supports="([^"]*)"', p)
        paint.append(m.group(1) if m else "")
    return verts, faces, paint


def extract(saved_3mf: Path, object_name: str | None = None,
            object_index: int | None = None) -> dict:
    """Read one object's support paint out of a Bambu-saved project.

    Pick the object by its Bambu name (`--object-name`, as shown in the
    GUI's object list, e.g. "dispenser-1x1-2") or by 1-based position in
    the project (`--object-index`), which is the piece order generate.py
    wrote them in.
    """
    with zipfile.ZipFile(saved_3mf) as z:
        names = set(z.namelist())
        root = z.read("3D/3dmodel.model").decode()
        settings = z.read("Metadata/model_settings.config").decode() if "Metadata/model_settings.config" in names else ""

        # object id -> name (model_settings.config), in file order
        ids_names = re.findall(r'<object id="(\d+)">\s*<metadata key="name" value="([^"]*)"', settings)
        if object_name is not None:
            matches = [oid for oid, nm in ids_names if nm == object_name]
            if len(matches) != 1:
                sys.exit(f"ERROR: object named {object_name!r} not found (have: {[nm for _, nm in ids_names]})")
            oid = matches[0]
        elif object_index is not None:
            if not 1 <= object_index <= len(ids_names):
                sys.exit(f"ERROR: object index {object_index} out of range 1..{len(ids_names)}")
            oid = ids_names[object_index - 1][0]
            object_name = ids_names[object_index - 1][1]
        else:
            sys.exit("ERROR: give --object-name or --object-index")

        # that object's component path + build transform (3D/3dmodel.model)
        comp = re.search(
            rf'<object id="{oid}"[^>]*>\s*<components>\s*<component p:path="([^"]+)"', root
        )
        item = re.search(rf'<item objectid="{oid}"[^>]*transform="([^"]+)"', root)
        if not comp or not item:
            sys.exit(f"ERROR: object id {oid} has no component/build item in 3D/3dmodel.model")
        model_xml = z.read(comp.group(1).lstrip("/")).decode()
        app = re.search(r'<metadata name="Application">([^<]*)</metadata>', root)
        date = re.search(r'<metadata name="ModificationDate">([^<]*)</metadata>', root)

    verts, faces, paint = _parse_object_model(model_xml)
    rot, _ = _row_vector_transform(item.group(1))
    oriented = verts @ rot                      # bed orientation, translation dropped
    oriented -= (oriented.min(0) + oriented.max(0)) / 2.0   # bbox-centred

    tris = []
    for (a, b, c), p in zip(faces, paint):
        if p:
            tris.append([[round(float(v), 5) for v in oriented[i]] for i in (a, b, c)] + [p])
    if not tris:
        sys.exit(f"ERROR: object {object_name!r} has no painted triangles")

    return {
        "format": FORMAT,
        "source": f"{saved_3mf.name} ({app.group(1) if app else 'unknown app'}, saved {date.group(1) if date else 'unknown date'})",
        "object_name": object_name,
        "face_count": len(faces),
        "painted": len(tris),
        "frame": "piece in bed orientation (saved build-item rotation applied), mesh bounding box centred on the origin",
        "triangles": tris,
    }


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def object_mesh_from_3mf(path: Path, object_name: str | None = None,
                         object_index: int | None = None) -> trimesh.Trimesh:
    """One object's mesh out of a 3MF project (ours or Bambu-saved), in bed
    orientation (the build item's rotation applied)."""
    with zipfile.ZipFile(path) as z:
        root = z.read("3D/3dmodel.model").decode()
        names = set(z.namelist())
        settings = z.read("Metadata/model_settings.config").decode() if "Metadata/model_settings.config" in names else ""
        ids_names = re.findall(r'<object id="(\d+)">\s*<metadata key="name" value="([^"]*)"', settings)
        if object_name is not None:
            hits = [oid for oid, nm in ids_names if nm == object_name]
            if len(hits) != 1:
                sys.exit(f"ERROR: object named {object_name!r} not found (have: {[nm for _, nm in ids_names]})")
            oid = hits[0]
        elif object_index is not None:
            oid = ids_names[object_index - 1][0]
        else:
            sys.exit("ERROR: give --object-name or --object-index")
        item = re.search(rf'<item objectid="{oid}"[^>]*transform="([^"]+)"', root)
        comp = re.search(rf'<object id="{oid}"[^>]*>\s*<components>\s*<component p:path="([^"]+)"', root)
        if comp:
            xml = z.read(comp.group(1).lstrip("/")).decode()
        else:  # our own writer inlines the mesh in 3dmodel.model
            m = re.search(rf'<object id="{oid}"[^>]*>(.*?)</object>', root, re.S)
            if not m:
                sys.exit(f"ERROR: object id {oid} not found in 3D/3dmodel.model")
            xml = m.group(1)
    verts, faces, _ = _parse_object_model(xml)
    rot = _row_vector_transform(item.group(1))[0] if item else np.eye(3)
    return trimesh.Trimesh(vertices=verts @ rot, faces=np.array(faces), process=False)


def load_asset(path: Path) -> dict:
    asset = json.loads(Path(path).read_text())
    if asset.get("format") != FORMAT:
        raise ValueError(f"{path}: not a {FORMAT} asset")
    return asset


def match_paint(mesh: trimesh.Trimesh, asset: dict, label: str = "") -> dict[int, str]:
    """Map every painted triangle in `asset` onto `mesh` -> {face index:
    paint string}. `mesh` must be in bed orientation (any translation is
    fine -- both sides are bbox-centred here). Raises SupportPaintMismatch
    unless EVERY painted triangle matches exactly one face.
    """
    tri = np.asarray(mesh.triangles, dtype=float)              # (F, 3, 3)
    centre = (tri.reshape(-1, 3).min(0) + tri.reshape(-1, 3).max(0)) / 2.0
    tri = tri - centre
    cent = tri.mean(axis=1)                                     # (F, 3)

    out: dict[int, str] = {}
    unmatched = 0
    for entry in asset["triangles"]:
        pv = np.array(entry[:3], dtype=float)                   # (3, 3)
        pc = pv.mean(axis=0)
        d = np.linalg.norm(cent - pc, axis=1)
        i = int(d.argmin())
        if d[i] > MATCH_TOL:
            unmatched += 1
            continue
        # same three vertices (any order)
        ours = tri[i]
        ok = all(np.linalg.norm(ours - v, axis=1).min() <= MATCH_TOL for v in pv)
        if not ok or i in out:
            unmatched += 1
            continue
        out[i] = entry[3]

    if unmatched:
        want = asset["painted"]
        raise SupportPaintMismatch(
            f"support paint {label or asset.get('object_name', '')!r}: "
            f"{unmatched} of {want} painted triangle(s) have no matching face in the "
            f"regenerated mesh ({len(mesh.faces)} faces; painted on {asset['face_count']}). "
            "The piece's geometry or orientation changed since it was painted. Regenerate, "
            "open the .3mf in Bambu Studio, re-paint the supports, save, then re-extract with "
            "scripts/support_paint.py extract -- or drop the piece from [support_paint] to "
            "build without paint."
        )
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    px = sub.add_parser("extract", help="capture one object's support paint from a saved Bambu project")
    px.add_argument("saved_3mf", type=Path)
    g = px.add_mutually_exclusive_group(required=True)
    g.add_argument("--object-name", help='Bambu object name, e.g. "dispenser-1x1-2"')
    g.add_argument("--object-index", type=int, help="1-based object position (generate.py piece order)")
    px.add_argument("--out", type=Path, required=True, help="asset JSON to write")

    pc = sub.add_parser("check", help="verify an asset matches an object in a generated (or saved) .3mf exactly")
    pc.add_argument("asset", type=Path)
    pc.add_argument("project_3mf", type=Path)
    g2 = pc.add_mutually_exclusive_group(required=True)
    g2.add_argument("--object-name")
    g2.add_argument("--object-index", type=int)

    a = ap.parse_args()
    if a.cmd == "extract":
        asset = extract(a.saved_3mf, a.object_name, a.object_index)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(asset, indent=None, separators=(",", ":")) + "\n")
        print(f"wrote {a.out}: {asset['painted']} painted of {asset['face_count']} faces "
              f"(object {asset['object_name']!r}, {asset['source']})")
        return 0
    if a.cmd == "check":
        asset = load_asset(a.asset)
        m = object_mesh_from_3mf(a.project_3mf, a.object_name, a.object_index)
        painted = match_paint(m, asset, label=a.asset.name)
        print(f"ok: all {len(painted)} painted triangles matched in {a.project_3mf.name} ({len(m.faces)} faces)")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
