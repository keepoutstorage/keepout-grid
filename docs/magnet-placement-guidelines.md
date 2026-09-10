# Magnet Hole Placement Guidelines

**Status:** binding for any new captive-magnet feature in this repo.
**Audience:** anyone adding or reviewing magnet-pocket geometry — the
baseplate's own `[floor_magnets]` and any base-block product's
`[corner_magnets]` (`brep/keepout_base.py`'s `corner_magnet_pockets()`).

---

## The rule

**A corner magnet sits `inset` mm in from *both* outer edges that meet at
that corner — never centered in whatever region it happens to occupy.**
One magnet per corner, placed diagonally near the true geometric corner
point, offset inward by the same standard distance on each axis.

**Standard `inset`: 6.0 mm**, for this project's standard ⌀5 mm N52 magnet
(`magnet_diameter = 5.0`, `diameter_clearance = 0.09` → 5.09 mm pocket,
2.545 mm radius). This is not an arbitrary number — see the derivation
below — and it is not new: it is the same value the baseplate's own
`inset_north`/`inset_east`/`inset_west` (`config/billconch-50mm-v1.toml`
`[floor_magnets]`, `docs/magnet-floor-retention-plan.md`) already used.
This document formalizes that precedent into a rule any product can reuse,
rather than a value only the baseplate happened to land on.

## Why (the bug this fixes)

On 2026-09-05, `corner_magnet_pockets()`'s first version placed each
magnet at the **center of its corner foot** — for a 50 mm cell, roughly
25 mm from the nearest edge. That compiles, prints, and looks fine in an
isometric render; it is also useless as a *corner* magnet, and a slicer
screenshot of the actual print made the mistake obvious immediately (the
holes visually center on each foot, nowhere near the block's actual outer
corners). The bug wasn't a wrong magnet size or a broken pocket — it was
never having a stated rule for *where relative to the part's edges* a
corner magnet belongs. This document is that rule.

## Deriving the standard inset

```
inset = pocket_radius + wall_margin
```

- `pocket_radius` = (`magnet_diameter` + `diameter_clearance`) / 2. For the
  project standard: (5.0 + 0.09) / 2 = 2.545 mm.
- `wall_margin` = minimum solid wall left between the pocket and the
  part's outer surface. **3.5 mm is the standard default** — the margin
  the baseplate's own north/east/west insets already imply
  (`inset_north = 6.0`, radius 2.5 → margin 3.5). Tighten toward a
  **2.0 mm minimum** only when the available border is genuinely narrow
  (the baseplate's front/south border is 7.5 mm wide, hence its tighter
  `inset_south = 4.5`, margin 2.0) — 2.0 mm is the floor, not a target.

  2.545 + 3.5 = 6.045 → **round to 6.0 mm.** The formula and the
  baseplate's pre-existing value agree, which is why 6.0 mm is the
  standard rather than a fresh guess.

## The formula is a starting point, not the safety gate

A corner is where two tapering profile walls close in from *two*
directions at once (see `base_solid()` / `sweep_rounded.py`'s corner
radius, which shrinks from `BASE_TOP_RADIUS` at the top to
`BASE_BOTTOM_RADIUS` near the bottom). The straight-wall margin the
formula above assumes is measured against a flat wall; a true corner has
less material available at the same nominal inset. Verified empirically
against this project's smallest corner foot (the half-Y cell, 49.5 × 24.5
mm): the pocket at the standard ⌀5 mm spec first breaks through the wall
somewhere between `inset = 5.0` mm (leaks) and `inset = 5.1` mm (clean) —
6.0 mm carries just under 1 mm of real buffer over that measured minimum,
not merely over the formula's nominal estimate.

**Therefore: every implementation must verify placement with a real
boolean containment check** (`pocket_cutter - part_solid` must be empty),
never trust the formula in isolation. `corner_magnet_pockets()` in
`brep/keepout_base.py` is the reference implementation — it raises,
naming the offending corner, rather than silently emitting a pocket that
breaks through. If you change `inset`, `magnet_diameter`, or a part's
smallest corner dimension, re-run generation and let that check do its
job; do not hand-wave the geometry from the formula alone.

## Applying this to a new product

1. Reuse `brep/keepout_base.py`'s `corner_magnet_pockets()` — do not
   re-derive corner math per product (see `keepout_corner_feet()`, which
   hands back each corner's own outer corner point and inward direction
   precisely so the inset offset is `corner + inward * inset`, not a
   guess relative to the foot's center).
2. Give the product's config a `[corner_magnets]` (or, for a baseplate-style
   design, `[floor_magnets]`) section with `inset = 6.0` unless a
   genuinely narrow border forces it lower (document the reason if so,
   the way the baseplate's own config comments document `inset_south`).
3. Regenerate and confirm the containment check passes. Then look — render
   a bottom/top view (`scripts/step_import.py render`) and confirm the
   pocket is visibly near the corner, not centered in a tile. A render you
   didn't look at is not a verification.

## Related documents

- `docs/magnet-floor-retention-plan.md` — the baseplate's own magnet
  design (why captive/sealed, the print-pause mechanism, its
  per-border insets). This document generalizes its inset convention;
  it does not replace it.
- `CLAUDE.md` — repo layout and the `brep/keepout_base.py` primitive
  layer this rule applies to.
