# Keepout Grid — Generator Repo

Parametric generators for the Billconch drawer system: the baseplate, and
the base blocks / bins / holders that drop into it. Target printer:
**Bambu Lab X1C**.

Print settings live in [PRINT-SETTINGS.md](PRINT-SETTINGS.md).
Attribution and upstream pins live in [CREDITS.md](CREDITS.md).

**Geometry pipeline:** every design (blocks/bins/holders AND the baseplate)
renders through a canonical build123d B-rep layer (`brep/`) with
true-STEP output. There is no OpenSCAD fallback anymore — `models/` is
empty; the original `.scad` sources were retired once each brep port
passed its parity gate (see git history if you need to reference one).
The baseplate port is scope-restricted to the feature set
`config/billconch-50mm-v1.toml` actually uses — see
`brep/gridflock_layout.validate_supported()`. Before any geometry-pipeline
work, read [docs/brep-architecture.md](docs/brep-architecture.md) — its
Constraints section is binding.

---

## Repo Layout

```
keepout-grid/
├── config/                 ← INPUT: one TOML per design. Start here.
├── brep/                   ← canonical build123d sources, one per product
├── modules/                ← OpenSCAD primitives, kept for any FUTURE unported model
├── scripts/                ← generation + slicing + print pipeline (see scripts/README.md)
├── docs/                   ← design & decision records
├── vendor/gridfinity-rebuilt/ ← THE ENGINE (profile source). Pinned. NEVER EDIT.
├── vendor/gridflock/       ← GridFlock layout layer. Pinned. NEVER EDIT. Parsed for constants only.
└── dist/                   ← generated output (gitignored)
```

`vendor/gridflock/gridfinity-rebuilt-openscad` is a **symlink** to
`../gridfinity-rebuilt` — GridFlock's upstream code expects the engine at that
relative path, and the symlink satisfies it without patching any vendored file.
That is GridFlock's private plumbing; our own code never uses that symlink path.

---

## The layers

Geometry is layered, with one dependency rule per layer. Respecting the rule is
what keeps blocks and plates mating.

| Layer | May depend on | Contents |
|---|---|---|
| `vendor/gridfinity-rebuilt/` | — | THE ENGINE. Profile source. Pinned by SHA. Never edited. |
| `vendor/gridflock/` | the engine | GridFlock layout layer. Pinned by SHA. Never edited. Its `.scad` is parsed as TEXT for a couple of layout constants (`brep/gridflock_constants.py`) — never executed. |
| `brep/gridfinity_profile.py`, `brep/gridfinity_baseplate_profile.py` | the engine | Parse profile constants from the engine at build time — see docs/brep-architecture.md's binding rule: never hand-transcribe one. |
| `brep/sweep_rounded.py`, `brep/keepout_base.py`, `brep/baseplate_cutter.py` | the profile parsers | Shared geometry primitives (the wall/corner sweep, the block foot, the baseplate pocket cutter). |
| `brep/<product>.py` | `keepout_base.py` and/or the layout/segment modules | One file per product. `base_block.py`, `bottle_holder.py`, `baseplate.py` (also uses `gridflock_layout.py` + `gridflock_segment.py` for segmentation/chamfer/numbering/magnets). |

**Two vendored dependencies, deliberately separated.** The engine
(`vendor/gridfinity-rebuilt/`) is the profile source and mates everything.
GridFlock (`vendor/gridflock/`) is only the baseplate *layout* reference —
`brep/baseplate.py` ports its layout math directly rather than depending on
it at runtime.

### `brep/keepout_base.py`

The shared primitive every product builds on. Upstream Gridfinity only
takes whole cells; our drawer plate has a 25 mm half-row at the back, so
blocks need sizes like `[3, 1.5]`. This file supplies that and nothing else:

- `CELL` — 50 mm pitch. **Pitch sets spacing only**; the profile is fixed in
  absolute mm by the engine.
- `cell_split(units, partial_first)` — `1.5` → `[1, 0.5]`.
- `base_solid(top_dimensions)` — one true-B-rep Gridfinity foot (via
  `sweep_rounded.py`).
- `keepout_feet(units, …)` — one `base_solid()` per cell, full or partial.
- `keepout_base_block(units, deck, …)` — feet plus a deck. The blank canvas.
- `keepout_block_span(units, pitch)` / `keepout_deck_top(deck)` — use these to
  size product geometry rather than recomputing `units * pitch`.

