# Billconch baseplate — magnet floor-retention update (v2 plan)

> **Status:** Pipeline built — awaiting a local generation run + coupon validation
> **Last updated:** 2026-07-11
> **Scope:** Replace the between-halves interlock + locking clasp with (a) a plain butt seam
> held laterally by the safe's edge foam, and (b) captive corner magnets on the underside of
> each half that anchor the insert down onto the safe's bare steel floor.
> **Applies to:** `config/billconch-50mm-v1.toml` (50 mm grid, 333.25 × 197.50 mm, 4.65 mm thick,
> 2 X-segments).

---

## 1. Decision summary

The last test fit confirmed the footprint is good and the plate seats snugly. Two things are
being removed and one added:

- **Remove the dovetail / puzzle interface between the two halves.** Lateral location no longer
  needs a mechanical interlock — the plate presses into the foam around the safe's edges, which
  holds the two halves closed against each other. The seam becomes a plain butt joint.
- **Remove the locking clasp.** Over-engineered for how the plate actually seats; it added
  assembly friction for no real benefit now that the fit does the work.
- **Add captive magnets at four corners of each half (8 total), on the underside**, to grab the
  bare carbon-steel floor and hold the insert down hard.

Because the magnets pull against **steel, not against each other**, magnet polarity is
irrelevant — any magnet can go in any pocket in any orientation. That removes the single
biggest source of captive-magnet assembly error.

---

## 2. Hard constraints from the current part

Measured from the generated `dist/billconch-50mm-v1.stl` and the config:

| Constraint | Value | Consequence for magnets |
|---|---|---|
| Total plate thickness | **4.65 mm** | Magnet + skin + cap must live inside 4.65 mm. A ⌀6×2 disc lying flat leaves ~2.6 mm for skin + cap — fine. A disc standing on edge (6 mm) will not fit — all magnets lie **flat, axis vertical**. |
| Back (north) border | 15 mm | Room for a ⌀6 pocket at the two back corners. |
| Front (south) border | **7.5 mm** | Too narrow for a fully-embedded ⌀6 pocket (needs ~8.7 mm). Use ⌀5 here, or inset under the first cell. |
| Side (E/W) borders | 16.626 mm | Ample. |
| Center seam | no flat border | The two inner corners of each half sit on thin cell walls. A ⌀6 pocket does **not** fit at the literal seam corner — this is the "not a ton of room" problem; solved in §4. |
| Corner radius | 4 mm | Magnet center must be inset so the pocket clears the rounded corner. |
| Bottom chamfer | 1.5 mm all edges | Magnet center must be inset so the pocket floor doesn't break through the chamfer on the steel-facing side. |

**Net envelope rule:** a magnet pocket needs its center **≥ ~5.6 mm** in from any outer edge
(1.5 mm chamfer + ~1.0 mm wall + 3.1 mm pocket radius) for a ⌀6 magnet, or **≥ ~5.1 mm** for a
⌀5 magnet.

---

## 3. Magnet selection

Primary pick keeps the project's existing standard (⌀6 × 2 mm, N-grade neodymium — the
Gridfinity-ecosystem default already written into `3D_printing_design_guidelines.md`), with a
smaller variant reserved for the two tight front corners.

| Role | Magnet | Approx. pull to thick steel (direct) | Notes |
|---|---|---|---|
| Standard (6 of 8 positions) | **⌀6 × 2 mm N52** | ~1.6 lb (7 N) each | Matches the project standard; widely stocked. |
| Tight front corners (2 positions) | **⌀5 × 2 mm N52** | ~1.0 lb (4.5 N) each | Fits the 7.5 mm front border without intruding on the first cell. |
| Thinner alternative if cap material is tight | ⌀6 × 1.5 mm N52 | ~1.3 lb (5.7 N) each | Gives an extra 0.5 mm of cap over the magnet. |

Thickness matters more for a magnet that grabs steel directly than for a magnet-to-magnet
joint, so favour **2 mm over 1 mm** here. 1 mm discs (e.g. ⌀6×1) exist and would fit, but the
hold drops off sharply — keep them only as a last resort if the 4-corner geometry can't take
2 mm.

Sourcing note: ⌀6×2 and ⌀5×2 N52 discs are commodity items (JC Magnetics, The Magnet Baron,
etc.). Buy N52; the grade bump over the guideline's "N35+" minimum is cheap and helps once the
captive skin derates the hold (see §7).

---

## 4. Placement — "four corners of each half," made buildable

Each half is ~166 mm (X) × 197.5 mm (Y). Its four corners split into two easy ones and two hard
ones:

