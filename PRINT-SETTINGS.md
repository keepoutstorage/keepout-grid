# Billconch Baseplate — Production Print Settings (PETG)

**Validated 2026-07-18 on the Bambu Lab X1 Carbon (0.4 mm nozzle, Textured PEI plate).**
This is the canonical, working recipe for printing the Billconch baseplates in PETG. The
`dist/*.3mf` files are gitignored (generated), so **this file is the source of truth for the
slicer settings.** Apply these to `Metadata/project_settings.config` inside the plate `.3mf`.

## The one setting that mattered most
The stock 0.08 mm "Extra Fine" profile printed PETG at **350–450 mm/s (12–16 mm³/s)** — faster
than PETG can melt (~8–10 mm³/s) — causing chronic **under-extrusion** (globs, broken/half-formed
infill lines, hairy "fingers"). It was immune to every quality knob because none raise the *melt
rate*. The fix is to **cap the volumetric flow** so the slicer auto-slows every feature to a
meltable rate.

| Setting | Value | Notes |
|---|---|---|
| `filament_max_volumetric_speed` (PETG slots 0,1) | **7** | ⭐ the key backstop (was 15). Tune 6–8 to taste. |
| `layer_height` | **0.15** | initial layer 0.2 |
| `sparse_infill_speed` / `internal_solid_infill_speed` / `inner_wall_speed` | **200** | volumetric-capped to ~110 mm/s at 0.15 mm |
| `nozzle_temperature` / `..._initial_layer` (PETG) | **240 / 235** | |
| `sparse_infill_pattern` | **zig-zag** | 15% density |
| `infill_wall_overlap` | **8%** | |
| `retraction_length` **and** `filament_retraction_length` (PETG) | **1.0** | the filament-level 0.4 override was clobbering the machine value — set BOTH |
| `retract_before_wipe` | **70%** | |
| `z_hop` / `z_hop_types` **and** `filament_z_hop_types` (PETG) | **0.6 / Normal Lift** | filament override was Spiral — set BOTH |
| Part cooling fan (PETG `fan_min/max_speed`) | **20 / 40 %** | ⚠️ keep LOW. Raising to 65–80% warped/lifted corners. |
| `brim_type` | **no_brim** | production plates need no post-processing |
| `filament_flow_ratio` (PETG) | 0.95 | |

## Intentional magnet pause — DO NOT REMOVE
`billconch-50mm-v1-magnets-plates.3mf` contains a deliberate pause in
`Metadata/custom_gcode_per_layer.xml`:
`<layer top_z="2.43" … gcode="M400 U1"/>` (one per plate). It shows as `PAUSE_PRINTING` / `M400 U1`
at **layer 16 (Z 2.43 mm @ 0.15 mm)**. This is where the **floor magnets get inserted** — the print
pauses, you drop the magnets into the pockets, then resume. It is not a bug.

## Workflow (headless, avoids Bambu Studio clobbering settings)
1. Edit `Metadata/project_settings.config` in the `.3mf` with the values above.
2. Slice headlessly: `BambuStudio --slice 1 --outputdir <ABS_DIR> --export-3mf out.gcode.3mf in.3mf`
   (`--outputdir .` fails — use an absolute dir).
3. Validate the gcode's own `; key = value` config block + actual feedrates before printing.
4. Drive the print with **`scripts/bambu_printer.py`** — one tool for the whole loop, reads the
   repo-root `.env` (gitignored) for printer creds. Typical run:

   ```sh
   python3 scripts/bambu_printer.py slice dist/billconch-50mm-v1-magnets-plates.3mf out.gcode.3mf --plate 1
   python3 scripts/bambu_printer.py upload out.gcode.3mf
   python3 scripts/bambu_printer.py print  out.gcode.3mf --plate 1 --tray 0   # AMS tray 0
   python3 scripts/bambu_printer.py watch  --out run                          # poll; captures a frame at the magnet pause / finish
   # ...insert magnets when it pauses at layer 16...
   python3 scripts/bambu_printer.py resume
   ```

   Other subcommands: `status`, `camera OUT`, `timelapse OUT`, `pause`, `stop`, and
   `watch --pause-at N` (auto-pause at an arbitrary layer, e.g. to inspect infill).
