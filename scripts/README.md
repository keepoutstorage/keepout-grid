# `scripts/` — Keepout / Billconch tooling

Everything needed to **generate**, **slice**, and **print** the Billconch baseplates on the
Bambu Lab X1 Carbon, headlessly, plus the diagnostic tools we built along the way.

For the *print settings themselves* (the validated PETG recipe and why), see
[`../PRINT-SETTINGS.md`](../PRINT-SETTINGS.md). This file documents the **scripts**.

---

## Prerequisites

| Need | For | Install |
|---|---|---|
| Python 3.11+ | everything | system / pyenv |
| [`uv`](https://docs.astral.sh/uv) | `generate.py`, `pack_plates.py`, `make_test_coupon.py` (auto-installs their deps) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| `paho-mqtt` | `bambu_printer.py` (printer control) | `python3 -m pip install --user paho-mqtt` |
| `ffmpeg` | `bambu_printer.py` camera / timelapse | `brew install ffmpeg` |
| Bambu Studio (dev build) | `bambu_printer.py slice` | app install |
| A `.env` file | printer credentials (see below) | create it |

### `.env` (printer credentials — **keep private, gitignored**)

`bambu_printer.py` searches upward from `scripts/` for a `.env`. It currently lives at the
repository parent (`Keepout Storage/.env`). Format:

```sh
BAMBU_HOST=192.168.1.211          # printer LAN IP
BAMBU_SERIAL=00M09C452203600      # printer serial
BAMBU_USER=bblp                   # always bblp
BAMBU_ACCESS_CODE=xxxxxxxx        # Settings > WLAN > Access Code on the printer
# optional:
# BAMBU_BED_TYPE=textured_plate
# BAMBU_STUDIO_BIN=/Applications/BambuStudio.app/Contents/MacOS/BambuStudio
```

Rotate `BAMBU_ACCESS_CODE` if it ever leaks. It is never committed.

---

## `bambu_printer.py` — the print pipeline (the main tool)

One CLI for the entire headless loop over the printer's local APIs (MQTT 8883, RTSP 322,
FTPS 990). All commands read `.env`; no secrets are hard-coded.

| Command | What it does |
|---|---|
| `status` | live job status (state, layer, %, temps, errors) |
| `camera [OUT]` | grab one still from the chamber camera |
| `timelapse [OUT]` | download newest `/timelapse` video, extract its last frame |
| `upload LOCAL [REMOTE]` | FTPS-upload a sliced `.gcode.3mf` to the printer |
| `slice IN.3mf OUT.gcode.3mf --plate N` | headless Bambu Studio CLI slice (handles the abs-path quirk) |
| `print FILE.gcode.3mf --plate N --tray M` | start a print already on the printer; `--tray` picks the AMS slot |
| `pause` / `resume` / `stop` | control the running print (resume = continue after magnet insertion) |
| `watch [--pause-at N] [--out P] [--timeout S]` | poll status; optionally auto-pause at a layer; capture a frame at pause / finish |

### End-to-end example (one baseplate plate)

```sh
cd keepout-grid

# 1. slice plate 1 of the (already recipe-configured) project file
python3 scripts/bambu_printer.py slice dist/billconch-50mm-v1-magnets-plates.3mf run.gcode.3mf --plate 1

# 2. upload + start on AMS tray 0
python3 scripts/bambu_printer.py upload run.gcode.3mf
python3 scripts/bambu_printer.py print  run.gcode.3mf --plate 1 --tray 0

# 3. watch; it pauses at the magnet layer (16). Insert magnets, then:
python3 scripts/bambu_printer.py watch --out run     # captures run_pause.jpg at the pause
python3 scripts/bambu_printer.py resume              # ...after magnets are in
python3 scripts/bambu_printer.py watch --out run     # captures run_final.jpg at finish
```

To inspect the **sparse infill** on a test part, `watch --pause-at <last-sparse-infill-layer>`
auto-pauses right before the top layers cap it.

> **Slicing gotcha:** always give `slice` an output path in a real directory —
> `BambuStudio --outputdir .` fails. The wrapper passes an absolute dir for you.
> **Settings gotcha:** edit settings in `Metadata/project_settings.config` inside the `.3mf`
> and slice via this tool — do **not** rely on the Bambu Studio GUI, which silently overwrites
> on-disk edits when it has the project open.

---

## `make_test_coupon.py` — diagnostic coupons

Generates a small throwaway STL to isolate print problems in minutes instead of the full plate.

```sh
uv run scripts/make_test_coupon.py --shape waffle --out dist/coupon.stl   # thin-wall NxN grid
uv run scripts/make_test_coupon.py --shape pad --size 50 --height 4 --out dist/pad.stl  # solid infill block
```

Then wrap it into a printable project and run it:

```sh
uv run scripts/pack_plates.py <config.toml> --stl dist/coupon.stl --outdir dist
python3 scripts/bambu_printer.py slice dist/coupon-plates.3mf coupon.gcode.3mf --plate 1
# ...upload / print / watch as above
```

---

## Model-generation scripts

Per docs/brep-architecture.md: every design renders through build123d, not
OpenSCAD. `generate.py` calls the `brep/<name>.py` source a config names
via `[meta] brep` and produces every format directly from that B-rep solid
-- there's no separate packing or magnet-pocket post-process anymore.

