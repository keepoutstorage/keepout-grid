---
name: step-to-brep
description: Turn a hand-modeled STEP file (e.g. a Fusion 360 export) for a part that sits on a keepout-grid base block into this repo's build123d representation. Two paths -- capture the body as a static "topper" asset on the parametric base (bottle holder), or use the STEP purely as a dimensioned reference and remodel the whole part parametrically (dispenser). Use whenever the user provides a new or updated STEP for a base-block part (a bottle holder, tray, bin, dispenser, etc).
allowed-tools:
  - Bash(uv run */scripts/step_import.py*)
  - Bash(uv run */scripts/generate.py*)
  - Bash(python3 */scripts/bambu_printer.py*)
  - AskUserQuestion
  - Read
  - Write
  - Edit
  - Glob
  - Grep
---

# STEP → brep: importing a hand-modeled part

## Why this exists

`docs/brep-architecture.md` is binding: **one geometry kernel** (build123d),
**parametric where it can be** (`config/*.toml` drives `brep/*.py`). A part
someone modeled by hand in Fusion 360 doesn't fit that directly -- its shape
isn't expressible as a handful of TOML numbers. The resolution this repo
uses: split the part into what's genuinely parametric (the Gridfinity-pitch
base block, already fully handled by `brep/keepout_base.py`) and what's a
real, one-off design (the custom body on top of it), and capture the latter
**once**, as a static STEP asset under `brep/assets/`, rather than trying to
re-derive it from parameters. See `brep/bottle_holder.py` and
`config/bottle-holder-3x1.5.toml` for the worked example this pattern was
built from.

**build123d only.** Do not reach for FreeCAD or CadQuery for the inspect/
render steps below. FreeCAD has no real headless mode (a prior project in
this workspace, `Harappa Gate Connector`, tried exactly this job and
documented rejecting FreeCAD for being "GUI-process-bound... no real
headless/CI mode" -- see its `.ai/plans/cadquery-pipeline-plan.md`).
CadQuery would work, but it's a second OCCT wrapper alongside build123d for
no benefit -- build123d already does everything needed here:
`import_step()` for inspection, `Solid.project_to_viewport()` (OCCT's HLR
algorithm) + `ExportSVG` for multi-view line-art rendering. All of it lives
in `scripts/step_import.py` -- use that, don't hand-roll OCP calls inline.

## Two paths -- decide at step 4

**Capture** (steps 1-7 below): the STEP was modeled ON this repo's base
block (its feet boolean-match `keepout_base_block()` exactly), and the
body on top is a genuine one-off shape. `split` isolates it as a static
asset. `brep/bottle_holder.py` is this path.

**Remodel** (the section after step 7): the STEP was NOT built on our base
-- `split` fails and the reason is a different foot implementation, a
different corner radius, an inch-grid origin -- and/or the body is
actually a handful of prismatic features (walls, holes, bosses, a thread)
that a parametric model expresses better than a frozen asset. Then the
STEP is a **reference**, not an input: measure it, model it from
`keepout_base_block()` up, and prove the result against it.
`brep/dispenser.py` is this path.

Do NOT paper over a mismatched base by bending the parametric side to
meet the asset (a lofted deck, a per-product corner radius, a manual
offset). That was tried for the dispenser and rejected: it leaves a
visible size change between base and body. The base's corner radius is
`keepout_corner_radius()` (BASE_TOP_RADIUS) and everything above it
shares that radius -- which is exactly why a mismatched STEP gets
remodeled rather than captured.

## The procedure

### 1. Inspect

```sh
uv run scripts/step_import.py inspect /path/to/part.step
```

Read the solid count, bounding box, and volume before anything else. More
than one top-level solid means the design wasn't modeled/exported as one
fused body -- stop and figure out why before proceeding (the `split` step
below assumes one solid).

### 2. Render and Read every PNG

```sh
uv run scripts/step_import.py render /path/to/part.step --out-dir dist/previews
```

Writes `iso`/`front`/`top`/`right` PNGs. **Read every one** -- a render you
didn't look at isn't a render. This is your only chance to catch "that's
not what I think it is" before you start subtracting solids from it.

### 3. Confirm the grid parameters

You need `units` (e.g. `3,1.5`), `partial_first` (e.g. `false,false`), and
`deck` (mm) -- the same three values every `brep/<product>.py` config
already exposes. If the user has already told you the grid size (as with
the bottle mount, "3 x 1.5 grid"), use that. Otherwise ask -- don't guess by
reverse-engineering the bounding box; `keepout_block_span()` for a given
`units`/`partial_first` is easy to compute forward, error-prone to invert.

### 4. Split -- verify alignment AND isolate the static asset

```sh
uv run scripts/step_import.py split /path/to/part.step \
    --units 3,1.5 --partial-first false,false --deck 1.2 \
    --out brep/assets/<name>_top.step
```

This builds `keepout_base_block(units, deck, CELL, partial_first)` from
`brep/keepout_base.py` and checks that it is **fully contained** in the
imported solid (`base - mount` must be empty) before writing
`mount - base` to `--out`. This is the load-bearing check in the whole
workflow: it proves the STEP's coordinate frame matches ours (feet
origin at the block's lower-left corner, z = 0 up) with no offset needed.

**If it fails** (nonzero leftover volume), the frames don't match. Do not
add a manual offset to force it through -- that's exactly the kind of
guessed correction this repo's binding constraints exist to prevent (see
`docs/brep-architecture.md` §6). Instead, work out why: wrong `units`/
`partial_first`/`deck`, the design not actually built on our base block's
frame, or a rotation. If the cause is a parameter, fix it and re-run
`split`. If the cause is that the part simply wasn't built on our base
(sweep the base through a range of z-offsets: a leftover that never
reaches zero and sits as a thin sliver around the whole perimeter means
a different foot profile / corner radius, not an offset), switch to the
**remodel** path below -- do not capture it.