**Outer pair (the true plate corners) — easy.** These land in the wide back/side borders.
Place magnet centers **6 mm in from each outer edge** at the two outer corners. Full ⌀6×2 discs
fit here. (The back corners have 15 mm of border; the front-outer corners have only 7.5 mm of
front border — use ⌀5×2 there, center ~5.5 mm from the front edge.)

**Inner pair (the seam corners) — the hard ones.** At the center seam there is no flat border,
only thin cell walls, so a magnet cannot sit at the literal seam corner. Two options, in order
of preference:

1. **Set the inner magnets ~15–20 mm inboard of the seam, under a base-wall intersection**
   (where two cell walls cross and the underside has the most solid material). You still get a
   clean 4-point downforce pattern per half; you just move the two inner points off the fragile
   seam edge onto solid geometry. **Recommended** — no fragile thin-wall pockets, no bridging
   over a void.
2. **Add a small local solid boss at the seam corner.** A ~10 × 10 mm pad, ~2.5 mm tall, grown
   downward from the cell floor near the seam to host the pocket. Works, but it's extra custom
   geometry and must be checked so it doesn't foul a Gridfinity bin foot in that cell.

Either way, honour the intent — four downward anchor points per half, one near each corner —
while keeping every pocket in solid material. A quick top-view sketch of the 8 points should be
signed off before modelling.

---

## 5. Captive pocket geometry + print method

"Cannot come out" is the whole point: when you lift the insert off the steel floor, the steel
tries to strip the magnet out downward. A thin printed skin on the steel side prevents that and
keeps the magnet with the plate.

**Pocket spec (per magnet):**

| Feature | Value | Why |
|---|---|---|
| Pocket diameter | magnet Ø + **0.15 mm** (e.g. 6.15 mm for a ⌀6) | Slip fit; the cap traps it, so no press fit needed. |
| Pocket depth | magnet thickness + **0.10 mm** (e.g. 2.1 mm) | Magnet sits flush under the cap. |
| Bottom skin (steel side) | **0.3–0.4 mm (2 layers @ 0.2 mm)** | Keeps the magnet captive; thin enough to preserve most of the hold. |
| Top cap (bin side) | bridge closed over the pocket, ~1.5–2 mm | Fully encapsulates; hidden magnet. |
| Mouth chamfer | 0.3 mm | Eases insertion during the pause. |

**Print method — pause-and-insert (fully captive):** the plate already prints bottom-face-down
(steel-contact face on the bed). Add a filament pause at the layer where each pocket is fully
walled but not yet capped, drop the magnets in, resume; the printer bridges the cap over them.
Because the pocket floor is only ~0.4 mm above the bed, the magnet sits low and close to the
bed — the ~2 mm of cap bridge is well clear of the nozzle, so there's little risk of the nozzle
plucking the magnet.

**Two warnings worth heeding (from the FDM captive-magnet literature):**

- If your printer bed is steel/magnetic (most textured-PEI-on-spring-steel beds are), a dropped
  ⌀6 N52 will want to snap to the bed. The 0.4 mm printed skin already sits between magnet and
  bed, so it just seats firmly — but insert deliberately and hold each magnet down as it goes in.
- Keep loose magnets away from the printer while it homes/prints; strong neodymium near the
  bed's magnet array can disturb it.

**Fallback if pausing is fussy:** print the pocket open to the top (bin side), drop the magnet
onto the 0.4 mm skin, and cap it with a dab of CA glue or a printed plug. Slightly less clean
but still captive.

---

## 6. Implementation in the toolchain

Two independent changes; do them in this order.

**6a. Drop the interlock — a one-line config change (stock GridFlock).**

```diff
 [connectors_intersection]
-connector_intersection_puzzle = true
+connector_intersection_puzzle = false
 intersection_puzzle_fit = 1
```

`connector_edge_puzzle` is already `false`, and `click`/`thumbscrews`/`vertical_screws` are all
already off, so nothing else needs disabling. Regenerate (`just baseplate` / `just plates`) and
confirm the two segments now separate as plain rectangles with a clean butt face at X = 0.

**6b. Add the corner magnet pockets — BUILT as a post-generation step.**

GridFlock's `magnets = true` places *bin-retention* magnets at *every cell corner* (⌀5.9
pockets under each cell to hold bins down) — not four floor magnets at the plate corners. So
`magnets` stays `false` and the pockets are cut as a post-op on the generated segments. This is
now implemented in the repo:

