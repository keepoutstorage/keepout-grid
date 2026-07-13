# Billconch drawer measurements & fit record

This file records the physical measurements that drive the locked baseplate
parameters in `config/billconch-50mm-v1.toml`. Update it whenever the fit is re-tested.

## Source of truth: the test-fit trim piece

The plate footprint and trim border are derived from a **printed trim piece that
has been dry-fit in the actual Billconch drawer**, not from raw caliper readings
alone. Record the values that produced a good fit below, then copy them into the
config.

| Field | Value | Notes |
|---|---|---|
| Drawer interior W (x) | ____ mm | usable width |
| Drawer interior D (y) | ____ mm | usable depth |
| Drawer usable height   | ____ mm | max bin height that still closes |
| Corner radius          | ____ mm | drawer interior corners |
| Keep-out zones         | ____    | biometric mechanism, lid intrusion, etc. |

## Locked config values (copy into config/billconch-50mm-v1.toml)

| Config key | Value | Derivation |
|---|---|---|
| `plate_size`  | `[____, ____]` | nominal footprint before trim |
| `edge_adjust` | `[N, E, S, W]` | per-edge trim from the test-fit piece |
| locking       | **captive floor magnets (⌀5×2 N52, 4 per half)** | v2 decision — replaces the between-halves puzzle + clasp. Puzzle connector now off; lateral hold is the foam-edge fit. See `[floor_magnets]` + `docs/magnet-floor-retention-plan.md`. Confirm skin thickness and front-corner fit on a coupon, then log below. |

## Fit-test log

| Date | Trim/edge_adjust tried | Result |
|---|---|---|
|  |  |  |
