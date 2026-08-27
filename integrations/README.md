# CAD integrations (Phase 3)

Per [docs/brep-architecture.md](../docs/brep-architecture.md) #5.3: **thin
adapters only**. Nothing in this folder decides a dimension, offset, or
tolerance -- every one of those lives in `brep/` (or, before a part is
ported, in its `.scad`). An integration's whole job is getting geometry
`just generate` already produced into a CAD package's UI.

Regenerate outputs first:

```sh
just generate config/block-3x1.5.toml   # writes dist/block-3x1.5.step (true B-rep, brep/ pipeline)
```

## FreeCAD

**Plain STEP import needs no code.** `dist/*.step` is standard STEP AP214;
File > Import (or drag-and-drop) in FreeCAD opens it directly, with real
selectable faces and fillets (not facet strips) because it came from
`brep/`, not `mesh_to_step.py`.

**`freecad_load.py`** gives you the same result from inside FreeCAD's
Python, going straight from a TOML config to a `Part::Feature` without an
intermediate `just generate` step -- handy while iterating on a `brep/*.py`
source:

```sh
# headless
freecadcmd integrations/freecad_load.py -- config/block-3x1.5.toml

# GUI: FreeCAD's bundled Python needs build123d once --
#   <freecad's python> -m pip install build123d
# then from the FreeCAD Python console, with a document open:
#   exec(open("integrations/freecad_load.py").read())
```

Re-running adds a new `Part::Feature` rather than mutating one in place, so
FreeCAD's undo/compare works normally -- delete the stale feature yourself
if you don't want both around.

*Not tested against a real FreeCAD install (none is available on the
machine this was written on) -- verify the first run yourself.*

## Fusion 360

Fusion has no headless mode and no direct object handoff from a script --
[`fusion/KeepoutStorage/`](fusion/KeepoutStorage/) is a normal Fusion add-in
with two toolbar commands (Solid > Create panel):

- **Keepout: Import** -- pick a `dist/*.step` file, bring it in as new
  bodies (one per named solid).
- **Keepout: Update** -- re-import the same STEP file and swap out the
  bodies a previous Import/Update brought in from it. Use this after
  editing a TOML config and re-running `just generate`.

Install:

```sh
# macOS
ln -s "$(pwd)/integrations/fusion/KeepoutStorage" \
  ~/"Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/KeepoutStorage"
```

then Fusion's Scripts and Add-Ins dialog (Shift+S) > Add-Ins tab >
**Keepout Storage** > Run.

*Not tested against a real Fusion install (the `adsk` API only exists
inside Fusion's embedded Python) -- this follows Fusion's documented
add-in/command patterns, but verify the first Import/Update yourself.*

## OpenSCAD

No adapter -- it remains the baseplate authority (`vendor/gridflock/`) and
the parity reference for ported models, and can be retired per-model as
ports prove parity (`just parity`).

## Acceptance round trip (docs/brep-architecture.md #5.3)

1. Edit a value in `config/block-3x1.5.toml` (e.g. `deck`).
2. `just generate config/block-3x1.5.toml`.
3. In Fusion: **Keepout: Update**, pointed at the regenerated
   `dist/block-3x1.5.step`.
4. Place a joint on one of the new bodies' foot fillet faces -- it should
   be a single selectable face (conical/cylindrical), not a strip of
   triangles.

Steps 3-4 need a live Fusion session and are the one part of this repo's
pipeline that stays manual; everything up through step 2 is what `just
generate` / `just parity` already automate and gate.
