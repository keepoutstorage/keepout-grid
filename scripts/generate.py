# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9", "trimesh>=4", "networkx", "lxml"]
# ///
"""
Generate a Keepout Storage model from a TOML parameter file.

Reads a config (default: config/billconch-50mm-v1.toml) and renders the
design named by `[meta] brep` (a repo-relative build123d source under
brep/, see docs/brep-architecture.md) into the requested output formats:

    step   one true-B-rep STEP per printable piece, plus an assembly STEP
           when there's more than one piece.
    stl    one STL per piece (the combined design as one file when there's
           only one piece; `<base>__<piece>.stl` per piece otherwise).
    3mf    ONE Bambu-Studio-compatible project (scripts/bambu_3mf.py) built
           directly from those piece STLs -- one plate per piece, no
           bin-packing (brep already emits correctly-shaped, correctly-
           positioned pieces). Bakes in the filament-insertion pause for
           captive floor magnets when `[floor_magnets] enabled = true`.
    obj    converted from the piece STLs via trimesh.

A config MAY instead (or additionally) set `[meta] model` to a repo-relative
`.scad` -- a still-OpenSCAD-only design that hasn't been ported to brep yet.
When both are set, `--brep-meshes` chooses brep for stl/obj too (otherwise
OpenSCAD renders them); 3mf is ALWAYS brep-driven whenever `[meta] brep` is
set, and step is always brep-driven when present (there is no FreeCAD/mesh
conversion fallback -- ports get true B-rep or nothing).

Usage:
    uv run scripts/generate.py [config.toml] [--formats stl,3mf,obj,step]
                               [--outdir dist] [--name NAME] [--brep-meshes]

Environment:
    OPENSCAD   OpenSCAD binary (default: "openscad"; CI uses "openscad-nightly")
               -- only used for a config that still sets [meta] model.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import importlib.util
import os
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

OPENSCAD = os.environ.get("OPENSCAD", "openscad")

MESH_FORMATS = {
    "stl": ["--export-format", "binstl"],   # binary STL (compact)
    "obj": [],
}


def scad_literal(v) -> str:
    """Render a Python value as an OpenSCAD expression."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, list):
        return "[" + ", ".join(scad_literal(x) for x in v) + "]"
    raise TypeError(f"Cannot convert {type(v)} to OpenSCAD literal: {v!r}")


def load_params(config_path: Path):
    with open(config_path, "rb") as f:
        doc = tomllib.load(f)
    meta = doc.get("meta", {})
    params: dict[str, object] = {}
    # Sections consumed by tooling OTHER than GridFlock (not OpenSCAD -D flags).
    # `floor_magnets` reuses key names like `magnet_diameter` that collide
    # with GridFlock's own [magnets] section, so it must not be flattened
    # into the same parameter set -- see brep_params in main().
    skip_sections = {"meta", "floor_magnets"}
    for section, value in doc.items():
        if section in skip_sections:
            continue
        if isinstance(value, dict):
            for k, v in value.items():
                if k in params:
                    raise ValueError(f"Duplicate parameter '{k}'")
                params[k] = v
        else:
            params[section] = value
    return meta, params


def d_flags(params: dict[str, object]) -> list[str]:
    flags: list[str] = []
    for name, value in params.items():
        flags += ["-D", f"{name}={scad_literal(value)}"]
    return flags


def run(cmd: list[str]) -> None:
    print("  $", " ".join(cmd))
    subprocess.run(cmd, check=True)


def capture(cmd: list[str]) -> str:
    try:
        out = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return (out.stdout + out.stderr).strip()
    except Exception as e:  # noqa: BLE001
        return f"(unavailable: {e})"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_sha(name: str) -> str:
    p = REPO / "vendor" / name
    return p.read_text().strip() if p.exists() else "(unknown)"


