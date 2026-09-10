# B-rep Geometry Architecture — Decision Record & Implementation Directive

**Status:** Phases 1–3 implemented and validated (parity passing for both the
base block and the baseplate); Phase 4 has a scoped backend prototype. See
§5.5 for the baseplate reversal.
**Decided:** 2026-08-19. Baseplate scope reversed 2026-08-25 (§5.5).
**Audience:** any agent or human implementing geometry-pipeline work in this
repo. Read this fully before starting; the Constraints section is binding.

---

## 1. Problem (historical — as of the 2026-08-19 decision)

This repo generated print geometry (STL/3MF/OBJ) from OpenSCAD. OpenSCAD is a
mesh kernel: it cannot produce B-rep solids, and no STEP export was planned
upstream. STEP files came from `scripts/mesh_to_step.py`
(FreeCAD mesh→shape conversion), which produced **tessellated** STEP — every
print facet becomes a planar face. These import into Fusion 360 / FreeCAD but
are unusable for real CAD work: faces cannot be meaningfully selected, joints
cannot be placed, fillets are facet clusters.

*(`mesh_to_step.py`, along with the rest of the OpenSCAD/FreeCAD pipeline
this section describes, was deleted once every shipped design had a brep
port — see §5.5 and §5.6. This section is kept as the historical record of
why build123d was chosen.)*

Requirements driving this decision:

1. **True B-rep STEP** for every product (blocks, bins, holders): real planar
   and fillet faces, selectable and jointable in Fusion 360, FreeCAD, or any
   other CAD package.
2. **One canonical definition** of each part in this repo, in an open format,
   from which everything else (print meshes, STEP, CAD imports, a future web
   configurator) is derived. Definitions must never fork per output format.
3. **Parametric**: parts remain driven by the TOML configs in `config/`.
4. Print geometry must keep mating with GridFlock-printed baseplates
   (0.25 mm/side XY clearance budget — see `docs/module-architecture.md`).

## 2. Decision

