# Billconch Baseplate — Production Print Settings (PETG)

**Validated 2026-07-18 on the Bambu Lab X1 Carbon (0.4 mm nozzle, Textured PEI plate).**
This is the canonical, working recipe for printing the Billconch baseplates in PETG. The
`dist/*.3mf` files are gitignored (generated), so **this file is the source of truth for the
slicer settings.**

**Baked into `scripts/templates/bambu_project_settings.json`** (embedded automatically by
`scripts/bambu_3mf.py`/`generate.py` into every generated `.3mf`'s `Metadata/project_settings.config`
-- Bambu Studio auto-loads it the moment the file is opened, no manual edit needed). Until
2026-09-06 that template still had the stock, pre-fix "0.08mm Extra Fine" values (450 mm/s infill,
no volumetric cap) despite this doc -- if a `.3mf` you already have opens with "0.08mm Extra Fine"
selected, regenerate it (`just generate <config>`) rather than trusting an old copy. A product
needing different settings (e.g. `config/bottle-holder-3x1.5.toml`'s supports-on-plate-only) sets
its own `[meta] print_settings` template derived from this one -- see that config's comments.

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

## Supports (PETG) — `bambu_project_settings_supports_bed_only.json`
The supports template (`scripts/templates/bambu_project_settings_supports_bed_only.json`) is the
recipe above plus supports ON, build-plate-only, used by the bottle holder and the dispenser
(the dispenser body opts out per-object via `PIECE_PRINT_SETTINGS`). Its support tuning, set
2026-09-07 from what has worked for PETG in practice (not as clean to remove as PLA, but reliable):

| Bambu Studio label | Key | Value | Stock |
|---|---|---|---|
| Top Z distance | `support_top_z_distance` | **0.28** | 0.08 |
| Bottom Z distance | `support_bottom_z_distance` | **0.28** | 0.08 |
| Support/object XY distance | `support_object_xy_distance` | **0.45** | 0.35 |
| Top interface spacing | `support_interface_spacing` | **0** | 0.5 |

Remember the gotcha in `scripts/README.md`: a key changed in the template only reaches the GUI if it
is also listed in `different_settings_to_system` (it is, for all four). Confirm with a headless slice
and grep the gcode's `; support_* = ...` block, per the workflow below.

**Painted supports (dispenser lid).** The lid's supports are hand-painted enforcers (on the spigot's
top ring, facing down into the open well when the lid prints plate-down) with the lid in manual
support mode, so nothing else on it gets supported. Painted once in Bambu Studio on 2026-09-08 and
captured with `scripts/support_paint.py extract` into `config/support-paint/`; `generate.py`
re-applies the paint to every regenerated lid and sets `support_type = tree(manual)` on that object.
If you re-paint: save the project, re-run `extract` (the exact command is in
`config/dispenser-1x1.toml`'s `[support_paint]` comments). Note that saving from Bambu Studio 02.08
also reverted `retraction_length`, `retract_before_wipe`, `z_hop`/`z_hop_types` in that project to
the machine preset's values -- the template's own values were not touched, but do not copy those
keys back from a saved project.

## Workflow (headless, avoids Bambu Studio clobbering settings)
1. `just generate <config>` — the values above are already embedded in the generated `.3mf`
   (see the note above); no manual edit step.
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
