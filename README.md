# keepout-grid

Reproducible generator for **Keepout Storage** Gridfinity baseplates and
accessories. One command regenerates a design on any machine; every tagged
release ships a package with all major 3D formats. The current production
design is **Billconch 50 mm v1**
([`config/billconch-50mm-v1.toml`](config/billconch-50mm-v1.toml)); additional
drawer designs live alongside it as further config files.

Every design renders through **build123d** (Python on the OCCT B-rep
kernel) — see [docs/brep-architecture.md](docs/brep-architecture.md). STEP
output is true B-rep (real selectable faces and fillets, jointable in
Fusion 360/FreeCAD), not a mesh conversion.

## What's locked in

- **Design standard:** the Billconch baseplate is a `brep/baseplate.py` port
  of GridFlock's layout logic on the Gridfinity Rebuilt engine, run with a
  custom 50 mm cell pitch, restricted to the feature subset the production
  config actually uses (see `brep/gridflock_layout.py`'s
  `validate_supported()`).
- **Pinned engine versions** (vendored — no network needed to build):
  - GridFlock `88657f6aa85d6a58f1e481ba58e73b5455452d7b` (parsed for layout
    constants only — not executed; see docs/brep-architecture.md)
  - Gridfinity Rebuilt `910e22d8607fd7f5f51ad5e5cbc5287a76810bfd`
- **Single source of truth for geometry:** `config/billconch-50mm-v1.toml` —
  every parameter, explicit and documented.

## Repository layout

```
config/*.toml                 # the INPUT FILES: one per design (baseplate, blocks, bins)
brep/                          # canonical build123d sources -- one per product
brep/baseplate.py               #   the Billconch baseplate (segmentation, pockets, magnets, numbering)
brep/keepout_base.py            #   the base-block primitive every product builds on (feet + deck)
brep/bottle_holder.py           #   bottle holder (parametric base + captured Fusion body asset)
brep/dispenser.py               #   dispenser body + lid (fully parametric, remodeled from a reference STEP)
modules/keepout_base.scad     # OpenSCAD primitives -- still used by any FUTURE unported .scad model
scripts/generate.py           # config -> brep -> STEP/STL/OBJ/3MF (Bambu project)
scripts/bambu_3mf.py          # Bambu-Studio-compatible 3MF writer (one plate per piece or all on one, optional pause)
vendor/gridfinity-rebuilt/    # THE ENGINE (profile source), pinned & vendored — NEVER EDIT
vendor/gridflock/             # GridFlock layout layer, pinned & vendored — NEVER EDIT (parsed for constants only)
vendor/.gridflock-sha         # recorded upstream commit pins (one per dependency)
docs/brep-architecture.md     # the brep decision record -- read this first for any geometry work
docs/module-architecture.md   # historical: why the OpenSCAD generators were layered the way they were
docs/measurements.md          # drawer measurements / fit record
.github/workflows/release.yml # CI: build + attach package to each release
dist/                         # generated output (gitignored)
justfile                      # local commands
```

See [CLAUDE.md](CLAUDE.md) for the full repo rules and
[docs/brep-architecture.md](docs/brep-architecture.md) for the geometry
pipeline's design record and binding constraints.

---

## Quick start

```bash
git clone https://github.com/keepoutstorage/keepout-grid.git
cd keepout-grid

# install uv (the only must-have), then generate every format into dist/:
just generate config/billconch-50mm-v1.toml
```

That produces `dist/billconch-50mm-v1.stl`, `.3mf` (a Bambu Studio project,
plated and ready to slice), `.obj`, per-segment `.step`/`.stl` files, an
assembly `.step`, and `BUILD_MANIFEST.txt`. Pass `--formats stl,3mf,obj` to
skip STEP.

---

## Prerequisites

You do **not** need to install Python separately — `uv` provisions the
correct Python (3.13) automatically the first time it runs. build123d and
every other dependency install automatically too (each script is a
self-contained PEP 723 script).

| Tool | Required? | Purpose |
|---|---|---|
| **uv** | yes | runs all the Python tooling; auto-installs each script's deps |
| **just** | optional | convenience task runner; every command has a plain fallback |