**Author product geometry in [build123d](https://build123d.readthedocs.io/)
(Python on the OCCT B-rep kernel — the same kernel as FreeCAD). The Python
source + TOML config are canonical. STEP is the canonical *interchange
artifact*; STL/3MF are print artifacts tessellated from the same solid.**

Alternatives considered and rejected:

- **Neutral geometry spec + per-CAD interpreter scripts** (OpenSCAD / Fusion
  API / FreeCAD API): reinvents STEP, 3× implementation and test cost per
  feature, and the feature vocabulary is capped by the weakest kernel
  (OpenSCAD has no true edge fillets). Fusion has no headless mode, so full
  automation is impossible anyway. The surviving good part of this idea is the
  TOML parameter layer we already have: parameters are declarative and
  canonical; geometry *code* is what gets executed.
- **OpenSCAD as sole source + conversion to STEP**: dead end. Mesh→STEP is
  tessellated (current state). FreeCAD's `.csg` importer can rebuild simple
  CSG as B-rep but falls back to triangulated meshes for `hull()`/
  `minkowski()` (GridFlock's baseplate uses `hull()`) and for polyhedron-based
  sweeps (which is how the engine's rounded profiles render).

Why build123d over CadQuery (which `../design/` already uses): same OCCT
kernel, but build123d is the actively developed refactor with far stronger
face/edge selectors — which matters for filleted gridfinity-style profiles.
The two interoperate at the OCP/OCCT shape level; `../design/` stays on
CadQuery, no migration required.

## 3. Canonical layers (target state)

| Layer | Role | Format |
|---|---|---|
| `config/*.toml` | Canonical **parameters** per design | TOML |
| `brep/*.py` | Canonical **geometry recipes** for products | build123d Python |
| `dist/*.step` | Canonical **interchange artifact** (true B-rep, named solids) | STEP AP214 |
| `dist/*.{stl,3mf,obj}` | Print artifacts, tessellated from the same solid | mesh |
| `models/*.scad` + `vendor/` | Engine-derived geometry; kept as the OpenSCAD parity reference and mesh fallback for every ported design | OpenSCAD |

**Baseplate scope note (see §5.5 for the full record):** the baseplate WAS
explicitly excluded from the B-rep port over concern that GridFlock's
`hull()`-based puzzle-path connectors are hard to B-rep. That exclusion is
reversed as of 2026-08-25 — but only for the feature subset the production
config (`config/billconch-50mm-v1.toml`) actually uses, which turns out not
to touch the hard case at all (puzzle connectors are off in that config).
`brep/baseplate.py` ports that subset; anything outside it (puzzle
connectors, click latches, GridFlock-native magnets, thumbscrews, vertical
screws, stacked printing, plate walls) is explicitly unimplemented and
raises rather than silently building wrong geometry — see
`brep/gridflock_layout.validate_supported()`.

## 4. Target repo layout (additions only)

```
keepout-grid/
├── brep/                       ← canonical build123d sources
│   ├── gridfinity_profile.py          ← parses the block-foot profile from the vendored engine
│   ├── gridfinity_baseplate_profile.py ← parses the baseplate-pocket profile from the vendored engine
│   ├── gridflock_constants.py          ← parses GridFlock's own hardcoded layout literals
│   ├── sweep_rounded.py                ← shared wall+corner sweep (engine's sweep_rounded(), ported)
│   ├── keepout_base.py                 ← profile + feet + deck (port of modules/keepout_base.scad)
│   │                                     (base_block.py, the blank-block port that seeded this
│   │                                      layer, was retired once real products existed)
│   ├── baseplate_cutter.py             ← baseplate pocket cutter (port of gridfinity-baseplate.scad)
│   ├── gridflock_layout.py             ← GridFlock segmentation/filler/padding math (scope-restricted)
│   ├── gridflock_segment.py            ← per-segment geometry (rounded/square corners, chamfer, numbering)
│   ├── baseplate.py                    ← port of models/baseplate.scad -> vendor/gridflock/gridflock.scad
│   └── <product>.py                    ← one per product, mirrors models/
├── integrations/               ← thin per-CAD adapters (no geometry logic!)
│   ├── freecad_load.py         ← runs brep source inside FreeCAD, pushes Part::Feature
│   └── fusion/                 ← Fusion 360 add-in script: Import / Update commands
├── webconfig/                  ← Phase 4 backend prototype (see §5.4 -- not a finished configurator)
│   └── app.py                  ← FastAPI: config+params -> cached gltf/stl/3mf/step
├── scripts/
│   ├── generate.py             ← routes STEP/STL/OBJ/3MF via brep (unconditionally for STEP/3MF)
│   └── bambu_3mf.py            ← Bambu-Studio 3MF writer: one plate per piece or all on one, no packing (§5.6)
│   (parity_check.py removed §5.7 -- recreate something like it for the next port)
└── docs/
    └── brep-architecture.md    ← this file
```

## 5. Implementation phases

Work top to bottom. Each phase has acceptance criteria; do not start the next
phase until they pass. Phase 1 carries all the technical risk — if the parity
gate cannot be made to pass, stop and report rather than loosening it.

### Phase 1 — Profile port + parity gate (the risky part, do first)

1. Create `brep/keepout_base.py`, a build123d equivalent of
   `modules/keepout_base.scad`: 50 mm `CELL` pitch, `cell_split` semantics
   (units like `1.5` → full + half cells), per-cell feet swept from the engine
   profile, deck on top. API should mirror the .scad module's names
   (`keepout_feet`, `keepout_base_block`, `keepout_block_span`,
   `keepout_deck_top`) so ports of `models/*.scad` read 1:1.
2. **The profile numbers come from the engine, not from any doc.** Parse or
   transcribe `BASE_PROFILE`, `BASE_TOP_RADIUS`, `BASE_GAP_MM`,
   `BASE_PROFILE_HEIGHT`, `BASE_BOTTOM_RADIUS` from
   `vendor/gridfinity-rebuilt/src/core/standard.scad` (pinned by SHA).
   Prefer parsing them at build time so a vendor bump can't silently desync;
   if transcribing instead, add a unit test that re-reads `standard.scad` and
   asserts the transcribed values match. Do NOT use
   `docs/gridfinity-spec-generalized.md` — it is marked HISTORICAL and its
   numbers are wrong for this project. Note: the profile is fixed in absolute
   mm; pitch sets spacing only (see `docs/module-architecture.md`).
3. Build the foot as a B-rep sweep: profile polyline swept around the
   rounded-square foot path (corner radius `BASE_TOP_RADIUS`, shrinking with
   profile depth to `BASE_BOTTOM_RADIUS`). The engine achieves this with
   `sweep_rounded`; the build123d version will have true fillet faces.
4. Write `scripts/parity_check.py`: renders the same config through both
   pipelines (OpenSCAD → STL and brep → STL), then compares meshes with
   `trimesh` (PEP 723 inline deps, run via `uv run`). Metric: two-sided
   Hausdorff distance on the foot region, plus volume delta.
   **Pass threshold: max deviation < 0.05 mm** (vs. the 0.25 mm/side
   clearance budget). Add a `just parity` recipe.

**Acceptance:** `just parity config/block-3x1.5.toml` passes; the brep STEP of
a 3×1.5 block opens in FreeCAD with countable, named faces (fillets are single
faces, not facet strips).

### Phase 2 — Pipeline integration

1. Add optional `[meta] brep = "brep/<name>.py"` to configs. `generate.py`:
   when present, produce STEP (and, behind a flag, the print meshes) via the
   brep source; `mesh_to_step.py` remains the fallback for configs without a
   brep source (i.e. the baseplate). Reuse the existing param-flattening —
   brep sources take the same flat parameter dict the .scad `-D` flags get.
2. STEP conventions: exactly ONE STEP per design -- the part itself, or
   for a multi-piece design a compound of the named pieces (OCCT writes
   AP214 names+colors; Fusion and FreeCAD import one body per solid from
   the one file). Likewise one STL / OBJ / 3MF per design: `dist/` holds
   one output set per config, `<design_name>.{step,stl,obj,3mf}`, nothing
   else. Per-piece meshes only exist as temp inputs to the 3MF writer.
3. `BUILD_MANIFEST.txt` must record which pipeline (brep vs. mesh-convert)
   produced each output, alongside the existing SHAs.
4. Port `models/base_block.scad` → `brep/base_block.py` as the first product.

**Acceptance:** `just generate config/block-3x1.5.toml` emits brep-derived
STEP + meshes with a correct manifest; baseplate pipeline (`just baseplate`,
`just plates`, `just magnets`) is completely untouched.

### Phase 3 — CAD integrations (thin adapters only)

Integrations must contain **zero geometry logic** — they load or import what
the canonical pipeline produced. Any geometry decision belongs in `brep/`.

- **FreeCAD** (a) STEP import needs no code — document it. (b)
  `integrations/freecad_load.py`: runs inside FreeCAD's Python (which can pip
  install build123d), executes a brep source with params from a chosen TOML,
  and pushes the resulting shape into the active document as a
  `Part::Feature`. Gives parametric regeneration natively in FreeCAD.
- **Fusion 360**: `integrations/fusion/` add-in script (adsk Python API, runs
  in-GUI — Fusion has no headless mode) with two commands: **Import** (pull a
  named STEP from `dist/` into the active design, one body per solid) and
  **Update** (re-import and replace bodies after regeneration). Do NOT build
  a native Fusion feature-tree generator; that is the rejected
  per-CAD-interpreter architecture.
- **OpenSCAD**: no adapter needed; it remains the baseplate authority and can
  be retired per-model as ports prove parity.

**Acceptance:** documented round trip — edit a TOML value, `just generate`,
Update in Fusion, place a joint on a foot fillet face.

### Phase 4 — Web configurator (future; direction, not tasked)

Server-side Python service importing the same `brep/` modules: browser posts
parameter values → service rebuilds the solid → returns glTF for three.js
preview + STL/3MF/STEP downloads from the same solid. Cache by param hash,
debounce input. A later fully client-side option exists via
[OCP.wasm](https://github.com/Yeicor/OCP.wasm) (build123d in the browser via
Pyodide) using the identical sources. Do not introduce replicad or any JS
geometry rewrite — one geometry implementation, ever. The baseplate, if ever
configurable on the web, previews via openscad-wasm (mesh-only).

### 5.5 Baseplate port (reverses the original exclusion)

**Decided 2026-08-25.** The original exclusion (§3, historical) worried
about GridFlock's `hull()`-based puzzle-connector paths — genuinely hard to
B-rep. But `config/billconch-50mm-v1.toml`, the only baseplate config this
repo actually ships, has both puzzle-connector types off
(`connector_intersection_puzzle = false`, `connector_edge_puzzle = false`),
along with click latches, GridFlock-native magnets, thumbscrews, vertical
screws, stacked printing, and plate walls. None of that hard geometry is
live in production. What IS live: a bed-constrained X-axis segmentation
(this drawer splits into 2 physical pieces), a half-cell Y filler row,
rounded vs. square segment corners (square on the interior seam between
segments), per-cell Gridfinity pockets, bottom-edge chamfers, and engraved
segment numbers — all tractable, and now ported.

**Scope is deliberately restricted to that active subset.**
`brep/gridflock_layout.validate_supported(params)` is called before any
geometry is built and raises `NotImplementedError` naming the first
parameter outside that subset (checked against GridFlock's own declared
default when a config omits the key, not silently assumed safe). This is
binding the same way the profile-parsing rule is: a config that turns on
magnets, click latches, puzzle connectors, thumbscrews, vertical screws,
stacked printing, or plate walls gets a loud error, not silently wrong
geometry. Extending this scope (e.g. to support a second baseplate config
that needs one of these features) is new work, not a bug fix.

**Segmentation note:** GridFlock's Y axis always runs through
`plan_axis_staggered()` (to avoid 4-way corner intersections between
segments when an axis needs multiple pieces). This port implements only the
single-segment case that function degenerates to when an axis fits one
bed-sized segment (`plan_axis_single_or_raise`) — true for this drawer's Y
axis, traced and confirmed against the source. The X axis's general
`plan_axis_ideal` (any number of segments) IS fully ported. A config whose
Y axis would need to split raises rather than guessing at the staggering
logic.

**Numbering is excluded from the parity gate**, not from normal output.
OpenSCAD's and OCCT's font/glyph backends don't produce matching geometry
for the same nominal font name, so `scripts/parity_check.py` forces
`numbering=false` in BOTH pipelines for the comparison render only (see
that script's docstring); numbering renders normally otherwise. Verify it
visually, not by mesh diff.

**Acceptance (met):** `just parity config/billconch-50mm-v1.toml
--profile-height 4.65` passes (0.012 mm max deviation, vs. the 0.05 mm
threshold). `just generate config/billconch-50mm-v1.toml` emits one STEP
holding both physical segments as named solids, all true B-rep (planar/conical/
cylindrical faces for the plate/pockets/chamfers; extrusion-surface faces
for the engraved numbers — expected there, unlike the all-analytic block
port). The default mesh output (STL/3MF/OBJ, still OpenSCAD-driven) is
byte-identical to the pre-port baseplate, so `add_floor_magnets.py` and
`pack_plates.py` are provably unaffected.

**Floor-magnet pockets are now cut directly in `brep/baseplate.py`**, driven
by the same `[floor_magnets]` config block `add_floor_magnets.py` already
read (`gridflock_segment.floor_magnet_pockets()`, a direct port of
`add_floor_magnets.scad`'s `pocket()` -- plain cylinder cuts, sealed-captive
or open-mouth-chamfered per `sealed`). Corner placement
(`floor_magnet_centers()`) is a port of `add_floor_magnets.py`'s
`corner_points()`, but reads seam-vs-outer directly off
`SegmentPlan.connector` instead of inferring it from mesh bounds against a
tolerance -- the brep layout already knows this exactly. `floor_magnets` is
deliberately excluded from the flat OpenSCAD `-D` param dict (its key names
collide with GridFlock's own native `[magnets]` section --
`scripts/generate.py`'s `load_params()` has always skipped it for this
reason) and is instead passed to brep sources as a separate nested dict,
injected only for the brep call sites in `generate.py`'s `main()`; OpenSCAD
never sees it and `scripts/parity_check.py` never injects it either, so
magnet pockets are correctly excluded from the parity comparison (the
OpenSCAD reference `models/baseplate.scad` never had them baked in --
`add_floor_magnets.py` was always a separate post-process). Validated: pocket
volume removed matches the expected cylinder volume to 4 significant
figures, and STEP face counts increase by exactly 4 cylindrical + 8 planar
faces per segment (one blind cylindrical cavity each).

**`add_floor_magnets.py`'s pocket-cutting is now superseded** by this for
any config with `[meta] brep` set -- pockets come out of `just generate`
directly, no post-process needed. Its OTHER job (packing segments onto
print-bed-sized plates and baking the filament-insertion pause into a Bambu
3MF) is addressed separately -- see §5.6, which retires the script
entirely in favor of a simpler, packing-free replacement.

### 5.6 Old pipeline removed (`mesh_to_step.py`, `add_floor_magnets.py`, `models/*.scad`)

**Decided 2026-08-27.** Once every shipped design had a brep port (§5.1-5.5),
the OpenSCAD/FreeCAD tooling they'd been ported FROM was deleted outright,
not kept as a fallback:

- **`scripts/mesh_to_step.py`** (FreeCAD mesh→STEP) -- deleted.
  `scripts/generate.py`'s STEP export is now unconditionally brep-driven;
  a config with no `[meta] brep` gets a clear error instead of a
  tessellated-STEP fallback. There is no more FreeCAD dependency anywhere
  in this repo.
- **`scripts/add_floor_magnets.py` + `.scad`** -- deleted. Its pocket-cutting
  half was already superseded by §5.5's inline magnet pockets; its OTHER
  job (packing GridFlock's single combined mesh into separate segments,
  bin-packing them onto plates, baking the print pause into a Bambu 3MF)
  is replaced by **`scripts/bambu_3mf.py`**, extracted from
  `pack_plates.py`'s proven 3MF-writing code (same XML format, so it still
  "meets Bambu Lab's standards" identically) minus the bin-packing: brep
  already emits separate, correctly-shaped, correctly-positioned pieces
  directly (`export_brep_stl` in `generate.py`), so there is nothing left
  to split or arrange -- every piece just gets centered on its own plate
  (`bambu_3mf.one_per_plate()`). `scripts/generate.py` calls this
  automatically whenever `3mf` is requested and `[meta] brep` is set,
  computing `pause_z = skin + magnet_thickness + depth_clearance` from
  `[floor_magnets]` when it's enabled. One `just generate` call now
  produces STEP, per-piece STL, and a pause-baked, plate-ready 3MF in one
  step -- no separate packing or magnet post-process command.
- **`models/base_block.scad`, `models/baseplate.scad`,
  `models/bottle_holder.scad`** -- deleted; each had a validated brep
  equivalent. `models/` is now empty (kept as a directory for any future
  design that starts OpenSCAD-only, same as before).
- **`pack_plates.py` itself is NOT deleted** -- it has a second, independent
  use (`make_test_coupon.py`'s workflow: wrapping an arbitrary single
  test-coupon STL into a Bambu project) unrelated to the baseplate or
  GridFlock. Its baseplate-segment-splitting path (`split_segments`) is
  simply unused now that nothing calls it.
- `scripts/parity_check.py` itself was removed shortly after this phase --
  see §5.7.

### 5.7 `parity_check.py` removed

**Decided 2026-08-27.** With every shipped config brep-only (§5.6),
`scripts/parity_check.py` had nothing left to compare against -- it
requires both `[meta] model` and `[meta] brep`, and no config sets `model`
anymore. Rather than leave a permanently-dormant script in the repo, it was
deleted, along with the `parity`/`parity-baseplate` `justfile` recipes and
the OpenSCAD prerequisite everywhere it was the only reason to install
OpenSCAD (README.md, scripts/README.md, CLAUDE.md).

**This does not weaken the parity requirement itself** -- §6's binding
constraint ("no port ships without clearing a tight quantitative bar
against its original") still applies to any FUTURE port. It just means the
concrete tool needs recreating when that day comes: same idea as
`parity_check.py` (render both pipelines, two-sided Hausdorff distance on
the mating region via `trimesh`, 0.05mm threshold, exclude anything
font-rendering-dependent like engraved numbers from the comparison) --
`git log` / this repo's history has the original implementation to start
from rather than reinventing it.

The historical validation numbers earlier in this document (Phase 1's
0.0027mm, §5.5's 0.012mm, etc.) are unaffected -- they're a record of what
was measured at the time, not a claim that the tool still exists to
re-measure them today.

## 6. Binding constraints

- **Never edit `vendor/`** (repo-wide rule; see `CLAUDE.md`).
- **The engine is the only source of profile truth.** No profile constant may
  be redefined by hand in `brep/` without the desync test of Phase 1 step 2.
- **The parity gate is not tunable.** If brep output deviates > 0.05 mm from
  the OpenSCAD reference on mating surfaces, the port is wrong — fix the
  geometry, don't raise the threshold. (The concrete tool,
  `scripts/parity_check.py`, was removed once every shipped design was
  brep-only — §5.7 — but this constraint still binds the next port; recreate
  it rather than skip validation.)
- **One geometry implementation per part.** A part lives in `models/` (.scad)
  or `brep/` (.py), never both — except during a port, where the .scad stays
  until parity passes, then is deleted or marked reference-only.
- **Integrations are dumb.** No dimensions, no offsets, no tolerances in
  `integrations/`.
- **The baseplate port's scope boundary is not tunable either.** Every
  parameter outside what `brep/gridflock_layout.validate_supported()`
  checks for must raise `NotImplementedError`, never silently build wrong
  geometry (§5.5). `add_floor_magnets.py` is gone entirely (§5.6);
  `pack_plates.py` remains, unmodified, only for `make_test_coupon.py`'s
  unrelated single-STL-to-project workflow — never reintroduce a
  baseplate-specific dependency on it.

## 7. Known risks

| Risk | Mitigation |
|---|---|
| Profile port subtly wrong → blocks don't mate | Parity gate (Phase 1.4) before anything ships; threshold 5× tighter than clearance budget |
| Vendor SHA bump changes profile silently | Build-time parse or desync unit test against `standard.scad` |
| build123d API churn (pre-1.0) | Pin the version in PEP 723 headers; upgrades are deliberate |
| FreeCAD's bundled Python can't install build123d | Fallback documented: STEP import path loses nothing but in-FreeCAD parametric regen |
| A future config enables a guarded-off baseplate feature (magnets, puzzle connectors, ...) | `validate_supported()` raises immediately, naming the parameter, instead of building wrong geometry (§5.5) |

## 8. Related documents

- `CLAUDE.md` — repo layout, the three layers, dependency rules
- `docs/module-architecture.md` — why the profile is fixed in absolute mm
- `docs/gridfinity-spec-generalized.md` — **HISTORICAL, numbers wrong for this
  project**; do not implement from it
- `../design/CLAUDE.md` — the CadQuery pipeline this architecture generalizes