def load_brep_module(brep_path: Path):
    """Import a brep/<name>.py source by file path. brep/*.py modules import
    each other with bare names (`from keepout_base import ...`), mirroring
    how the .scad models `include` modules/keepout_base.scad -- so brep/
    must be on sys.path, same as the OpenSCAD side resolves includes
    relative to its own root.
    """
    sys.path.insert(0, str(brep_path.parent))
    spec = importlib.util.spec_from_file_location(brep_path.stem, brep_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def brep_pieces(brep_path: Path, params: dict[str, object]) -> dict:
    module = load_brep_module(brep_path)
    if not hasattr(module, "build"):
        sys.exit(f"ERROR: {brep_path} has no build(params) function")
    pieces = module.build(params)
    if not pieces:
        sys.exit(f"ERROR: {brep_path} build(params) returned no pieces")
    return pieces


def fuse_pieces(pieces: dict):
    """Union every named piece a brep module's build() returned into one
    shape -- what a single combined mesh export (the OBJ, or a multi-piece
    design's combined STL) wants, regardless of how many named B-rep solids
    compose the design.
    """
    fused = None
    for part in pieces.values():
        fused = part if fused is None else fused + part
    return fused


def export_brep_stl(pieces: dict, outdir: Path, base: str, want_combined: bool) -> tuple[list[Path], dict[str, Path]]:
    """Export brep pieces to STL. Always writes one file per piece
    (`{base}.stl` when there's only one piece; `{base}__{name}.stl` per
    piece otherwise) -- these double as the source files for the Bambu 3MF
    writer. For a multi-piece design, additionally writes a fused
    `{base}.stl` when `want_combined` (a single mesh, for tools that expect
    one body per design).

    Returns (produced_paths, {piece_name: stl_path}) -- the second is
    always fully populated, regardless of `want_combined`.
    """
    from build123d import export_stl

    produced: list[Path] = []
    per_piece: dict[str, Path] = {}

    if len(pieces) == 1:
        (name, part), = pieces.items()
        out = outdir / f"{base}.stl"
        export_stl(part, str(out))
        produced.append(out)
        per_piece[name] = out
        return produced, per_piece

    for name, part in pieces.items():
        out = outdir / f"{base}__{name}.stl"
        export_stl(part, str(out))
        produced.append(out)
        per_piece[name] = out

    if want_combined:
        fused = fuse_pieces(pieces)
        out = outdir / f"{base}.stl"
        export_stl(fused, str(out))
        produced.append(out)

    return produced, per_piece


def export_brep_step(pieces: dict, outdir: Path, base: str) -> list[Path]:
    """STEP conventions per docs/brep-architecture.md #5.2.2 (follows
    ../design/'s cq.Assembly pattern): one STEP per printable piece, plus
    one assembly STEP per design when there's more than one piece to
    assemble. Every solid is named via `.label` (AP214 PRODUCT names,
    visible in FreeCAD/Fusion). A single-piece design (e.g. base_block, feet
    + deck fused into one print) only gets the one file -- an "assembly" of
    one part is the part.
    """
    from build123d import Compound, export_step

    produced = []
    if len(pieces) == 1:
        (name, part), = pieces.items()
        part.label = part.label or name
        out = outdir / f"{base}.step"
        export_step(part, str(out))
        produced.append(out)
        return produced

    for name, part in pieces.items():
        part.label = part.label or name
        out = outdir / f"{base}__{name}.step"
        export_step(part, str(out))
        produced.append(out)

    assembly = Compound(children=list(pieces.values()))
    assembly.label = base
    out = outdir / f"{base}.assembly.step"
    export_step(assembly, str(out))
    produced.append(out)
    return produced


def export_brep_obj(pieces: dict, outdir: Path, base: str) -> Path:
    """Convert the fused design to OBJ via trimesh (build123d has no native
    OBJ writer)."""
    from build123d import export_stl

    import trimesh

    tmp_stl = outdir / f"{base}.__brep_mesh_src__.stl"
    export_stl(fuse_pieces(pieces), str(tmp_stl))
    mesh = trimesh.load(tmp_stl)
    out = outdir / f"{base}.obj"
    mesh.export(str(out))
    tmp_stl.unlink()
    return out


def export_bambu_3mf(per_piece_stls: dict[str, Path], outdir: Path, base: str, pause_z: float | None) -> Path:
    """A real Bambu Studio project (one plate per piece, magnet-insertion
    pause baked in when applicable) -- see scripts/bambu_3mf.py.
    """
    sys.path.insert(0, str(REPO / "scripts"))
    import bambu_3mf

    out = outdir / f"{base}.3mf"
    bambu_3mf.build_bambu_3mf(
        list(per_piece_stls.values()), out, base, f"Keepout Storage generate.py ({base})",
        pause_z=pause_z,
    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", nargs="?", default=str(REPO / "config" / "billconch-50mm-v1.toml"))
    ap.add_argument("--formats", default="stl,3mf,obj,step")
    ap.add_argument("--outdir", default=str(REPO / "dist"))
    ap.add_argument("--name", default=None, help="output base name (default: meta.design_name)")
    ap.add_argument("--brep-meshes", action="store_true",
                     help="render STL/OBJ from [meta] brep even when [meta] model is also set")
    args = ap.parse_args()

    config_path = Path(args.config).resolve()
    if not config_path.exists():
        sys.exit(f"ERROR: config not found: {config_path}")
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    meta, params = load_params(config_path)
    base = args.name or meta.get("design_name") or config_path.stem

    model = meta.get("model")
    brep_rel = meta.get("brep")
    if not model and not brep_rel:
        sys.exit(
            f"ERROR: config {config_path.name} has no [meta] model or [meta] brep. "
            'Set brep to the repo-relative brep/<name>.py source to render, '
            'e.g. brep = "brep/baseplate.py".'
        )
    main_scad = None
    if model:
        main_scad = (REPO / model).resolve()
        if not main_scad.exists():
            sys.exit(f"ERROR: model not found: {main_scad}")
    brep_path = None
    if brep_rel:
        brep_path = (REPO / brep_rel).resolve()
        if not brep_path.exists():
            sys.exit(f"ERROR: brep source not found: {brep_path}")

    # `floor_magnets` is deliberately excluded from `params` (see
    # load_params's skip_sections). brep sources that want it (baseplate.py)
    # get it separately, as a nested dict, so `d_flags(params)` below --
    # which still uses the original flat `params` for any OpenSCAD render --
    # can never see it or choke on a dict value.
    brep_params = params
    floor_magnets_cfg = None
    if brep_path:
        with open(config_path, "rb") as f:
            raw_doc = tomllib.load(f)
        floor_magnets_cfg = raw_doc.get("floor_magnets")
        if floor_magnets_cfg:
            brep_params = {**params, "floor_magnets": floor_magnets_cfg}

    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    produced: list[Path] = []
    pipeline: dict[Path, str] = {}
    use_brep_meshes = bool(brep_path) and (args.brep_meshes or not main_scad)

    pieces = brep_pieces(brep_path, brep_params) if brep_path else None
    per_piece_stls: dict[str, Path] = {}

    # --- stl ---
    if "stl" in formats:
        if use_brep_meshes:
            stl_paths, per_piece_stls = export_brep_stl(pieces, outdir, base, want_combined=True)
            for out in stl_paths:
                print(f"[stl] -> {out.name}  (brep)")
                produced.append(out)
                pipeline[out] = "brep"
        else:
            flags = d_flags(params)
            out = outdir / f"{base}.stl"
            print(f"[stl] -> {out.name}  (openscad)")
            run([OPENSCAD, "-o", str(out), *MESH_FORMATS["stl"], *flags, str(main_scad)])
            produced.append(out)
            pipeline[out] = "openscad"

    # --- obj ---
    if "obj" in formats:
        if use_brep_meshes:
            out = export_brep_obj(pieces, outdir, base)
            print(f"[obj] -> {out.name}  (brep)")
            produced.append(out)
            pipeline[out] = "brep"
        else:
            flags = d_flags(params)
            out = outdir / f"{base}.obj"
            print(f"[obj] -> {out.name}  (openscad)")
            run([OPENSCAD, "-o", str(out), *MESH_FORMATS["obj"], *flags, str(main_scad)])
            produced.append(out)
            pipeline[out] = "openscad"

    # --- step: always true B-rep via brep/ (no FreeCAD/mesh-convert fallback) ---
    if "step" in formats:
        if not brep_path:
            sys.exit(
                f"ERROR: config {config_path.name} has no [meta] brep -- STEP needs a "
                "brep/*.py source (there is no mesh-conversion fallback)."
            )
        print(f"[step] rendering via {brep_path.relative_to(REPO)}")
        for step in export_brep_step(pieces, outdir, base):
            print(f"[step] -> {step.name}  (brep, true B-rep)")
            produced.append(step)
            pipeline[step] = "brep"

    # --- 3mf: always a real Bambu Studio project via brep/, when [meta] brep is set ---
    if "3mf" in formats:
        if brep_path:
            if not per_piece_stls:
                _, per_piece_stls = export_brep_stl(pieces, outdir, base, want_combined=False)
            pause_z = None
            if floor_magnets_cfg and floor_magnets_cfg.get("enabled", False):
                pause_z = (
                    floor_magnets_cfg["skin"]
                    + floor_magnets_cfg["magnet_thickness"]
                    + floor_magnets_cfg["depth_clearance"]
                )
            out = export_bambu_3mf(per_piece_stls, outdir, base, pause_z)
            print(f"[3mf] -> {out.name}  (brep, Bambu project"
                  f"{f', pause at z={pause_z:.2f}' if pause_z is not None else ''})")
            produced.append(out)
            pipeline[out] = "brep"
        else:
            flags = d_flags(params)
            out = outdir / f"{base}.3mf"
            print(f"[3mf] -> {out.name}  (openscad)")
            run([OPENSCAD, "-o", str(out), *flags, str(main_scad)])
            produced.append(out)
            pipeline[out] = "openscad"

    # --- build manifest ---
    manifest = outdir / "BUILD_MANIFEST.txt"
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")

    def relpath(p: Path) -> str:
        return str(p.relative_to(REPO)) if p.is_relative_to(REPO) else str(p)

    lines = [
        "Keepout Storage — build manifest",
        "=" * 55,
        f"built (UTC):          {now}",
        f"design:               {base}",
        f"config:               {config_path.name}  (sha256 {sha256(config_path)})",
        f"model:                {relpath(main_scad) if main_scad else '(none)'}",
        f"brep:                 {relpath(brep_path) if brep_path else '(none)'}",
        f"GridFlock commit:     {read_sha('.gridflock-sha')}",
        f"Gridfinity Rebuilt:   {read_sha('.gridfinity-rebuilt-sha')}",
        f"OpenSCAD:             {capture([OPENSCAD, '--version']) if main_scad else '(not used)'}",
        "",
        "outputs (sha256, pipeline):",
    ]
    for p in produced:
        lines.append(f"  {p.name:32}  {sha256(p)}  ({pipeline.get(p, 'unknown')})")
    manifest.write_text("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))
    print(f"\nDone. {len(produced)} file(s) in {outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
