# Module architecture — why the generators are layered this way

Decision record for the `vendor/` → `modules/` → `models/` structure, and for
the single most surprising thing about this project's geometry: **at a 50 mm
grid we still use the 42 mm Gridfinity profile.**

Read this before changing anything that touches base or baseplate geometry.

---

## Lineage

Gridfinity has two independent OpenSCAD reimplementations. They share only Zack
Freedman's specification — **neither is built on the other**, and their
constants differ.

```
Zack Freedman — Gridfinity (2022, Fusion 360)
│  the specification; CC BY 4.0
│
├── vector76/gridfinity_openscad
│   └── ostat/gridfinity_extended_openscad     ← NOT used here
│
└── kennetek/gridfinity-rebuilt-openscad       ← THE ENGINE
    └── yawkat/GridFlock                       ← baseplate layout layer
```

Our chain is **GridFlock → Gridfinity Rebuilt → the spec**. Both upstreams are
vendored and pinned (`vendor/.gridflock-sha`, `vendor/.gridfinity-rebuilt-sha`);
see [CREDITS.md](../CREDITS.md).

`gridfinity_extended_openscad` is a different lineage with different section
heights. Do not mix parts from it with parts from this repo.

---

## GridFlock is a layer, not the engine

It is easy to assume GridFlock is the thing to extend, since it produces the
baseplate. It isn't. `gridflock.scad:1` reads:

```openscad
include <gridfinity-rebuilt-openscad/src/core/gridfinity-baseplate.scad>
```

GridFlock supplies **layout** — cell pitch, fillers, segmentation, per-edge
padding, connectors, magnets — and delegates the actual pocket geometry to
Rebuilt's `baseplate_cutter()`. So the engine is Rebuilt, and GridFlock is one
consumer of it. Our models are another, sitting beside GridFlock rather than
underneath it.

---

## How this is wired in the repo

The two upstreams are vendored as **separate** dependencies so the folder layout
matches the dependency graph:

```
vendor/
├── gridfinity-rebuilt/     ← THE ENGINE. modules/ and all non-baseplate models depend on this.
└── gridflock/              ← layout layer. ONLY models/baseplate.scad depends on this.
    └── gridfinity-rebuilt-openscad → ../gridfinity-rebuilt   (symlink)
```

GridFlock's upstream source hard-codes `include <gridfinity-rebuilt-openscad/…>`
relative to itself. Rather than patch those vendored files (there are three, and
they would need re-patching on every re-pin), a symlink points that expected
path at the sibling engine. The symlink is GridFlock's private plumbing; our own
code never references it.

The dependency graph is therefore, literally, what the folders say:

```
models/baseplate.scad ──> vendor/gridflock/ ──┐
                                               ├──> vendor/gridfinity-rebuilt/  (engine)
modules/keepout_base.scad ─────────────────────┘        ▲
models/base_block.scad ─────> modules/ ─────────────────┘
```

`models/baseplate.scad` is a **one-line wrapper** — `include <../vendor/gridflock/gridflock.scad>`
— and is the sole file in the project that names GridFlock. Every GridFlock
parameter arrives as a `-D` flag from the config (`scripts/generate.py` is fully
model-agnostic; it neither knows nor cares that the baseplate is GridFlock). The
GridFlock-specific puzzle-path extraction is owned by the baseplate pipeline in
the `justfile` (`gridflock-setup`), not by the generator.

A CI-able invariant falls out of this: **no file under `modules/` or `models/`,
except `baseplate.scad`, may include anything from `vendor/gridflock/`.** One
grep enforces the whole architecture.

---

## The profile does not scale with pitch

This is the load-bearing fact. Rebuilt defines **both halves of the mating
pair**, in absolute millimetres:

| | Constant | File | Sections | Total |
|---|---|---|---|---|
| Block foot | `BASE_PROFILE` | `src/core/standard.scad:174` | 0.8 / 1.8 / 2.15 | **4.75 mm** |
| Plate recess | `_BASEPLATE_PROFILE` | `src/core/gridfinity-baseplate.scad:38` | 0.7 / 1.8 / 2.15 | **4.65 mm** |

The 0.1 mm difference is intentional: the foot's larger bottom chamfer keeps it
from bottoming out on the recess's lower chamfer, so it seats on the vertical
middle section. That matches the v5 reference.

