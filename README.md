# keepout-grid

Reproducible generator for **Keepout Storage** Gridfinity baseplates, built on
[GridFlock](https://github.com/yawkat/GridFlock). One command regenerates a
baseplate on any machine; every tagged release ships a package with all major 3D
formats. The current production design is **Billconch v1**
([`config/billconch-v1.toml`](config/billconch-v1.toml)); additional drawer
designs live alongside it as further config files.

## What's locked in

- **Design standard:** GridFlock baseplate (true 42 mm Gridfinity profile via Gridfinity Rebuilt).
- **Pinned engine versions** (vendored — no network needed to build):
  - GridFlock `88657f6aa85d6a58f1e481ba58e73b5455452d7b`
  - Gridfinity Rebuilt `910e22d8607fd7f5f51ad5e5cbc5287a76810bfd`
- **Single source of truth for geometry:** `config/billconch-v1.toml` — every GridFlock parameter, explicit and documented.

## Repository layout

```
config/billconch-v1.toml      # all baseplate parameters for the Billconch design
scripts/generate.py           # config -> OpenSCAD -> STL/3MF/OBJ (+ STEP via FreeCAD)
scripts/mesh_to_step.py       # FreeCAD mesh->STEP helper
vendor/gridflock/             # GridFlock + Gridfinity Rebuilt, pinned & vendored
vendor/.gridflock-sha         # recorded upstream commit pins
docs/measurements.md          # drawer measurements / fit record
.github/workflows/release.yml # CI: build + attach package to each release
dist/                         # generated output (gitignored)
justfile                      # local commands
```

## Prerequisites (local generation)

| Tool | Purpose | Install |
|---|---|---|
| [uv](https://docs.astral.sh/uv) | runs Python tooling (pinned 3.13) + extracts SVG paths | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| [just](https://just.systems) | task runner (optional but convenient) | `brew install just` |
| **OpenSCAD (development/nightly build)** | renders the model — **the stable release will not open GridFlock** | https://openscad.org/downloads.html#snapshots |
| [FreeCAD](https://www.freecad.org) | STEP export only | `brew install --cask freecad` / apt |

## Generate locally

```bash
just setup       # one-time: extract puzzle-connector paths from the SVG
just generate    # render stl, 3mf, obj, step + BUILD_MANIFEST.txt into dist/
just meshes      # mesh formats only (no FreeCAD needed)
```

If your OpenSCAD binary isn't named `openscad` (e.g. a nightly AppImage):

```bash
OPENSCAD=/path/to/OpenSCAD-nightly.AppImage just generate
```

Without `just`: `uv run scripts/generate.py config/billconch-v1.toml`.

## Releases (automated)

Pushing a version tag builds the package in CI and attaches it to a GitHub Release:

```bash
git tag v1.0.0 && git push origin v1.0.0
```

The workflow ([.github/workflows/release.yml](.github/workflows/release.yml)) installs a
pinned OpenSCAD nightly + FreeCAD, runs the generator, and uploads
`keepout-grid-billconch-v1-v1.0.0.zip` containing **STL, 3MF, OBJ, STEP**, the exact
config, CREDITS, and `BUILD_MANIFEST.txt` (engine versions + per-file SHA-256). A
manual run (Actions → Run workflow) produces the same package as an artifact.

## A note on STEP

OpenSCAD is a **mesh** kernel and cannot emit STEP directly. The STEP is produced
by converting the mesh in FreeCAD, so it is a **tessellated solid** (valid STEP,
imports into any CAD tool) rather than a parametric B-rep. The **STL / 3MF are the
authoritative print geometry**.

## Customising the design

Edit `config/billconch-v1.toml`. Lock `plate_size` and `edge_adjust` (the drawer-fit
trim border) from the physical test-fit trim piece — see
[docs/measurements.md](docs/measurements.md). For a new design, copy to
`config/<name>.toml`, change `design_name`, and pass it to the generator.

## Attribution

See [CREDITS.md](CREDITS.md). GridFlock is MIT/CC-BY-4.0; this repo is MIT (see LICENSE).
