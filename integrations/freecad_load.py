"""
Load a Keepout Storage brep/*.py product into the active FreeCAD document.

Run inside FreeCAD (GUI Macro, or headless via `freecadcmd`). FreeCAD's
bundled Python needs build123d installed once:
    <freecad's python> -m pip install build123d

This is a thin adapter (docs/brep-architecture.md #6: no dimensions,
offsets, or tolerances live here). It:
  1. Reads [meta] brep + the flattened param dict from a TOML config, the
     same way scripts/generate.py does (imports that module directly).
  2. Builds the part(s) with that brep source.
  3. Round-trips each through a temp STEP file into a FreeCAD Part::Feature.

Step 3 needs a file round-trip rather than a live object handoff: build123d
wraps OCCT via OCP bindings, FreeCAD wraps the same OCCT via its own Part
module bindings, and the two aren't interchangeable Python objects even
though they describe the same kernel. STEP already is this repo's canonical
interchange format (docs/brep-architecture.md #3), so reusing it here avoids
inventing a second one.

Re-running after editing the TOML (or the brep source) adds a NEW
Part::Feature per run rather than mutating one in place, so FreeCAD's
undo/compare works normally -- delete the stale feature yourself if you
don't want both.

Usage (headless):
    freecadcmd integrations/freecad_load.py -- config/bottle-holder-3x1.5.toml

Usage (FreeCAD GUI Macro):
    Open/activate a document, then either set KEEPOUT_CONFIG in your
    environment before launching FreeCAD, or run this from the Python
    console with a config path: `load(Path("config/bottle-holder-3x1.5.toml"))`.

NOTE: developed and syntax-checked without a local FreeCAD install (none is
present on this machine) -- verify the first run yourself per
docs/brep-architecture.md #5.3's acceptance criterion.
"""
import os
import sys
import tempfile
from pathlib import Path

try:
    import FreeCAD
    import Part as FCPart
except ImportError as e:  # noqa: BLE001
    sys.exit(f"This script must run inside FreeCAD (freecadcmd or the GUI). Import failed: {e}")

REPO = Path(__file__).resolve().parent.parent


def _config_path() -> Path:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if argv:
        return Path(argv[0]).resolve()
    env = os.environ.get("KEEPOUT_CONFIG")
    if env:
        return Path(env).resolve()
    return REPO / "config" / "bottle-holder-3x1.5.toml"


def load(config_path: Path):
    sys.path.insert(0, str(REPO / "scripts"))
    sys.path.insert(0, str(REPO / "brep"))
    import generate as gen  # scripts/generate.py, imported as a module

    from build123d import export_step

    meta, params = gen.load_params(config_path)
    brep_rel = meta.get("brep")
    if not brep_rel:
        sys.exit(f"ERROR: {config_path} has no [meta] brep -- nothing to load")
    module = gen.load_brep_module((REPO / brep_rel).resolve())
    pieces = module.build(params)

    doc = FreeCAD.ActiveDocument or FreeCAD.newDocument(config_path.stem)
    added = []
    for name, part in pieces.items():
        fd, tmp_path = tempfile.mkstemp(suffix=".step")
        os.close(fd)
        try:
            export_step(part, tmp_path)
            shape = FCPart.Shape()
            shape.read(tmp_path)
        finally:
            os.unlink(tmp_path)

        obj = doc.addObject("Part::Feature", name)
        obj.Shape = shape
        obj.Label = name
        added.append(obj)

    doc.recompute()
    if hasattr(FreeCAD, "Gui"):
        try:
            FreeCAD.Gui.SendMsgToActiveView("ViewFit")
        except Exception:  # noqa: BLE001 -- headless freecadcmd has no Gui view to fit
            pass
    print(f"Loaded {len(added)} piece(s) from {config_path.name} into '{doc.Name}'")
    return doc


if __name__ == "__main__":
    load(_config_path())