Every other mating dimension is likewise fixed:

- `BASE_GAP_MM` = 0.5 mm (`standard.scad:205`) — and its comment insists it stay
  constant *"even at half/quarter grid sizes. Otherwise, they won't fit in
  normal grids."*
- `BASE_TOP_RADIUS` = 3.75 mm (`standard.scad:190`)
- `BASEPLATE_OUTER_DIAMETER` = 8 mm (`gridfinity-baseplate.scad:31`)

Setting `BASEPLATE_DIMENSIONS = [50, 50]` therefore changes **cell spacing only**.
Pockets stay 4.65 mm deep with a 3.75 mm corner radius; they just sit 50 mm
apart. Our printed plate confirms it — `config/billconch-50mm-v1.toml` locks
`plate_height = 4.65` from a physical measurement.

**Consequence:** anything built from Rebuilt's `base_solid()` mates with our
plate at any pitch, with no constant to keep in sync. Mating stops being
something to verify and becomes something that cannot be wrong. That is the
entire reason for the layering.

### The road not taken

An earlier generalisation of the spec (see
[gridfinity-spec-generalized.md](gridfinity-spec-generalized.md)) derived every
dimension as a ratio of pitch **P**, so a 50 mm system would scale the profile
too. A set of Fusion 360 scripts was written against it.

That produces a genuinely different system. At P = 50:

| | This repo (unscaled) | Scaled-profile |
|---|---|---|
| Foot height | 4.75 mm | 5.655 mm |
| Corner radius | 3.75 mm | 4.46 mm |

A scaled-profile block is **1.0 mm too tall and 0.71 mm too fat in the corners**
to seat in our plate. Both systems are internally consistent; they are simply
incompatible. The printed, drawer-fitted baseplate settled the choice.

---

## What we actually add

Almost nothing, deliberately. Rebuilt's `gridfinityBase()` already handles whole
cells. The only gap is **fractional** cells, needed because the drawer plate has
a 25 mm half-row at the back (`config/billconch-50mm-v1.toml`, `[filler]`).

`base_solid(top_dimensions)` (`src/core/base.scad:233`) already accepts arbitrary
foot sizes — its sole constraint is `min(top_dimensions) > 2 * BASE_TOP_RADIUS`,
i.e. **> 7.5 mm**. A half-cell foot at 50 mm pitch is 24.5 mm, so there is large
margin; quarter-cells would also work.

So `modules/keepout_base.scad` only has to place the right feet in the right
places, and let the engine draw them.

The deck in `keepout_base_block()` mirrors upstream's `_base_bridge_solid()`
(`base.scad:169`) — same `translate` / `linear_extrude` / `rounded_square`
idiom — because it does the same job: tying the separated feet into one body.
Upstream uses `BASE_BRIDGE_HEIGHT` (2.25 mm); ours is a free parameter.

### Verified output

A `[3, 1.5]` block sectioned at z = 2 mm (inside the foot profile) gives six
feet in 3×2, X widths all 45.200 mm, Y depths **45.200** and **20.200** — a
difference of exactly 25.0 mm, one half cell. At z = 5.5 mm (in the deck) it is
a single 149.500 × 74.500 loop. Overall bounds 149.5 × 74.5 × 5.95 mm, watertight,
one body.

---

## Known wrinkles

- **Fractional `base_solid()` is off the beaten path.** Its docstring warns
  *"Only set if deviating from the standard!"* The margin is large and output is
  manifold, but upstream tests do not cover half-cell feet. **A physical fit
  test in the real baseplate is the only true validation.**
- **Cosmetic scallop at interior seams.** Every foot gets a full 3.75 mm corner
  radius on all four corners, including where a half-foot abuts a full one.
  Functionally irrelevant — the plate's recesses share the feature — but visible.
- **`dist/BUILD_MANIFEST.txt` is per-run, not per-design.** Generating a block
  overwrites the baseplate's manifest. Re-run the design you care about before
  relying on it.
- **3MF export is not reproducible.** Two consecutive renders of the same input
  produce different bytes (and different file sizes) — OpenSCAD embeds a
  timestamp/UUID. **Use STL or OBJ for any regression check;** the manifest's 3MF
  SHA-256 will never match on a re-run, and that is not a signal of change.