### `brep/` products

| File | Status |
|---|---|
| `base_block.py` | Working. Blank block; build products on its deck. |
| `bottle_holder.py` | `bottle_pockets = false` (current config value) renders just the base block — printable. `bottle_pockets = true` adds the holder body + pockets, but `bottle_d`/`bottle_count`/`body_height`/`pocket_floor` are still **placeholder values — measure a real bottle before enabling.** |
| `baseplate.py` | Working, scope-restricted (see `gridflock_layout.validate_supported()`). Produces one piece per physical segment, with captive floor-magnet pockets when `[floor_magnets] enabled = true`. |

---

## Workflow

```sh
just generate config/billconch-50mm-v1.toml   # all formats: step, per-segment stl, obj, Bambu-ready 3mf
just meshes   config/billconch-50mm-v1.toml   # stl/3mf/obj only, no step
just generate config/block-3x1.5.toml
just generate config/bottle-holder-3x1.5.toml
```

No OpenSCAD/FreeCAD/`just` recipe setup needed for any shipped config — `uv
run` provisions build123d automatically. OpenSCAD is only needed for
`scripts/parity_check.py`, and only for a config mid-port (both `[meta]
model` and `[meta] brep` set):

```sh
export OPENSCAD="/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"
```

### Adding a product

1. `brep/<name>.py` — `from keepout_base import CELL, keepout_base_block`,
   call it, add your top geometry with build123d. Do **not** depend on
   `vendor/gridflock/` at runtime; that pattern is baseplate-only (parse
   constants from it as text if you truly need one, the way
   `gridflock_constants.py` does — never `include`/execute it, there's
   nothing to execute in Python anyway).
2. `config/<name>.toml` — set `[meta] brep = "brep/<name>.py"`.
3. `just generate config/<name>.toml`.

No engine changes, and no mating risk: if `base_solid()` accepted the
footprint, it fits the plate.

---

## Design Rules

- **Never edit `vendor/`.** Both `vendor/gridfinity-rebuilt/` and
  `vendor/gridflock/` are pinned by SHA and carry the mating geometry. Changing
  either silently breaks fit. (The engine was moved out of GridFlock's folder to
  its own; a symlink keeps GridFlock working without any patch — do not replace
  the symlink with a copy.)
- **Never redefine a profile constant** (`BASE_PROFILE`, `BASE_GAP_MM`,
  `BASE_TOP_RADIUS`, `BASE_PROFILE_HEIGHT`, or the baseplate-pocket
  equivalents) anywhere in `brep/`. Parse them from the engine via
  `gridfinity_profile.py` / `gridfinity_baseplate_profile.py`. A hand
  transcription is a mating bug waiting to happen.
- **The profile does not scale with pitch.** At 50 mm we still use the 42 mm
  profile — 4.65 mm recess, 3.75 mm corner radius, 0.5 mm gap. This is
  deliberate; see [docs/module-architecture.md](docs/module-architecture.md)
  (written for the OpenSCAD-era layout, still accurate on this point).
- **The baseplate port has an explicit, guarded scope boundary.**
  `brep/gridflock_layout.validate_supported()` raises `NotImplementedError`
  for any config that turns on a GridFlock feature outside what's ported
  (magnets here means GridFlock's own native kind — not to be confused
  with `[floor_magnets]`, which brep DOES implement; also
  click latches, puzzle connectors, thumbscrews, vertical screws, stacked
  printing, plate walls, Dynamic filler mode, or a Y-axis needing more than
  one segment). Extending this scope is new work, not a bug fix — see
  docs/brep-architecture.md §5.5.
- **Config tables must be flat**, except `[floor_magnets]` (deliberately
  excluded from the flat parameter set — see `generate.py`'s
  `load_params()` — because its key names collide with GridFlock's own
  `[magnets]` section). `load_params()` flattens one level; a nested
  `[body.foo]` elsewhere reaches `scad_literal` as a dict and raises
  `TypeError`.

---

## Dependencies

| Need | For |
|---|---|
| [`uv`](https://docs.astral.sh/uv) | every script (PEP 723 inline deps) — this is the only hard requirement |
| `just` | the recipes above (optional) |
| OpenSCAD **dev/nightly** build | only `scripts/parity_check.py`, mid-port |
| `paho-mqtt`, `ffmpeg` | `bambu_printer.py` (see scripts/README.md) |
