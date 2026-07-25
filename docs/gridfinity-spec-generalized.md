> # ⚠️ STATUS: HISTORICAL — DOES NOT DESCRIBE THIS PROJECT
>
> Vendored from `~/Documents/gridfinity-generator/GRIDFINITY_SPEC_GENERALIZED.md`,
> where it was untracked in a clone of a third-party repo. Preserved here because
> it is the only copy and because the Fusion 360 base block / baseplate / bin
> scripts were written against it.
>
> **Its central claim — that geometry scales with pitch P — is not what this
> project builds.** Our engine (Gridfinity Rebuilt) fixes the *entire* profile in
> absolute millimetres and scales only cell spacing. At P = 50 the two approaches
> diverge enough that parts do not mate:
>
> | | This project | This document |
> |---|---|---|
> | Foot height | 4.75 mm | 5.655 mm |
> | Corner radius | 3.75 mm | 4.46 mm |
>
> A block built to this document is **1.0 mm too tall and 0.71 mm too fat in the
> corners** for our baseplate.
>
> **What this document gets right, and what is worth keeping:** the distinction
> between *proportional geometry* and *fixed manufacturing tolerance*. That
> insight is correct, and our engine applies it more aggressively still — fixing
> the whole profile rather than only the clearance.
>
> See [module-architecture.md](module-architecture.md) for what this project
> actually does. Original text follows unaltered except for the marked
> corrections.

---

# Gridfinity Generalized Design Specification

A grid-size-agnostic restatement of the Gridfinity Design Reference v5.
**Geometric** dimensions (heights, radii, footprints) are expressed as a
function of a single input — the grid pitch **P** — so the system can
be scaled to any cell size while preserving all relative proportions.

> **Correction:** this project does *not* scale geometry with P. See the banner
> above.

**Manufacturing tolerances do NOT scale with P.** The 0.25 mm XY
clearance per side is a fixed printer / CAD / material slop budget. At
P = 42 mm it happens to equal P/168, but at any other pitch the
clearance stays at **0.25 mm** — it does not grow or shrink with the
grid. Treat it as an absolute constant when generating bases, bins, or
recesses.

Standard Gridfinity uses **P = 42 mm**. Every geometric ratio below
reduces to the published v5 dimensions at that value.

See `GRIDFINITY_SPEC.md` for the source numbers at P = 42 mm.

---

## Primary parameter

| Symbol | Meaning       | Standard value |
|--------|---------------|----------------|
| P      | Grid pitch (cell edge length) | 42 mm |

## Derived parameter

| Symbol | Meaning        | Formula   | Standard value |
|--------|----------------|-----------|----------------|
| H      | Height unit (1u) | P / 6   | 7 mm           |

The choice of H = P/6 preserves the 42 mm / 7 mm ratio — a 1u bin at
pitch P is 1/6 as tall as it is wide.

---

## Tolerances

XY clearance is a **fixed manufacturing tolerance**, not a P-scaled
proportion. It must remain 0.25 mm per side regardless of pitch so two
adjacent bases / bins on a shared grid have 0.5 mm of XY slack between
their outer walls.

| Dimension              | Value (fixed) |
|------------------------|---------------|
| XY clearance per side  | **0.25 mm**   |
| XY clearance total     | **0.50 mm**   |

The base / bin outer footprint is therefore `P − 0.5 mm`:
**41.5 mm** at P = 42 mm, **49.5 mm** at P = 50 mm. The same 0.25 mm
inset applies to the bin's outer wall so a multi-cell bin keeps the gap
to its neighbors regardless of size.

> **Note:** this section is correct and matches our engine. `BASE_GAP_MM` = 0.5
> in `standard.scad:205`, giving a 49.5 mm foot at 50 mm pitch — exactly as
> stated here.

---

## Base profile (per cell)

> **Correction:** the ratios in this section are what our engine does *not* do.
> Rebuilt hardcodes 0.8 / 1.8 / 2.15 mm (`standard.scad:174`) at every pitch.

All section heights and horizontal travels are expressed as fractions of
P. The three-section profile — top chamfer, straight middle, bottom
chamfer — scales uniformly.

| Segment            | Height        | Horizontal travel (per side) | Angle |
|--------------------|---------------|------------------------------|-------|
| Top chamfer        | 43·P / 840    | equal to height (45°)        | 45°   |
| Middle (straight)  | 36·P / 840    | 0                            | vert. |
| Bottom chamfer     | 16·P / 840    | equal to height (45°)        | 45°   |
| **Total base height** | **95·P / 840** | —                         | —     |

At P = 42 mm these reduce to 2.15 / 1.8 / 0.8 mm and total base height
4.75 mm.

Simplified fractions (for implementations that prefer cleaner constants):

| Segment      | Fraction of P | Value at P=42 |
|--------------|---------------|---------------|
| Top chamfer  | ≈ 0.0512 · P  | 2.15 mm       |
| Middle       | ≈ 0.0429 · P  | 1.80 mm       |
| Bottom chamfer | ≈ 0.0190 · P | 0.80 mm       |
| **Base height** | **≈ 0.1131 · P** | 4.75 mm   |

### Plan geometry (per corner)

