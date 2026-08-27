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
# [meta] brep (build123d, true B-rep): one `just generate` produces STEP,
# per-piece STL, OBJ, and a Bambu-Studio-ready 3MF (magnet-insertion pause
# baked in when the config's [floor_magnets] are enabled) in one step --
# no separate packing or magnet-pocket post-process needed.
#   e.g. just generate config/billconch-50mm-v1.toml
#        just generate config/block-3x1.5.toml
# ---------------------------------------------------------------------------

# render a config, all formats (stl, 3mf, obj, step)
generate config:
    uv run scripts/generate.py {{config}}

# render a config, mesh formats only (stl, 3mf, obj -- no step)
meshes config:
    uv run scripts/generate.py {{config}} --formats stl,3mf,obj

# dev convenience: run a brep/*.py source directly (its own __main__), e.g.
# while iterating on a source in isolation -> dist/*.brep.stl + *.step
brep config=("config/block-3x1.5.toml"):
    uv run brep/keepout_base.py {{config}}

# ---------------------------------------------------------------------------
# Parity gate — validates a brep port against an OpenSCAD reference while
# BOTH [meta] model and [meta] brep are set on a config (i.e. during a
# port, before the .scad is retired). None of the shipped configs have a
# [meta] model anymore, so these only apply to a future in-progress port.
# Not tunable — see docs/brep-architecture.md's Constraints section.
# ---------------------------------------------------------------------------

# compare OpenSCAD vs brep output for a config with BOTH [meta] model and
# [meta] brep set; fails if max deviation on the foot/pocket region >= 0.05mm
parity config:
    uv run scripts/parity_check.py {{config}}

# same, with the baseplate pocket's (different-from-the-block) profile
# height for the Hausdorff z-cutoff -- see brep/gridfinity_baseplate_profile.py
parity-baseplate:
    uv run scripts/parity_check.py {{config}} --profile-height 4.65

# remove generated outputs
clean:
    rm -rf dist
