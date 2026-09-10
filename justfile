# Keepout Storage — model generation
# Requires: just (https://just.systems), uv (https://docs.astral.sh/uv).
# OpenSCAD is only needed for a config that still sets [meta] model (a
# design not yet ported to brep/) -- none of the shipped configs do.
set shell := ["bash", "-eu", "-o", "pipefail", "-c"]

# default baseplate config
config := "config/billconch-50mm-v1.toml"

# list available recipes
default:
    @just --list

# ---------------------------------------------------------------------------
# Generation — docs/brep-architecture.md. Every shipped config renders via
# [meta] brep (build123d, true B-rep): one `just generate` produces exactly one STEP,
# one STL, one OBJ, and one Bambu-Studio-ready 3MF (one plate per piece, or all on one
# plate with [meta] plate_layout = "single") (magnet-insertion pause
# baked in when the config's [floor_magnets]/[corner_magnets] are enabled) in one step --
# no separate packing or magnet-pocket post-process needed.
#   e.g. just generate config/billconch-50mm-v1.toml
#        just generate config/dispenser-1x1.toml
# ---------------------------------------------------------------------------

# render a config, all formats (stl, 3mf, obj, step)
generate config:
    uv run scripts/generate.py {{config}}

# render a config, mesh formats only (stl, 3mf, obj -- no step)
meshes config:
    uv run scripts/generate.py {{config}} --formats stl,3mf,obj

# dev convenience: run a brep/*.py source directly (its own __main__), e.g.
# while iterating on a source in isolation -> dist/dev/*.brep.stl + *.step (dev scratch -- never the shipped set)
brep config=("config/bottle-holder-3x1.5.toml"):
    uv run brep/keepout_base.py {{config}}

# remove generated outputs
clean:
    rm -rf dist
