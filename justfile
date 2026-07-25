# Keepout Storage — model generation
# Requires: just (https://just.systems), uv (https://docs.astral.sh/uv),
#           a development build of OpenSCAD, and (for STEP) FreeCAD.
set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

# default baseplate config (used by the baseplate-pipeline recipes below)
config := "config/billconch-50mm-v1.toml"

# list available recipes
default:
    @just --list

# ---------------------------------------------------------------------------
# Generic renderers — model-agnostic. The .scad is chosen by [meta] model in
# the config. These know nothing about GridFlock or any particular model.
#   e.g. just generate config/block-3x1.5.toml
#        just meshes   config/block-3x1.5.toml
# ---------------------------------------------------------------------------

# render any model, all formats (stl, 3mf, obj, step)
generate config:
    uv run scripts/generate.py {{config}}

# render any model, native mesh formats only (no FreeCAD/STEP)
meshes config:
    uv run scripts/generate.py {{config}} --formats stl,3mf,obj

# ---------------------------------------------------------------------------
# Baseplate pipeline — the ONLY pipeline that touches GridFlock. It owns the
# GridFlock-specific puzzle-path extraction; nothing else depends on it.
# ---------------------------------------------------------------------------

# one-time: extract the puzzle-connector paths GridFlock needs from its SVG
gridflock-setup:
    cd vendor/gridflock && mkdir -p paths && uv run extract_paths.py puzzle.svg paths/puzzle.scad

# generate the baseplate (all formats) into dist/
baseplate: gridflock-setup
    uv run scripts/generate.py {{config}}

# split the baseplate into per-segment files + ONE multi-plate Bambu 3MF
plates: gridflock-setup
    uv run scripts/generate.py {{config}} --formats stl,3mf,obj
    uv run scripts/pack_plates.py {{config}}

# cut captive floor-magnet pockets into each baseplate segment (BASEPLATE ONLY;
# add_floor_magnets.py assumes plate geometry — never run it on a block/bin)
magnets: gridflock-setup
    uv run scripts/generate.py {{config}} --formats stl,3mf,obj
    uv run scripts/add_floor_magnets.py {{config}}

# remove generated outputs
clean:
    rm -rf dist