| Feature                     | Formula       | Standard value |
|-----------------------------|---------------|----------------|
| Outer corner radius         | 0.0893 · P    | 3.75 mm (7.5 mm Ø) |
| Magnet socket diameter      | 0.1548 · P    | 6.50 mm        |
| Magnet socket center offset from cell edge | 0.1143 · P | 4.80 mm |
| Inner magnet detail radius  | 0.0714 · P    | 3.00 mm        |

### Inside-bottom flat width

After both chamfers, the flat face at the bottom of the base is:

```
inside_flat = (P − 0.5 mm) − 2·(top_chamfer + bottom_chamfer)
            = (P − 0.5 mm) − 2·(43·P/840 + 16·P/840)
            = (P − 0.5 mm) − 118·P/840
```

(XY clearance is fixed 0.5 mm total; chamfer travels still scale with P.)

At P = 42 mm: **35.6 mm**.

---

## Stacking lip (on top of a bin)

The lip mirrors the base profile, offset inward from the cell edge so
bins stack cleanly.

| Dimension            | Formula            | Standard value |
|----------------------|--------------------|----------------|
| Inward offset        | **0.25 mm (fixed)**| 0.25 mm        |
| Upper chamfer height | 0.0452 · P         | 1.9 mm         |
| Middle height        | 0.0429 · P    | 1.8 mm         |
| Lower chamfer height | 0.0167 · P    | 0.7 mm         |
| **Total lip height** | **0.1048 · P** | **4.40 mm**   |

The total lip height also equals **0.629 · H** — i.e., a bin of N units
has total height `N·H + 0.629·H`, and each added unit contributes
exactly +H.

---

## Baseplate

A baseplate is a slab with recesses that mirror the base profile so
base blocks drop in flush.

| Dimension                    | Formula       | Standard value |
|------------------------------|---------------|----------------|
| Cell pitch                   | P                  | 42 mm          |
| Slab height (minimum)        | ≈ 0.119 · P        | ~5 mm          |
| Corner fastener/mount hole Ø | 0.190 · P          | 8.0 mm         |
| Inward offset of recess      | **0.25 mm (fixed)**¹| 0.25 mm        |

¹ This repo's `GridfinityBaseplateGenerator` puts **all** XY clearance
in the block: recess opening sits at the nominal cell pitch (no inset)
and the base block / bin footprint is inset 0.25 mm per side. The
mating geometry is equivalent — see invariant 1 below.

### Recess profile (per cell)

| Segment              | Formula      | Standard value |
|----------------------|--------------|----------------|
| Upper chamfer (45°)  | 0.0512 · P   | 2.15 mm        |
| Middle (straight)    | 0.0429 · P   | 1.80 mm        |
| Lower chamfer (45°)  | 0.0167 · P   | 0.70 mm        |
| **Total recess depth** | **0.1107 · P** | **4.65 mm** |

> **Correction:** our recess is **4.65 mm at every pitch**, not `0.1107 · P`.
> Rebuilt's `_BASEPLATE_PROFILE` (`gridfinity-baseplate.scad:38`) hardcodes
> 0.7 / 1.8 / 2.15 mm. The P = 42 column of this table is what we build at
> P = 50.

---

## Mating invariants

For a base and baseplate produced at the same pitch P to mate correctly,
the following must hold (all are already implied by the formulas above):

1. Base footprint + 2 × XY clearance ≤ recess opening width.
2. Base top chamfer height = recess upper chamfer height.
3. Base middle height = recess middle height.
4. Base total height ≥ recess total depth (so the base bottoms out on
   the recess floor, not on the lip).
5. Base corner radius = recess corner radius.

> **Note:** these invariants remain true and useful — they are exactly what
> holds by construction when both halves are drawn from the same engine, which
> is the argument for the layered architecture.

---

## Summary: one-table scaling

To instantiate the spec at any pitch P, multiply each ratio by P and
round to a sensible manufacturing precision (typically 0.01 mm or
0.05 mm). **Rows marked _fixed_ do NOT scale with P** — they stay at
their listed millimeter value regardless of pitch.

> **Correction:** in this project, **every** row below behaves as _fixed_. Only
> cell spacing varies with P.

| Dimension               | Ratio (× P) | Notes |
|-------------------------|-------------|-------|
| Height unit H           | 0.16667     |       |
| XY clearance / side     | _fixed_ **0.25 mm** | Manufacturing tolerance — does not scale with P. |
| Base footprint          | derived: `P − 0.5 mm` | = 41.5 mm at P=42, 49.5 mm at P=50. |
| Base top chamfer height | 0.05119     |       |
| Base middle height      | 0.04286     |       |
| Base bottom chamfer height | 0.01905  |       |
| Base total height       | 0.11310     |       |
| Base corner radius      | 0.08929     |       |
| Magnet socket Ø         | 0.15476     |       |
| Magnet socket offset    | 0.11429     |       |
| Stacking lip offset     | _fixed_ **0.25 mm** | Manufacturing tolerance — does not scale with P. |
| Stacking lip total height | 0.10476   |       |
| Baseplate corner hole Ø | 0.19048     |       |
| Baseplate recess depth  | 0.11071     |       |

At P = 42 mm every row reproduces the v5 spec (P/168 = 0.25 mm there).
At any other P the geometry scales but tolerances stay fixed, and the
mating invariants continue to hold.