### 5. Wire it into `brep/` + `config/`

**Existing product** (its `brep/<name>.py` already has a `top_geometry`
parameter, e.g. `bottle_holder.py`): just point the config's
`[body] top_geometry` at the new asset path.

**New product**: scaffold `brep/<name>.py` from `brep/bottle_holder.py`'s
pattern --

```python
from keepout_base import CELL, keepout_base_block

def build(params: dict) -> dict[str, Part]:
    units = tuple(params.get("units", ...))
    partial_first = tuple(params.get("partial_first", ...))
    deck = params.get("deck", ...)
    top_geometry = params.get("top_geometry")

    block = keepout_base_block(units, deck, CELL, partial_first)
    if top_geometry:
        asset_path = (REPO / top_geometry).resolve()
        block = block + import_step(str(asset_path))
    block.label = "<name>"
    return {"<name>": block}
```

and a `config/<name>.toml` with `[meta] brep = "brep/<name>.py"`,
`[grid]`, and `[body] top_geometry = "brep/assets/<name>_top.step"` --
same shape as every other config (`config/<name>.toml`'s `[meta]`/`[grid]`/
`[body]` sections, flat per the repo's config rule).

### 6. Regenerate and compare

```sh
just generate config/<name>.toml
uv run scripts/step_import.py render dist/<name>.step --out-dir dist/previews --name <name>_regenerated
```

Read the regenerated renders next to the original's from step 2 -- they
should look identical. As a numeric cross-check, `inspect` the regenerated
STEP and confirm its bbox/volume reproduce the original mount's (the
`split` step already printed those numbers -- `base.volume + top_only.volume`
should equal the original mount's volume to the same precision).

### 7. Confirm the magnet pause layer (if this part has magnets)

Skip this step entirely if the config has no `[corner_magnets]`/
`[floor_magnets]` enabled.

Otherwise, `scripts/generate.py` already baked a print pause into the
`.3mf` step 6 just produced -- but its Z comes from a
`skin + magnet_thickness + depth_clearance` *estimate* unless the config
sets an explicit `pause_layer`. That estimate is a starting point, not a
substitute for looking at the actual part: confirm it before calling the
conversion done.

1. **Ask the user** (`AskUserQuestion`) to open `dist/<name>.3mf` in Bambu
   Studio, slice it, and step through the Preview near the pocket's cap
   height -- confirm the pause lands after the cavity is still open (the
   magnet is still droppable in) but the very next layer bridges it
   closed. Ask which layer number Bambu reports there (the Preview
   slider's layer count, or the gcode's own `M73 L<N>`).
2. **Write that number into the config** as `pause_layer` under the SAME
   `[corner_magnets]`/`[floor_magnets]` section (see
   `config/bottle-holder-3x1.5.toml` for the pattern) -- this becomes
   authoritative. `scripts/generate.py`'s `_magnet_pause_z()` computes the
   real pause Z from it directly (via the config's own `print_settings`
   template's `layer_height`/`initial_layer_print_height`), instead of
   trusting the formula alone. It prints a warning (not an error) if the
   confirmed layer's Z deviates more than 0.5 mm from the formula
   estimate -- worth a second look if that fires, since it usually means
   the wrong layer was read off the slicer.
3. **Regenerate and verify with a real slice**, not just the embedded XML
   (a headless slice is the same check `PRINT-SETTINGS.md` already
   prescribes for print settings generally):
   ```sh
   just generate config/<name>.toml
   python3 scripts/bambu_printer.py slice dist/<name>.3mf /tmp/pause_check.gcode.3mf --plate 1
   unzip -o /tmp/pause_check.gcode.3mf -d /tmp/pause_check
   grep -B3 "M400 U1" /tmp/pause_check/Metadata/plate_1.gcode   # confirm M73 L<N> matches
   ```

## Remodel path: the STEP as a dimensioned reference

Same steps 1-3 (inspect, render, confirm grid), then:

### R1. Measure -- off the B-rep, never off a bounding box

```sh
uv run scripts/step_import.py faces /path/to/part.step        # every face, z-sorted
uv run scripts/step_import.py faces /path/to/part_lid.step
```

Read wall thickness, floor thickness, hole diameters, boss/cone angles,
corner radii and feature axes straight from the cylinder/cone/plane
parameters. Sanity-check each against the face AREA the dump prints (a
quarter-cylinder of radius r and height h has area pi*r*h/2; an annulus
pi*(R^2-r^2)) -- that catches a misread radius instantly. Expect inch
values in a Fusion export (2.54, 1.27, 0.127, 25.4...) and notice when a
feature sits at an inch-grid position rather than a design-meaningful one
(the dispenser's spout was at y=25.4 = 1.0in, 0.4mm off the wall's
centre: centred in the remodel, on purpose).

For anything a horizontal or axial slice explains better (a stepped hole,
a skirt, a foot), take a section: intersect the solid with a thin `Box`
(0.02 mm) at that plane and list the cut's vertices -- see the session
scratch scripts for the dispenser. Booleans through **B-spline** faces
(a modeled thread) fail silently and return None; for those, sample the
face directly with `face.position_at(u, v)` and unwrap it (for a thread:
`z_local = (z - pitch*theta/2pi) mod pitch` vs radius gives the flank
profile, its scatter proves pitch + handedness).

### R2. Model from the base up

`brep/<name>.py` with a `DEFAULTS` dict holding every measured number
(config `[body]`/`[lid]` keys override them), building on
`keepout_base_block()` and sizing every wall corner with
`keepout_corner_radius()`. Overlap solids rather than butting them
(extrude walls from the deck's BOTTOM, not its top face). A helical
thread is three `Helix` edges joined with `Face.make_surface_from_curves`
plus two planar caps -> `Solid(Shell(...))`; a frenet `sweep` of the
profile produces a solid OCCT booleans silently ignore.

### R3. Prove it against the reference

Shift the reference into our frame and compare piece by piece:
`ours - ref` and `ref - ours` volumes with the bounding box of every
leftover solid, and horizontal slice areas at a dozen heights. Every
nonzero must be explained by a *deliberate* change (corner radius,
centring) with the predicted number matching -- e.g. four corners at
`4*(1-pi/4)*(r_ref^2 - r_ours^2)*height`. Repeat the thread unwrap on the
generated part: root/crest phase within 0.001 mm of the reference.
Render both pieces and Read the PNGs.

## Common mistakes

- **Skipping the render step.** Numbers can look plausible and still be
  wrong (mirrored geometry, wrong face selected as "up"). Always look.
- **Forcing `split` past an alignment failure with a manual offset.** If
  `base - mount` isn't empty, something is actually wrong -- find it.
- **Reaching for FreeCAD/CadQuery.** build123d already does this job; see
  "Why this exists" above.
- **Shipping a magnet pause on the formula estimate alone.** Skip the
  step-7 human confirmation and a slightly-off cavity depth or an
  unexpected local wall thickness can pause too early (cavity not fully
  formed) or too late (already capped) -- the failure mode is invisible
  until someone's actually inserting magnets mid-print.