Nothing else is required — every shipped config renders through build123d
(pure Python), with no OpenSCAD/FreeCAD dependency at all. (Porting a
*future* design that still starts as a `.scad` would need OpenSCAD and a
validation tool like the since-removed `scripts/parity_check.py` again —
see docs/brep-architecture.md if you're doing that.)

### 1. uv

- **macOS / Linux:** `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **Windows (PowerShell):** `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

Restart your shell, then confirm: `uv --version`.

### 2. just (optional)

- macOS: `brew install just` · Linux: `cargo install just` or your package manager · Windows: `winget install Casey.Just`

Everything `just` does is shown as a plain command too, so this is optional.

---

## Generate locally

The **input file** is a TOML config under `config/` — each one sets
`[meta] brep` to a repo-relative `brep/<name>.py` source. The workflow is:
edit the config, run the generator, collect the files from `dist/`.

```bash
just generate config/billconch-50mm-v1.toml   # all formats (stl, 3mf, obj, step)
just meshes   config/billconch-50mm-v1.toml   # mesh formats only (stl, 3mf, obj -- no step)
just clean                                     # delete dist/
```

Or without `just`:

```bash
uv run scripts/generate.py config/billconch-50mm-v1.toml
uv run scripts/generate.py config/billconch-50mm-v1.toml --formats stl,3mf,obj
```

### What you should get

After a successful run, `dist/` contains (baseplate example — a two-segment
design):

```
billconch-50mm-v1__segment_0.step   true B-rep STEP, one file per physical segment
billconch-50mm-v1__segment_1.step
billconch-50mm-v1.assembly.step     both segments in one STEP, positioned as printed
billconch-50mm-v1__segment_0.stl    matching per-segment STL
billconch-50mm-v1__segment_1.stl
billconch-50mm-v1.stl               combined mesh (both segments, as generated)
billconch-50mm-v1.obj               OBJ (general 3D tools)
billconch-50mm-v1.3mf               Bambu Studio PROJECT: one plate per segment,
                                     magnet-insertion pause baked in if [floor_magnets]
                                     is enabled -- open it and slice directly
BUILD_MANIFEST.txt                  build date, engine versions, pinned commits, per-file SHA-256
```

Every design gets exactly that one set — `<name>.step`, `<name>.stl`,
`<name>.obj`, `<name>.3mf` — whether it is one printable piece
(`bottle-holder-3x1.5`) or several (`dispenser-1x1`: body + lid; the
baseplate: two segments). A multi-piece STEP holds the pieces as named
solids; the 3MF gets one plate per piece, or every piece on plate 1 when
the config sets `[meta] plate_layout = "single"` (the dispenser: body and
lid print as one job).

Open `BUILD_MANIFEST.txt` to confirm the engine commit pins that were used.

> `BUILD_MANIFEST.txt` is written per **run**, not per design — generating a
> different config overwrites it.

---

## Generating other models (blocks, bins, holders)

The baseplate is one of several designs. Which `brep/*.py` source builds a
config is chosen by `[meta] brep`:

```toml
[meta]
design_name = "bottle-holder-3x1.5"
brep = "brep/bottle_holder.py"     # required — the repo-relative build123d source

[grid]
units = [3, 1.5]                   # cells; fractional sizes are supported
```

```sh
just generate config/bottle-holder-3x1.5.toml
just generate config/dispenser-1x1.toml
```

The `1.5` is the point: it spans one full 50 mm row plus the 25 mm
half-row at the back of the drawer plate. Upstream Gridfinity generators
only do whole cells. (Need a blank block to test fit? Any product config
works for that -- `just brep config/<any>.toml` builds just its base.)

**To add a product**, write `brep/<name>.py` (call `keepout_base_block()`
and add your own top geometry via build123d — see `brep/bottle_holder.py`
for the pattern) plus `config/<name>.toml`. No engine changes are needed,
and the block mates with the plate by construction — see
[CLAUDE.md](CLAUDE.md) and [docs/brep-architecture.md](docs/brep-architecture.md).

---

## Print-ready plates and captive floor magnets

Both are now handled **inline** by `scripts/generate.py`'s `3mf` output —
no separate packing or post-generation step:

- **One plate per physical piece.** `brep/baseplate.py` already emits each
  segment correctly shaped and positioned; `scripts/bambu_3mf.py` writes
  them straight into a single Bambu Studio project, one plate per segment
  (centred, no bin-packing needed — there's nothing left to arrange).
  Open `<name>.3mf` in Bambu Studio / OrcaSlicer; every plate appears,
  ready to slice.
- **Captive floor magnets are baked into the geometry itself.** The
  Billconch insert is held down onto the safe's bare carbon-steel floor by
  captive magnets — four per printed segment, one near each corner.
  Lateral location comes from the snug drawer fit, so the between-segments
  seam is a plain butt joint (polarity doesn't matter — the magnets pull
  against steel, not each other). `brep/gridflock_segment.py`'s
  `floor_magnet_pockets()` cuts each cavity directly into the B-rep solid,
  driven by `[floor_magnets]` in the config: a thin solid `skin` (default
  0.4 mm) is left below the magnet and the segment's own top surface
  remains as a cap, so the magnet is fully enclosed.
- **The print-pause is baked into the 3MF automatically.** When
  `[floor_magnets] enabled = true`, `scripts/bambu_3mf.py` computes
  `pause_z = skin + magnet_thickness + depth_clearance` and writes it into
  the project's `Metadata/custom_gcode_per_layer.xml` on every plate —
  the same mechanism a manual Bambu Studio pause produces. Slice, print,
  and the printer stops right when the cavities are open: drop a magnet
  into each, resume, and it bridges the caps closed.

**Tuning** (all in `[floor_magnets]` in the config): to hold harder, thin
`skin` toward 0.3/0.2 mm (validate on a coupon that the magnet never
punches through) or bump `magnet_diameter` for the roomy corners (keep
`front_magnet_diameter` smaller on a narrow border). Set `enabled = false`
to skip magnet pockets entirely. Full rationale and the force budget are in
[docs/magnet-floor-retention-plan.md](docs/magnet-floor-retention-plan.md)
(written against the earlier post-process version of this step — the
geometry and tuning knobs described there are unchanged).

---

## Troubleshooting

- **`ModuleNotFoundError` / dependency install errors** — each script is a
  self-contained `uv run` PEP 723 script; make sure you're invoking it with
  `uv run scripts/generate.py ...` (or via `just`), not a bare `python3`.
- **`brep source not found` / `NotImplementedError: ... not supported`** —
  a config enabled a GridFlock feature the brep port doesn't implement
  (puzzle connectors, click latches, native magnets, thumbscrews, vertical
  screws, stacked printing, plate walls, Dynamic filler mode, or a
  baseplate Y-axis needing more than one segment). See
  `brep/gridflock_layout.py`'s `validate_supported()` and
  [docs/brep-architecture.md](docs/brep-architecture.md) §5.5 for the exact
  scope boundary.
- **`uv` downloads Python on first run** — expected; it caches it
  afterward.

---

## Releases (automated)

Pushing a version tag builds the package in CI and attaches it to a GitHub Release:

```bash
git tag v1.0.0 && git push origin v1.0.0
```

The workflow ([.github/workflows/release.yml](.github/workflows/release.yml))
runs the generator (no OpenSCAD/FreeCAD needed) and uploads
`keepout-grid-billconch-50mm-v1-v1.0.0.zip` containing **STL, 3MF, OBJ,
STEP**, the exact config, CREDITS, and `BUILD_MANIFEST.txt` (engine
versions + per-file SHA-256). A manual run (Actions → Run workflow)
produces the same package as an artifact.

## A note on STEP

STEP comes straight from build123d/OCCT — a true parametric **B-rep**, not
a tessellated mesh conversion: real planar/conical/cylindrical faces,
selectable and jointable in Fusion 360, FreeCAD, or any other CAD package.
See [docs/brep-architecture.md](docs/brep-architecture.md) for how each
port was originally validated against its OpenSCAD source before that
source was retired.

## Customising the design

Edit the input file `config/billconch-50mm-v1.toml`. The two values to lock
from the physical test-fit trim piece are `plate_size` and `edge_adjust`
(the drawer-fit trim border) — see
[docs/measurements.md](docs/measurements.md). For a new design, copy the
file to `config/<name>.toml`, change `design_name`, and pass it to the
generator: `uv run scripts/generate.py config/<name>.toml`.

## Attribution

See [CREDITS.md](CREDITS.md). GridFlock is MIT/CC-BY-4.0; this repo is MIT (see LICENSE).
