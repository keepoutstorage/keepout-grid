# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""
Generate a Keepout Storage model from a TOML parameter file.

Reads a config (default: config/billconch-50mm-v1.toml), converts every parameter to
an OpenSCAD `-D` flag, and renders a .scad into the requested 3D formats.

The render target is chosen by `[meta] model`, a repo-relative path to one of
our own models/*.scad (which build on modules/keepout_base.scad). Configs that
omit the key render the vendored GridFlock baseplate,
vendor/gridflock/gridflock.scad.

STL / 3MF / OBJ are produced natively by OpenSCAD; STEP is produced by
converting the mesh with FreeCAD (a tessellated solid, not true B-rep — see
README).

Usage:
    uv run scripts/generate.py [config.toml] [--formats stl,3mf,obj,step]
                               [--outdir dist] [--name NAME]

Environment:
    OPENSCAD   OpenSCAD binary (default: "openscad"; CI uses "openscad-nightly")
    FREECAD    FreeCAD CLI binary for STEP (default: "freecadcmd")
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

OPENSCAD = os.environ.get("OPENSCAD", "openscad")
FREECAD = os.environ.get("FREECAD", "freecadcmd")

MESH_FORMATS = {
    "stl": ["--export-format", "binstl"],   # binary STL (compact)
    "3mf": [],                               # format inferred from extension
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
    # `floor_magnets` drives the post-generation captive-pocket step
    # (scripts/add_floor_magnets.py) and reuses key names like `magnet_diameter`,
    # so it must not be flattened into the GridFlock parameter set.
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("config", nargs="?", default=str(REPO / "config" / "billconch-50mm-v1.toml"))
    ap.add_argument("--formats", default="stl,3mf,obj,step")
    ap.add_argument("--outdir", default=str(REPO / "dist"))
    ap.add_argument("--name", default=None, help="output base name (default: meta.design_name)")
    args = ap.parse_args()

    config_path = Path(args.config).resolve()
    if not config_path.exists():
        sys.exit(f"ERROR: config not found: {config_path}")
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    meta, params = load_params(config_path)
    base = args.name or meta.get("design_name") or config_path.stem

    # Render target. `[meta] model` is a repo-relative path to the .scad to
    # render -- every design names its own, including the baseplate
    # (models/baseplate.scad, which wraps GridFlock). The generator is fully
    # model-agnostic: it knows nothing about GridFlock, puzzle paths, or any
    # particular model. Model-specific setup belongs to that model's pipeline
    # (see the justfile).
    model = meta.get("model")
    if not model:
        sys.exit(
            f"ERROR: config {config_path.name} has no [meta] model. "
            "Set it to the repo-relative .scad to render, "
            'e.g. model = "models/baseplate.scad".'
        )
    main_scad = (REPO / model).resolve()
    if not main_scad.exists():
        sys.exit(f"ERROR: model not found: {main_scad}")

    outdir = Path(args.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    flags = d_flags(params)
    produced: list[Path] = []

    # --- native mesh exports ---
    for fmt in formats:
        if fmt == "step":
            continue
        if fmt not in MESH_FORMATS:
            sys.exit(f"ERROR: unsupported format '{fmt}'")
        out = outdir / f"{base}.{fmt}"
        print(f"[{fmt}] -> {out.name}")
        run([OPENSCAD, "-o", str(out), *MESH_FORMATS[fmt], *flags, str(main_scad)])
        produced.append(out)

    # --- STEP via FreeCAD (needs an intermediate STL) ---
    if "step" in formats:
        stl = outdir / f"{base}.stl"
        tmp_stl = None
        if not stl.exists():
            tmp_stl = outdir / f"{base}.__step_src__.stl"
            print("[step] rendering intermediate STL for conversion")
            run([OPENSCAD, "-o", str(tmp_stl), "--export-format", "binstl", *flags, str(main_scad)])
            stl = tmp_stl
        step = outdir / f"{base}.step"
        if shutil.which(FREECAD):
            print(f"[step] -> {step.name} (FreeCAD mesh->solid; tessellated)")
            run([FREECAD, str(REPO / "scripts" / "mesh_to_step.py"), "--", str(stl), str(step)])
            produced.append(step)
        else:
            print(f"WARNING: '{FREECAD}' not found; skipping STEP export. "
                  f"Install FreeCAD or set FREECAD=. STL/3MF/OBJ were still produced.")
        if tmp_stl and tmp_stl.exists():
            tmp_stl.unlink()

    # --- build manifest ---
    manifest = outdir / "BUILD_MANIFEST.txt"
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    lines = [
        "Keepout Storage — build manifest",
        "=" * 55,
        f"built (UTC):          {now}",
        f"design:               {base}",
        f"config:               {config_path.name}  (sha256 {sha256(config_path)})",
        f"model:                {main_scad.relative_to(REPO) if main_scad.is_relative_to(REPO) else main_scad}",
        f"GridFlock commit:     {read_sha('.gridflock-sha')}",
        f"Gridfinity Rebuilt:   {read_sha('.gridfinity-rebuilt-sha')}",
        f"OpenSCAD:             {capture([OPENSCAD, '--version'])}",
        f"FreeCAD:              {capture([FREECAD, '--version']) if shutil.which(FREECAD) else '(not installed)'}",
        "",
        "outputs (sha256):",
    ]
    for p in produced:
        lines.append(f"  {p.name:32}  {sha256(p)}")
    manifest.write_text("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))
    print(f"\nDone. {len(produced)} file(s) in {outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
