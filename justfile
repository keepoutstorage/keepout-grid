# Keepout Storage — Billconch baseplate
# Requires: just (https://just.systems), uv (https://docs.astral.sh/uv),
#           a development build of OpenSCAD, and (for STEP) FreeCAD.
set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

config := "config/billconch-50mm-v1.toml"

# list available recipes
default:
    @just --list

# one-time: extract the puzzle-connector paths GridFlock needs from the SVG
setup:
    cd vendor/gridflock && mkdir -p paths && uv run extract_paths.py puzzle.svg paths/puzzle.scad

# generate ALL formats (stl, 3mf, obj, step) into dist/
generate config=config: setup
    uv run scripts/generate.py {{config}}

# generate only the native mesh formats (no FreeCAD/STEP required)
meshes config=config: setup
    uv run scripts/generate.py {{config}} --formats stl,3mf,obj

# split the baseplate into per-segment files + ONE multi-plate Bambu 3MF (max parts/plate)
plates config=config: (meshes config)
    uv run scripts/pack_plates.py {{config}}

# cut captive floor-magnet pockets into each segment + pack magnet plates
# (post-generation; reads dist/<name>.stl, writes dist/<name>-<i>-magnets.stl
#  and dist/<name>-magnets-plates.3mf). Needs the same OpenSCAD dev build.
magnets config=config: (meshes config)
    uv run scripts/add_floor_magnets.py {{config}}

# remove generated outputs
clean:
    rm -rf dist
