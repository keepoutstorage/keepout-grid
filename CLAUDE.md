# Keepout Grid — Generator Repo

Parametric OpenSCAD generators for the Billconch drawer system: the baseplate,
and the base blocks / bins / holders that drop into it. Target printer:
**Bambu Lab X1C**.

Print settings live in [PRINT-SETTINGS.md](PRINT-SETTINGS.md).
Attribution and upstream pins live in [CREDITS.md](CREDITS.md).

---

## Repo Layout

```
keepout-grid/
├── config/                 ← INPUT: one TOML per design. Start here.
├── modules/                ← our shared OpenSCAD primitives
├── models/                 ← our products, one file each
├── scripts/                ← generation + slicing + print pipeline (see scripts/README.md)
├── docs/                   ← design & decision records
├── vendor/gridfinity-rebuilt/ ← THE ENGINE (profile source). Pinned. NEVER EDIT.
├── vendor/gridflock/       ← GridFlock baseplate layout layer. Pinned. NEVER EDIT.
└── dist/                   ← generated output (gitignored)
```

`vendor/gridflock/gridfinity-rebuilt-openscad` is a **symlink** to
`../gridfinity-rebuilt` — GridFlock's upstream code expects the engine at that
relative path, and the symlink satisfies it without patching any vendored file.
That is GridFlock's private plumbing; our own code never uses that symlink path.

---

## The three layers

Geometry is layered, with one dependency rule per layer. Respecting the rule is
what keeps blocks and plates mating.

| Layer | May depend on | Contents |
|---|---|---|
| `vendor/gridfinity-rebuilt/` | — | THE ENGINE. Profile source. Pinned by SHA. Never edited. |
| `vendor/gridflock/` | the engine | Baseplate layout layer. Pinned by SHA. Never edited. |
| `modules/` | `vendor/gridfinity-rebuilt/` | Shared primitives. Knows the 50 mm pitch and half-cells. |
| `models/` | `modules/`; **`vendor/gridflock/` only in `baseplate.scad`** | One file per product. Nothing reusable. |

**Two vendored dependencies, deliberately separated.** The engine
(`vendor/gridfinity-rebuilt/`) is the profile source and mates everything.
GridFlock (`vendor/gridflock/`) is only the baseplate *layout* layer, built on
that same engine.

**Only `models/baseplate.scad` may depend on GridFlock.** It is the wrapper that
pulls GridFlock in, hands it the config's parameters, and runs it. Every other
model — and all of `modules/` — depends on the **engine** instead, never on
GridFlock. This is what keeps a block's foot and a plate's pocket drawn from the
same profile, so they mate by construction. Full rationale in
[docs/module-architecture.md](docs/module-architecture.md).

### `modules/keepout_base.scad`

The only real geometry we add. Upstream's `gridfinityBase()` takes whole cells
only; our drawer plate has a 25 mm half-row at the back, so blocks need sizes
like `[3, 1.5]`. This file supplies that and nothing else:

- `CELL` — 50 mm pitch. **Pitch sets spacing only**; the profile is fixed in
  absolute mm by the engine.
- `cell_split(units, partial_first)` — `1.5` → `[1, 0.5]`.
- `keepout_feet(units, …)` — one `base_solid()` per cell, full or partial.
- `keepout_base_block(units, deck, …)` — feet plus a deck. The blank canvas.
- `keepout_block_span(units, pitch)` / `keepout_deck_top(deck)` — use these to
  size product geometry rather than recomputing `units * pitch`.

### `models/`

| File | Status |
|---|---|
| `base_block.scad` | Working. Blank block; build products on its deck. |
| `bottle_holder.scad` | **Placeholder dimensions — not printable.** Demonstrates the pattern. |

---

## Workflow

```sh
# baseplate pipeline (owns GridFlock's puzzle-path setup)
just baseplate                         # all formats
just plates                            # split + bin-pack onto printer plates
just magnets                           # captive floor-magnet pockets (BASEPLATE ONLY)

# any other model (generic renderers; no GridFlock involved)
just meshes config/block-3x1.5.toml    # stl/3mf/obj    (or: just generate … for +step)
uv run scripts/pack_plates.py config/block-3x1.5.toml
```

OpenSCAD is not on `PATH` by default on macOS:

```sh
export OPENSCAD="/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"
```

### Adding a product

1. `models/<name>.scad` — `include <../modules/keepout_base.scad>`, call
   `keepout_base_block(units, deck)`, add your top geometry. Do **not** include
   anything from `vendor/gridflock/`; that is baseplate-only.
2. `config/<name>.toml` — set `[meta] model = "models/<name>.scad"`.
3. `just meshes config/<name>.toml`.

No engine changes, and no mating risk: if `base_solid()` accepted the footprint,
it fits the plate.

---

## Design Rules

- **Never edit `vendor/`.** Both `vendor/gridfinity-rebuilt/` and
  `vendor/gridflock/` are pinned by SHA and carry the mating geometry. Changing
  either silently breaks fit. (The engine was moved out of GridFlock's folder to
  its own; a symlink keeps GridFlock working without any patch — do not replace
  the symlink with a copy.)
- **Respect the dependency direction.** `modules/` and every model except
  `baseplate.scad` may include only from `vendor/gridfinity-rebuilt/`. A
  non-baseplate file that reaches into `vendor/gridflock/` is a layering bug.
- **Never redefine a profile constant** (`BASE_PROFILE`, `BASE_GAP_MM`,
  `BASE_TOP_RADIUS`, `BASE_PROFILE_HEIGHT`) in `modules/` or `models/`. Read
  them from the engine. A second copy is a mating bug waiting to happen.
- **The profile does not scale with pitch.** At 50 mm we still use the 42 mm
  profile — 4.65 mm recess, 3.75 mm corner radius, 0.5 mm gap. This is
  deliberate; see [docs/module-architecture.md](docs/module-architecture.md).
- **`modules/` files contain definitions only.** Models `include` them, so any
  top-level geometry would render inside every product.
- **`use` does not import variables, and does not propagate a file's own
  `include`.** Anything needing engine *constants* must
  `include <../vendor/gridfinity-rebuilt/src/core/standard.scad>` itself, plus
  `use <../vendor/gridfinity-rebuilt/src/helpers/generic-helpers.scad>` for
  `is_valid_2d` etc.
- **`add_floor_magnets.py` is baseplate-only.** It assumes four corner pockets
  per segment, a seam inferred from plate bounds, and a flat plate of uniform
  height. Do not run it on blocks or bins.
- **Config tables must be flat.** `load_params()` flattens one level; a nested
  `[body.foo]` reaches `scad_literal` as a dict and raises `TypeError`.

---

## Dependencies

| Need | For |
|---|---|
| OpenSCAD **dev/nightly** build | all rendering |
| [`uv`](https://docs.astral.sh/uv) | every script (PEP 723 inline deps) |
| `just` | the recipes above (optional) |
| FreeCAD | STEP export only |
| `paho-mqtt`, `ffmpeg` | `bambu_printer.py` (see scripts/README.md) |
