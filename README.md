# keepout-grid

Reproducible generator for **Keepout Storage** Gridfinity baseplates, built on
[GridFlock](https://github.com/yawkat/GridFlock). One command regenerates a
baseplate on any machine; every tagged release ships a package with all major 3D
formats. The current production design is **Billconch 50 mm v1**
([`config/billconch-50mm-v1.toml`](config/billconch-50mm-v1.toml)); additional drawer
designs live alongside it as further config files.

## What's locked in

- **Design standard:** GridFlock baseplate on the Gridfinity Rebuilt engine, run with a custom 50 mm cell pitch (`BASEPLATE_DIMENSIONS = [50, 50]`) for the Billconch drawer.
- **Pinned engine versions** (vendored — no network needed to build):
  - GridFlock `88657f6aa85d6a58f1e481ba58e73b5455452d7b`
  - Gridfinity Rebuilt `910e22d8607fd7f5f51ad5e5cbc5287a76810bfd`
- **Single source of truth for geometry:** `config/billconch-50mm-v1.toml` — every GridFlock parameter, explicit and documented.

## Repository layout

```
config/*.toml                 # the INPUT FILES: one per design (baseplate, blocks, bins)
modules/keepout_base.scad     # our shared primitives (fractional-cell base blocks)
models/baseplate.scad         # wrapper around GridFlock — the ONLY GridFlock consumer
models/*.scad                 # our other products (base_block, bottle_holder)
scripts/generate.py           # config -> OpenSCAD -> STL/3MF/OBJ (+ STEP via FreeCAD)
scripts/mesh_to_step.py       # FreeCAD mesh->STEP helper (called by generate.py)
vendor/gridfinity-rebuilt/    # THE ENGINE (profile source), pinned & vendored — NEVER EDIT
vendor/gridflock/             # GridFlock baseplate layout layer, pinned & vendored — NEVER EDIT
vendor/.gridflock-sha         # recorded upstream commit pins (one per dependency)
docs/module-architecture.md   # why the generators are layered the way they are
docs/measurements.md          # drawer measurements / fit record
.github/workflows/release.yml # CI: build + attach package to each release
dist/                         # generated output (gitignored)
justfile                      # local commands
```

Geometry is layered — engine (`vendor/gridfinity-rebuilt/`) → `modules/` (our
primitives) → `models/` (our products) — so blocks and plates mate by
construction. GridFlock (`vendor/gridflock/`) is a separate vendored dependency
used only by `models/baseplate.scad`. See [CLAUDE.md](CLAUDE.md) for the rules
and [docs/module-architecture.md](docs/module-architecture.md) for the reasoning.

---

## Quick start

```bash
git clone https://github.com/keepoutstorage/keepout-grid.git
cd keepout-grid

# install the prerequisites below (uv + an OpenSCAD nightly are the only must-haves),
# then generate every format into dist/:
just baseplate
#   …or, without `just` (run `just gridflock-setup` once first, for puzzle paths):
uv run scripts/generate.py config/billconch-50mm-v1.toml
```

That produces `dist/billconch-50mm-v1.stl`, `.3mf`, `.obj`, `.step`, and
`BUILD_MANIFEST.txt`. If you haven't installed FreeCAD, STEP is skipped
automatically (a warning, not an error); or pass `--formats stl,3mf,obj`.

---

## Prerequisites

You do **not** need to install Python separately — `uv` provisions the correct
Python (3.13) automatically the first time it runs.

| Tool | Required? | Purpose |
|---|---|---|
| **uv** | yes | runs the Python tooling and extracts the SVG puzzle paths |
| **OpenSCAD — development/nightly build** | yes | renders the model. **The stable release cannot open GridFlock** (it uses newer language features). |
| **FreeCAD** | only for STEP | converts the mesh to a STEP file |
| **just** | optional | convenience task runner; every command has a plain fallback |

### 1. uv

- **macOS / Linux:** `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **Windows (PowerShell):** `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

Restart your shell, then confirm: `uv --version`.

### 2. OpenSCAD (development/nightly build — required)

> ⚠️ Use a **nightly / development snapshot**, not the stable 2021.01 release.
> The stable build will fail to parse GridFlock. Downloads (look under "Development
> Snapshots"): https://openscad.org/downloads.html#snapshots

- **macOS (Homebrew):**
  ```bash
  brew install --cask openscad@snapshot
  ```
  The CLI binary lives inside the app bundle. Find it once and reuse it:
  ```bash
  export OPENSCAD="$(ls -d /Applications/OpenSCAD*.app/Contents/MacOS/OpenSCAD 2>/dev/null | head -1)"
  "$OPENSCAD" --version    # should print a 2024-or-later dev build
  ```
- **Linux (Ubuntu/Debian) — nightly apt package:**
  ```bash
  wget -qO- https://files.openscad.org/OBS-Repository-Key.pub \
    | sudo tee /etc/apt/trusted.gpg.d/obs-openscad-nightly.asc >/dev/null
  echo 'deb https://download.opensuse.org/repositories/home:/t-paul/xUbuntu_24.04/ ./' \
    | sudo tee /etc/apt/sources.list.d/openscad.list >/dev/null
  sudo apt-get update && sudo apt-get install -y openscad-nightly
  ```
  This installs the binary as `openscad-nightly`, so set `OPENSCAD=openscad-nightly`
  (see below). On other distros, download the nightly **AppImage** instead and point
  `OPENSCAD` at it.
- **Windows:** download the nightly `.exe`/zip from the link above and set
  `OPENSCAD` to the full path of `openscad.exe` (run the commands from Git Bash or WSL).

If your OpenSCAD is simply named `openscad` and is on your `PATH`, you don't need
to set anything. Otherwise tell the generator where it is with the `OPENSCAD`
environment variable (examples in [Generate locally](#generate-locally)).

### 3. just (optional)

- macOS: `brew install just` · Linux: `cargo install just` or your package manager · Windows: `winget install Casey.Just`

Everything `just` does is shown as a plain command too, so this is optional.

### 4. FreeCAD (only if you want the STEP file)

- macOS: `brew install --cask freecad` — CLI at
  `/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd`
  (older builds: `/Applications/FreeCAD.app/Contents/MacOS/freecadcmd`)
- Linux: `sudo apt-get install -y freecad` — provides `freecadcmd`
- Windows: install FreeCAD and use `freecadcmd.exe` from its `bin` folder

If `freecadcmd` isn't on your `PATH`, set the `FREECAD` environment variable to its
full path. If FreeCAD is missing, `generate.py` simply **skips STEP with a warning**
and still produces STL/3MF/OBJ.

---

## Generate locally

The **input file** is a TOML config under `config/` — `config/billconch-50mm-v1.toml`
holds every GridFlock parameter, each documented inline. The workflow is: edit the
config, run the generator, collect the files from `dist/`.

**With `just`:**
```bash
just baseplate   # all formats (stl, 3mf, obj, step). STEP is skipped with a warning
                 # if FreeCAD is absent, so this is safe without it.
just clean       # delete dist/
```

**Without `just`:**
```bash
just gridflock-setup                                                           # once: extract puzzle paths
uv run scripts/generate.py config/billconch-50mm-v1.toml                       # all formats
uv run scripts/generate.py config/billconch-50mm-v1.toml --formats stl,3mf,obj # skip STEP
```
The `just baseplate` recipe runs `gridflock-setup` for you; it extracts the
puzzle-connector paths from `puzzle.svg` that GridFlock needs. That step belongs to
the baseplate pipeline only — other models don't use it.

**Pointing at a non-default OpenSCAD / FreeCAD binary:**
```bash
# macOS example (snapshot cask):
OPENSCAD="$(ls -d /Applications/OpenSCAD*.app/Contents/MacOS/OpenSCAD | head -1)" just baseplate

# Linux example (apt nightly):
OPENSCAD=openscad-nightly just baseplate

# also pinning FreeCAD's CLI (macOS example):
OPENSCAD="…/OpenSCAD" FREECAD="/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd" \
  uv run scripts/generate.py config/billconch-50mm-v1.toml
```

### What you should get

After a successful run, `dist/` contains:

```
billconch-50mm-v1.stl        binary STL (authoritative print geometry)
billconch-50mm-v1.3mf        3MF (slicer-ready)
billconch-50mm-v1.obj        OBJ (general 3D tools)
billconch-50mm-v1.step       STEP (CAD interchange; tessellated — see note below)
BUILD_MANIFEST.txt      build date, engine versions, pinned commits, per-file SHA-256
```

Open `BUILD_MANIFEST.txt` to confirm the OpenSCAD version and commit pins that were
used. A quick sanity check: the plate splits into bed-sized segments separated by
~10 mm gaps, with puzzle connectors at the segment-edge intersections.

> `BUILD_MANIFEST.txt` is written per **run**, not per design — generating a
> different model overwrites it.

---

## Generating other models (blocks, bins, holders)

The baseplate is one of several designs. Which `.scad` gets rendered is chosen by
the config, via `[meta] model`:

```toml
[meta]
design_name = "block-3x1.5"
model = "models/base_block.scad"   # required — the repo-relative .scad to render
                                   # (the baseplate names models/baseplate.scad)

[grid]
units = [3, 1.5]                   # cells; fractional sizes are supported
```

```sh
just meshes config/block-3x1.5.toml                     # stl/3mf/obj (add STEP with `just generate`)
uv run scripts/pack_plates.py config/block-3x1.5.toml   # same split/pack step as the plate
```

The `1.5` is the point: it spans one full 50 mm row plus the 25 mm half-row at the
back of the drawer plate. Upstream Gridfinity generators only do whole cells.

**To add a product**, write `models/<name>.scad` (call `keepout_base_block()` and
add your own top geometry) plus `config/<name>.toml`. No engine changes are
needed, and the block will mate with the plate by construction — see
[CLAUDE.md](CLAUDE.md).

> **Do not run `just magnets` on a block or bin.** `add_floor_magnets.py` assumes
> baseplate geometry (four corner pockets per segment, a seam inferred from plate
> bounds, a flat plate of uniform height).

---

## Print-ready plates (split + pack)

The generator emits the whole baseplate as **one** mesh with the segments spaced
apart — handy for review, but you can't drop it straight onto a printer. To get
print-ready files, run:

```bash
just plates                              # default config
just plates config/billconch-50mm-v1.toml
#   …or directly:
uv run scripts/pack_plates.py config/billconch-50mm-v1.toml
```

This reads the combined `dist/<name>.stl`, splits it into its individual
segments, and writes:

```
<name>-1.stl, <name>-2.stl, …   each segment as its own file (numeric suffix)
<name>-plates.3mf               ONE Bambu project holding every plate
```

`<name>-plates.3mf` is a single Bambu Studio project: each plate holds the
**maximum** number of segments that fit on a 256 × 256 mm Bambu Lab X1 Carbon
plate (centred, non-overlapping, parts rotated 90° only when it helps), spilling
onto more plates as needed, and the plates are tiled in BambuStudio's grid so
they all load automatically from the one file. The packing area matches the
config's `bed_size`, so any segment that passed segmentation is guaranteed to
fit. Open `-plates.3mf` in Bambu Studio / OrcaSlicer; every plate appears, ready
to slice. (The per-segment STLs are kept for manual plating or other slicers.)

Tune the plate with `--plate` (physical size, default 256), `--usable` (packing
area, default = `bed_size`) and `--gap` (spacing between parts, default 5 mm).

---

## Captive floor magnets (post-generation)

The Billconch insert is held down onto the safe's bare carbon-steel floor by
**captive magnets — four per printed half, one near each corner.** Lateral location
comes from the snug drawer fit (the plate presses into the safe's edge foam), so the
between-halves puzzle connector is turned **off** (`connector_intersection_puzzle = false`);
the seam is a plain butt joint. Because the magnets pull against steel and not against
each other, **polarity does not matter** — any magnet, any way up.

This is a **post-generation** step: GridFlock/OpenSCAD has no notion of corner floor
magnets, so `scripts/add_floor_magnets.py` cuts the pockets into the generated segments
using `scripts/add_floor_magnets.scad`.

```bash
just magnets                                   # default config
just magnets config/billconch-50mm-v1.toml
#   …or directly (after `just baseplate` has produced dist/*.stl):
uv run scripts/add_floor_magnets.py config/billconch-50mm-v1.toml
```

It reads the combined `dist/<name>.stl`, splits it into segments (so it knows which
edge is the seam and which are outer), places four pockets per segment, calls OpenSCAD
to difference the captive cavities, and writes:

```
<name>-1-magnets.stl, <name>-2-magnets.stl, …   each half with pockets
<name>-magnets-plates.3mf                        ONE Bambu project, all plates
```

**Geometry (all in `[floor_magnets]` in the config):** each cavity leaves a thin solid
`skin` (default 0.4 mm = 2 layers) below the magnet on the steel side and keeps the
plate's own top surface as a cap, so the magnet is **fully enclosed**. Default magnet is
**⌀5 × 2 mm N52**, which fits every border including the narrow 7.5 mm front; the front
corners are inset tighter (`inset_south = 4.5`) so the pocket stays inside that border and
clears the 1.5 mm bottom chamfer. The two seam-side pockets are pulled `inner_offset`
(12 mm) inboard off the fragile seam onto solid border material.

**Printing — insert during a pause.** The pocket is a sealed void, so add a filament pause
at the layer where the cavities are open (bin side), drop a magnet into each, resume, and
the printer bridges the caps closed. Warnings worth heeding: on a steel/magnetic printer
bed a loose N52 will want to snap down — the printed skin sits between it and the bed, so
just seat each one deliberately; and keep loose magnets away from the bed's magnet array.
Prefer `sealed = false` (open-top + a dab of CA glue) if pausing is fussy.

**Tuning.** To hold harder, thin `skin` toward 0.3/0.2 mm (validate on a coupon that the
magnet never punches through) or bump `magnet_diameter` to 6 for the roomy north/side
corners (leave `front_magnet_diameter = 5`). Set `enabled = false` to skip the step.
Full rationale and the force budget are in
[docs/magnet-floor-retention-plan.md](docs/magnet-floor-retention-plan.md).

## Troubleshooting

- **`openscad: command not found`, or a parse/syntax error like `unknown module` /
  `WARNING: Ignoring unknown variable`** — you're either missing OpenSCAD or using
  the **stable** release. Install a nightly (above) and set `OPENSCAD` to it.
  Verify with `"$OPENSCAD" --version` (needs a 2024-or-later dev build).
- **`WARNING: Can't get font sans-serif`** — harmless on a normal desktop OpenSCAD;
  it only matters if your environment has no fonts, in which case the segment
  numbering text is skipped. Install system fonts, or set `numbering = false` in the
  config if you don't need it.
- **STEP file missing / "FreeCAD not found"** — install FreeCAD and/or set `FREECAD`
  to its `freecadcmd` path, or pass `--formats stl,3mf,obj` to skip STEP intentionally.
- **`uv` downloads Python on first run** — expected; it caches it afterward.

---

## Releases (automated)

Pushing a version tag builds the package in CI and attaches it to a GitHub Release:

```bash
git tag v1.0.0 && git push origin v1.0.0
```

The workflow ([.github/workflows/release.yml](.github/workflows/release.yml)) installs a
pinned OpenSCAD nightly + FreeCAD, runs the generator, and uploads
`keepout-grid-billconch-50mm-v1-v1.0.0.zip` containing **STL, 3MF, OBJ, STEP**, the exact
config, CREDITS, and `BUILD_MANIFEST.txt` (engine versions + per-file SHA-256). A
manual run (Actions → Run workflow) produces the same package as an artifact.

## A note on STEP

OpenSCAD is a **mesh** kernel and cannot emit STEP directly. The STEP is produced
by converting the mesh in FreeCAD, so it is a **tessellated solid** (valid STEP,
imports into any CAD tool) rather than a parametric B-rep. The **STL / 3MF are the
authoritative print geometry**.

## Customising the design

Edit the input file `config/billconch-50mm-v1.toml`. The two values to lock from the
physical test-fit trim piece are `plate_size` and `edge_adjust` (the drawer-fit trim
border) — see [docs/measurements.md](docs/measurements.md). For a new design, copy
the file to `config/<name>.toml`, change `design_name`, and pass it to the
generator: `uv run scripts/generate.py config/<name>.toml`.

## Attribution

See [CREDITS.md](CREDITS.md). GridFlock is MIT/CC-BY-4.0; this repo is MIT (see LICENSE).