| Script | Purpose |
|---|---|
| `generate.py` | render a config's `brep/<name>.py` (`[meta] brep`) to STEP/STL/OBJ/3MF. A config MAY also set `[meta] model` for a design not yet ported to brep (still OpenSCAD-rendered in that case) |
| `bambu_3mf.py` | write a Bambu-Studio-compatible 3MF directly from brep piece STLs -- one plate per piece by default, or every piece on plate 1 at the positions brep emitted them with `[meta] plate_layout = "single"` (the dispenser: body + lid as one job); no bin-packing either way (brep already emits correctly-shaped, correctly-positioned pieces). Bakes in the magnet-insertion pause when the config's `[floor_magnets]` (baseplate) or `[corner_magnets]` (any base-block product, e.g. `bottle_holder.py`, `dispenser.py`) are enabled -- on every plate by default, or only the plate(s) holding the pieces a brep module lists in `MAGNET_PIECES` (`dispenser.py`: the body). A module's `PIECE_PRINT_SETTINGS` (piece name -> Bambu keys) is written as per-object settings in the 3MF, the same thing as adding an object setting in Bambu Studio (`dispenser.py`: the body gets `enable_support = 0` while the project-wide template has supports on, build-plate-only, for the lid's well ceiling). `generate.py`'s `_magnet_pause_z()` prefers an explicit `pause_layer` in that section (a human-confirmed layer number, converted to Z via the config's own `print_settings` template's layer height -- see `.claude/skills/step-to-brep/SKILL.md`'s pause-layer step) over the `skin + magnet_thickness + depth_clearance` estimate, warning (not failing) if the two disagree by more than 0.5mm. Embeds a `Metadata/project_settings.config` template (default `templates/bambu_project_settings.json`, the validated PETG baseplate recipe -- override per config with `[meta] print_settings = "repo/relative/path.json"`, e.g. `templates/bambu_project_settings_supports_bed_only.json`, the same recipe with supports on + build-plate-only, used by the bottle holder and the dispenser) -- Bambu Studio auto-loads those settings the moment the file is opened, no manual paste. **Gotcha:** Bambu Studio resolves a project's Process/Filament tabs via `print_settings_id`/`filament_settings_id` (a named system preset) plus a `different_settings_to_system` diff list -- editing a template's raw key/values does nothing in the GUI (though a headless `--slice` still honors them) unless the changed keys are also added to that diff list. Both templates here keep it in sync; verify with `python3 scripts/bambu_printer.py slice ... ` and grep the output gcode's own `; key = value` block, same as `PRINT-SETTINGS.md` already prescribes |
| `support_paint.py` | keep hand-painted Bambu Studio support paint across regenerations. Bambu stores painted enforcers/blockers as a per-triangle `paint_supports` attribute on the object mesh inside a saved project -- which `generate.py` rewrites every run. `extract SAVED.3mf --object-name <bambu object name> --out config/support-paint/<design>__<piece>.json` captures one object's paint (keyed by triangle geometry in bed orientation, bbox-centred -- the saved build-item rotation is applied, so a piece flipped in the GUI still matches what brep emits in that orientation); a config's `[support_paint]` section (`<piece> = "<asset path>"`) makes `generate.py` load it, `bambu_3mf.py` re-apply it to the regenerated mesh, and the piece get `support_type` = the template's manual twin (`tree(manual)`) as a per-object setting, so supports grow only where painted. Matching is exact: every painted triangle must find its twin or the build stops (a changed lid = re-paint + re-extract, or drop the entry). `check ASSET PROJECT.3mf --object-name <name>` verifies an asset against an object in a generated or saved project (the 3MF mesh is the reference -- `generate.py`'s `piece_stls` always meshes the fused compound first so that mesh is the same whatever `--formats` asks for; a loose STL exported another way can differ). The dispenser lid is the worked example |
| `pack_plates.py` | split a mesh into segments and bin-pack them onto bed-sized Bambu project `.3mf`s. No longer used by the baseplate (brep already emits separate pieces) -- kept for `make_test_coupon.py`'s workflow (wrapping an arbitrary single test-coupon STL into a printable project), a genuinely separate use case |
| `step_import.py` | inspect / render / split a hand-modeled STEP file (e.g. a Fusion 360 export) built on top of a keepout base block -- part of the step-to-brep workflow, `.claude/skills/step-to-brep/SKILL.md`. `split` isolates the non-parametric "topper" geometry as a static `brep/assets/*.step` asset, verifying the base block is fully contained before writing anything |

These are normally driven through the `justfile` (`just generate <config>` /
`just meshes <config>`).

> `pack_plates.py` drops any disjoint body under 5% of the largest body's area.
> Harmless for single-body parts; watch it if you ever build a multi-body model.

---

## Recap: how the pieces fit

```
config/*.toml ─[meta] brep──> generate.py ──> brep/<product>.py ──> keepout_base.py ──┐
                                                  │                                     ├─> vendor/gridfinity-rebuilt/
                                                  └─ (baseplate.py also parses)         │   (shared engine, parsed for
                                                     vendor/gridflock/ constants ────────┘    profile constants only)
                                 │
                                 ▼
                dist/*.step (true B-rep) + dist/*.stl + dist/*.3mf (Bambu project,
                             pause baked in per [floor_magnets]/[corner_magnets],
                             print settings already embedded per PRINT-SETTINGS.md)
                                                                     │
                                                                     ▼
                                        bambu_printer.py: slice ─> upload ─> print ─> (magnet pause) ─> resume ─> done
```

`generate.py` routes on `[meta] brep` first -- only a config with no brep
source yet falls back to `[meta] model` (OpenSCAD). None of the shipped
configs do.
