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
| locking       | none / magnets / clickgroove | physical decision (see open questions) |

## Fit-test log

| Date | Trim/edge_adjust tried | Result |
|---|---|---|
|  |  |  |
