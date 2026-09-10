# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9", "trimesh>=4", "networkx", "lxml"]
# ///
"""
Generate a Keepout Storage model from a TOML parameter file.

Reads a config (default: config/billconch-50mm-v1.toml) and renders the
design named by `[meta] brep` (a repo-relative build123d source under
brep/, see docs/brep-architecture.md) into the requested output formats:

    step   ONE true-B-rep STEP: the part, or for a multi-piece design a
           compound whose children are the named pieces (one body per
           solid when imported into Fusion/FreeCAD).
    stl    ONE STL: every piece in one mesh, pieces already positioned
           apart by the brep source.
    3mf    ONE Bambu-Studio-compatible project (scripts/bambu_3mf.py) --
           one plate per piece by default, or every piece on one plate with
           [meta] plate_layout = "single"; no bin-packing (brep already emits
           correctly-shaped pieces; per-piece meshes are fed to the writer
           from a temp dir and never land in dist/). Bakes in the
           filament-insertion pause for captive magnets when enabled.
    obj    ONE OBJ, converted from the fused mesh via trimesh.

One config -> exactly one file per requested format, named <design_name>.<ext>.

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
from dataclasses import dataclass
import datetime as _dt
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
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
    # into the same parameter set -- see brep_params in main(). `corner_magnets`
    # (brep/keepout_base.py's per-corner-foot magnet pockets, any base-block
    # product) reuses the same key names as `floor_magnets` for the same
    # captive-pocket parameters, so it gets the identical treatment -- a
    # config combining both would otherwise collide on e.g. `magnet_diameter`.
    # `support_paint` (piece name -> captured Bambu support-paint asset, see
    # scripts/support_paint.py) is print tooling too, never a geometry
    # parameter.
    skip_sections = {"meta", "floor_magnets", "corner_magnets", "support_paint"}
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


@dataclass
class BrepBuild:
    """A brep source's rendered pieces plus the per-piece print facts the
    module declares alongside them (both optional, both keyed by piece
    name, both validated against `pieces` here):

    - `MAGNET_PIECES`: which pieces actually carry magnet pockets, so the
      insertion pause lands only on their plate(s) (dispenser.py: the
      body, not the lid). Undeclared = every piece (baseplate.py,
      bottle_holder.py -- every piece has pockets there).
    - `PIECE_PRINT_SETTINGS`: per-piece Bambu print-setting overrides
      written as per-object settings in the 3MF (dispenser.py: the body
      opts out of the project-wide supports the lid needs).
    """

    pieces: dict
    pause_pieces: set[int] | None         # 0-based indices into `pieces`, None = all
    piece_settings: list[dict[str, str]]  # one dict per piece, in order
    piece_paint: list[dict | None] = None  # one support-paint asset (or None) per piece


def brep_pieces(brep_path: Path, params: dict[str, object]) -> BrepBuild:
    module = load_brep_module(brep_path)
    if not hasattr(module, "build"):
        sys.exit(f"ERROR: {brep_path} has no build(params) function")
    pieces = module.build(params)
    if not pieces:
        sys.exit(f"ERROR: {brep_path} build(params) returned no pieces")

    def _check_names(attr: str, names) -> None:
        unknown = set(names) - set(pieces)
        if unknown:
            sys.exit(f"ERROR: {brep_path} {attr} names unknown piece(s): {sorted(unknown)}")

    magnet_pieces = getattr(module, "MAGNET_PIECES", None)
    pause_pieces = None
    if magnet_pieces is not None:
        _check_names("MAGNET_PIECES", magnet_pieces)
        pause_pieces = {i for i, name in enumerate(pieces) if name in magnet_pieces}
    per_piece = getattr(module, "PIECE_PRINT_SETTINGS", {}) or {}
    _check_names("PIECE_PRINT_SETTINGS", per_piece)
    piece_settings = [dict(per_piece.get(name, {})) for name in pieces]
    return BrepBuild(pieces, pause_pieces, piece_settings, [None] * len(pieces))


def _manual_support_type(settings_path: Path | None) -> str:
    """The manual-mode twin of the embedded template's support_type:
    "tree(auto)" -> "tree(manual)", "normal(auto)" -> "normal(manual)"."""
    template = settings_path or (REPO / "scripts" / "templates" / "bambu_project_settings.json")
    try:
        current = json.loads(template.read_text()).get("support_type", "tree(auto)")
    except (OSError, ValueError):
        current = "tree(auto)"
    return current.replace("(auto)", "(manual)") if "(auto)" in current else current


def attach_support_paint(built: BrepBuild, support_paint_cfg: dict | None,
                         settings_path: Path | None, brep_path: Path) -> None:
    """Wire a config's [support_paint] section into the build: load each
    named piece's captured paint asset (scripts/support_paint.py) so
    bambu_3mf re-applies it to the piece's mesh, and switch THAT piece
    (as a per-object setting) to the manual support mode the paint was
    made for -- in manual mode Bambu builds supports only where enforcers
    are painted, which is the whole point of painting them. A brep
    module's own PIECE_PRINT_SETTINGS support_type, if any, wins.
    """
    if not support_paint_cfg:
        return
    sys.path.insert(0, str(REPO / "scripts"))
    import support_paint

    unknown = set(support_paint_cfg) - set(built.pieces)
    if unknown:
        sys.exit(f"ERROR: [support_paint] names unknown piece(s) for {brep_path.name}: {sorted(unknown)}")
    manual = _manual_support_type(settings_path)
    for i, name in enumerate(built.pieces):
        rel = support_paint_cfg.get(name)
        if not rel:
            continue
        path = (REPO / rel).resolve()
        if not path.exists():
            sys.exit(f"ERROR: [support_paint] {name} = {rel!r} not found")
        built.piece_paint[i] = support_paint.load_asset(path)
        built.piece_settings[i].setdefault("support_type", manual)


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


def export_brep_stl(pieces: dict, outdir: Path, base: str) -> Path:
    """ONE `{base}.stl`: every piece in a single mesh (the brep source has
    already positioned multi-piece designs apart)."""
    from build123d import export_stl

    out = outdir / f"{base}.stl"
    export_stl(fuse_pieces(pieces), str(out))
    return out


def piece_stls(pieces: dict, tmpdir: Path) -> dict[str, Path]:
    """One STL per piece for the Bambu 3MF writer (one plate each). These
    are intermediates -- written to a temp dir, never to dist/.

    The fused compound of every piece is tessellated FIRST, always, even
    when no combined STL was asked for: OCCT caches a face's triangulation
    on the face, and a piece meshed as part of the fused compound comes
    out with slightly different vertices than the same piece meshed alone
    (measured on the dispenser lid: 98 of 304 painted triangles moved).
    `just generate` exports the fused STL before the 3MF, so this is the
    mesh every shipped .3mf has ever had -- and the mesh the support-paint
    assets (config/support-paint/, scripts/support_paint.py) were captured
    against. Meshing the compound here unconditionally makes the 3MF mesh
    the same whatever `--formats` says.
    """
    from build123d import export_stl

    with tempfile.NamedTemporaryFile(suffix=".stl", dir=tmpdir, delete=False) as fused_tmp:
        export_stl(fuse_pieces(pieces), fused_tmp.name)

    per_piece: dict[str, Path] = {}
    for name, part in pieces.items():
        out = tmpdir / f"{name}.stl"
        export_stl(part, str(out))
        per_piece[name] = out
    return per_piece


def export_brep_step(pieces: dict, outdir: Path, base: str) -> Path:
    """ONE `{base}.step` (docs/brep-architecture.md #5.2.2): the part
    itself for a single-piece design, or a compound whose children are the
    named pieces -- every solid carries its `.label` (AP214 PRODUCT name),
    so Fusion/FreeCAD import one body per piece from the one file.
    """
    from build123d import Compound, export_step

    out = outdir / f"{base}.step"
    for name, part in pieces.items():
        part.label = part.label or name
    if len(pieces) == 1:
        (part,) = pieces.values()
        export_step(part, str(out))
    else:
        assembly = Compound(children=list(pieces.values()))
        assembly.label = base
        export_step(assembly, str(out))
    return out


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


def _layer_to_z(pause_layer: int, settings_path: Path | None) -> float:
    """Convert a 1-indexed layer number (Bambu's own counter, e.g. the `M73
    L<N>` a slice reports) to that layer's top Z, using the SAME
    layer_height/initial_layer_print_height the config's own print_settings
    template specifies -- so a human-confirmed layer number (see
    .claude/skills/step-to-brep/SKILL.md's pause-layer step) survives
    whichever print-settings template a config actually uses, not just the
    shared default.
    """
    path = settings_path or (REPO / "scripts" / "templates" / "bambu_project_settings.json")
    with open(path, "rb") as f:
        settings = json.load(f)
    layer_height = float(settings["layer_height"])
    initial = float(settings["initial_layer_print_height"])
    if pause_layer < 1:
        raise ValueError(f"pause_layer must be >= 1, got {pause_layer}")
    return initial + (pause_layer - 1) * layer_height


def _magnet_pause_z(magnet_cfg: dict, settings_path: Path | None) -> float:
    """Pause Z for one magnet config ([floor_magnets] or [corner_magnets]).
    An explicit `pause_layer` (set after a human confirms it by opening the
    generated .3mf in Bambu Studio -- see .claude/skills/step-to-brep/
    SKILL.md) wins; otherwise falls back to the skin/thickness/clearance
    formula (a starting-point estimate, not a substitute for that
    confirmation on a genuinely new part).
    """
    formula_z = magnet_cfg["skin"] + magnet_cfg["magnet_thickness"] + magnet_cfg["depth_clearance"]
    pause_layer = magnet_cfg.get("pause_layer")
    if pause_layer is None:
        return formula_z
    layer_z = _layer_to_z(int(pause_layer), settings_path)
    if abs(layer_z - formula_z) > 0.5:
        print(
            f"  WARNING: pause_layer={pause_layer} resolves to Z={layer_z:.3f}, which is "
            f">0.5mm from the skin+magnet_thickness+depth_clearance estimate ({formula_z:.3f}). "
            "Double-check the confirmed layer is actually right for this part."
        )
    return layer_z


def export_bambu_3mf(per_piece_stls: dict[str, Path], outdir: Path, base: str, pause_z: float | None,
                      settings_path: Path | None = None, pause_pieces: set[int] | None = None,
                      layout: str = "one-per-piece",
                      piece_settings: list[dict[str, str]] | None = None,
                      piece_paint: list[dict | None] | None = None) -> tuple[Path, set[int]]:
    """A real Bambu Studio project (magnet-insertion pause baked in when
    applicable) -- see scripts/bambu_3mf.py. `settings_path` (from a
    config's [meta] print_settings) picks which project_settings.config
    template gets embedded, so Bambu Studio auto-loads the right recipe the
    moment the file is opened; omitted, bambu_3mf falls back to the shared
    baseplate PETG recipe (templates/bambu_project_settings.json).
    `layout` is the config's [meta] plate_layout ("one-per-piece", the
    default, or "single" -- every piece on plate 1 at the positions the
    brep source emitted). `pause_pieces`/`piece_settings` come from
    brep_pieces(). Returns the output path and the 0-based plates the
    pause landed on.
    """
    sys.path.insert(0, str(REPO / "scripts"))
    import bambu_3mf

    out = outdir / f"{base}.3mf"
    pause_plates = bambu_3mf.build_bambu_3mf(
        list(per_piece_stls.values()), out, base, f"Keepout Storage generate.py ({base})",
        pause_z=pause_z, settings_path=settings_path, pause_pieces=pause_pieces,
        layout=layout, piece_settings=piece_settings, piece_paint=piece_paint,
    )
    return out, pause_plates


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

    print_settings_rel = meta.get("print_settings")
    print_settings_path = None
    if print_settings_rel:
        print_settings_path = (REPO / print_settings_rel).resolve()
        if not print_settings_path.exists():
            sys.exit(f"ERROR: print_settings not found: {print_settings_path}")

    # `floor_magnets`/`corner_magnets` are deliberately excluded from `params`
    # (see load_params's skip_sections). brep sources that want either
    # (baseplate.py; any keepout_base_block product) get them separately, as
    # nested dicts, so `d_flags(params)` below -- which still uses the
    # original flat `params` for any OpenSCAD render -- can never see them or
    # choke on a dict value.
    brep_params = params
    floor_magnets_cfg = None
    corner_magnets_cfg = None
    if brep_path:
        with open(config_path, "rb") as f:
            raw_doc = tomllib.load(f)
        floor_magnets_cfg = raw_doc.get("floor_magnets")
        corner_magnets_cfg = raw_doc.get("corner_magnets")
        if floor_magnets_cfg:
            brep_params = {**brep_params, "floor_magnets": floor_magnets_cfg}
        if corner_magnets_cfg:
            brep_params = {**brep_params, "corner_magnets": corner_magnets_cfg}

    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    produced: list[Path] = []
    pipeline: dict[Path, str] = {}
    use_brep_meshes = bool(brep_path) and (args.brep_meshes or not main_scad)

    built = brep_pieces(brep_path, brep_params) if brep_path else None
    pieces = built.pieces if built else None
    plate_layout = meta.get("plate_layout", "one-per-piece")
    if built:
        attach_support_paint(built, raw_doc.get("support_paint"), print_settings_path, brep_path)

    # --- stl ---
    if "stl" in formats:
        if use_brep_meshes:
            out = export_brep_stl(pieces, outdir, base)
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
        step = export_brep_step(pieces, outdir, base)
        print(f"[step] -> {step.name}  (brep, true B-rep)")
        produced.append(step)
        pipeline[step] = "brep"

    # --- 3mf: always a real Bambu Studio project via brep/, when [meta] brep is set ---
    if "3mf" in formats:
        if brep_path:
            # Only one of [floor_magnets]/[corner_magnets] is ever set per
            # config today; if a future config sets both, floor_magnets
            # wins (baseplate-style pause takes priority).
            pause_z = None
            if floor_magnets_cfg and floor_magnets_cfg.get("enabled", False):
                pause_z = _magnet_pause_z(floor_magnets_cfg, print_settings_path)
            elif corner_magnets_cfg and corner_magnets_cfg.get("enabled", False):
                pause_z = _magnet_pause_z(corner_magnets_cfg, print_settings_path)
            with tempfile.TemporaryDirectory(prefix="keepout-pieces-") as tmp:
                per_piece_stls = piece_stls(pieces, Path(tmp))
                out, pause_plates = export_bambu_3mf(
                    per_piece_stls, outdir, base, pause_z, print_settings_path,
                    built.pause_pieces, plate_layout, built.piece_settings, built.piece_paint,
                )
            pause_note = ""
            if pause_z is not None:
                plates = ",".join(str(k + 1) for k in sorted(pause_plates))
                pause_note = f", pause at z={pause_z:.2f} on plate(s) {plates}"
            print(f"[3mf] -> {out.name}  (brep, Bambu project, layout={plate_layout}{pause_note})")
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
