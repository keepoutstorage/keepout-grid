# Keepout Storage — Billconch baseplate
# Requires: just (https://just.systems), uv (https://docs.astral.sh/uv),
#           a development build of OpenSCAD, and (for STEP) FreeCAD.
set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

config := "config/billconch-v1.toml"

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

# remove generated outputs
clean:
    rm -rf dist