- `scripts/add_floor_magnets.scad` — parametric captive-pocket cutter. `import()`s a recentred
  segment mesh and `difference()`s the pockets (thin skin below + the plate's own top as cap).
- `scripts/add_floor_magnets.py` — driver. Splits `dist/<name>.stl` into segments (so seam vs.
  outer edges are known from world position), computes the four corner positions per half,
  invokes OpenSCAD, and re-packs `dist/<name>-magnets-plates.3mf`.
- `config` `[floor_magnets]` block — all magnet/pocket/inset parameters (skip-listed in
  `generate.py`, so it never reaches GridFlock).
- `just magnets` — runs the step (depends on `meshes`).

Run order on your machine: `just baseplate` (or `just plates`) → `just magnets`. Requires the
same OpenSCAD dev/nightly build the base generation uses.

The pocket positions were checked against the current mesh: outer corners inset 6 mm, seam-side
corners pulled 12 mm inboard, front (south) corners at 4.5 mm so the ⌀5 pocket stays inside the
7.5 mm border and clears the 1.5 mm chamfer. The OpenSCAD boolean itself was **not** run here
(no OpenSCAD in this environment) — that's the coupon/first-print validation in §9.

---

## 7. Does the hold actually work? (force budget)

- Plate: PETG, ~150–250 g for the pair → **~0.35–0.55 lb** total weight to resist (plus a small
  tug when the user pulls a bin).
- Hold: 8 magnets, derated for the 0.4 mm captive skin and painted-steel surface. Direct pull is
  ~1.6 lb (⌀6×2) / ~1.0 lb (⌀5×2); a 0.4 mm gap typically cuts neodymium-to-steel pull by
  roughly **40–55%**, so budget ~0.6–0.9 lb (⌀6) and ~0.4–0.5 lb (⌀5) each.
- Total realistic downforce ≈ **4–6 lb** against a ≈ 0.5 lb plate → **~8–12× margin.** Comfortable,
  even before counting the foam's edge grip.

If the real floor is painted thick steel and pull feels marginal in testing, the cheapest levers
are: thin the skin to 0.3 mm, step ⌀5 front corners up to ⌀6, or add a 5th center magnet per
half.

---

## 8. Risks & open items

- **Seam coplanarity.** With the interlock gone, nothing mechanically keeps the two halves flush
  at the seam — but both halves are magnetised flat to the same steel floor, so they self-level.
  If a test unit shows a lip at the seam, add a shallow non-locking alignment nub (a 1 mm tab in
  a 1.2 mm slot) — enough to align, not enough to be "heavy-handed."
- **Front-corner room.** 7.5 mm front border is the tightest spot; ⌀5×2 is the plan, but confirm
  the pocket clears the first cell's bin-foot zone in the slicer before committing.
- **Skin-vs-hold tuning.** 0.4 mm skin is the starting point; it trades hold for "captive."
  Validate on a single-corner coupon before printing full plates.
- **Foam lateral hold.** The whole no-interlock premise rests on the edge foam keeping the halves
  closed. Worth an explicit dry-fit check that the seam stays shut when you press a bin in near
  the center.
- **Bin clearance.** Any inner-magnet boss (§4 option 2) must not foul a Gridfinity bin foot —
  check in Fusion/slicer.

---

## 9. Build & validate — step by step

1. **Coupon first.** Print a single ~30 × 30 mm × 4.65 mm tile with one captive pocket (⌀6.15 ×
   2.1, 0.4 mm skin) and the pause-insert workflow. Confirm: magnet seats, cap bridges cleanly,
   magnet is truly captive, and it holds to a steel test plate. Tune skin thickness here.
2. **Config change.** Apply the `connector_intersection_puzzle = false` diff; regenerate; verify
   clean butt seam.
3. **Magnet layout.** Build the OpenSCAD add-on (or Fusion op) with the 8 pocket positions from
   §4; render a top view and sign off the placement.
4. **Print one full pair** with pauses; insert magnets; assemble.
5. **Dry-fit in the actual Billconch safe.** Check: presses into edge foam, seam stays closed,
   plate holds down firmly to the steel floor, lifts out as one piece per half (magnets stay
   captive), and a standard Gridfinity bin still clips.
6. **Lock parameters.** Record final magnet size, skin thickness, and pocket coordinates in
   `docs/measurements.md`; update the "locking" row from "clickgroove/none" to
   "captive floor magnets."

---

## 10. Doc updates to follow

- `docs/measurements.md` — fill the "locking" decision as **captive floor magnets (⌀6×2 / ⌀5×2
  N52)** and log the fit-test result.
- `config/billconch-50mm-v1.toml` — the connector diff in §6a; add a short `[floor_magnets]`
  comment block documenting the post-op layout even though GridFlock doesn't consume it.
- `README.md` / `CLAUDE.md` — note the new `add_floor_magnets` step in the generate workflow if
  the OpenSCAD route is chosen.
