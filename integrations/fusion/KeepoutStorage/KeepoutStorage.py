"""
Keepout Storage -- Fusion 360 add-in.

Thin adapter only (docs/brep-architecture.md #6): no dimensions, offsets, or
tolerances live here, and it builds nothing itself -- it just imports STEP
files that `just generate` / brep/*.py already produced in dist/. Two
commands, added to the Solid > Create panel:

  Keepout: Import  -- pick a STEP file from dist/, bring it into the active
                       component as new bodies (one per named solid).
  Keepout: Update   -- re-import the same STEP file, delete the bodies a
                       previous Import/Update brought in from it, replace
                       them with the freshly regenerated ones. Use this
                       after editing a TOML config and re-running
                       `just generate`.

Do NOT add geometry-generation code here -- see the doc's rejected
"per-CAD-interpreter" alternative. If a product needs a Fusion-native
feature tree, that's a sign the brep/ source is missing something, not a
reason to duplicate it here.

Fusion has no headless mode, so this only runs inside the Fusion GUI, and
this repo's automated tooling (parity gate, CI) can't touch it. Verify
manually per docs/brep-architecture.md #5.3's acceptance criterion: edit a
TOML value, `just generate`, Update in Fusion, place a joint on a foot
fillet face.

Install: copy (or symlink) the KeepoutStorage/ folder into Fusion's AddIns
directory --
  macOS:   ~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/
  Windows: %appdata%\\Autodesk\\Autodesk Fusion 360\\API\\AddIns\\
then enable it from Fusion's Scripts and Add-Ins dialog (Shift+S) -> Add-Ins
tab -> Keepout Storage -> Run (check "Run on Startup" to keep it around).

NOTE: written without a local Fusion install to test against (the `adsk`
modules only exist inside Fusion's embedded Python) -- this follows Fusion's
documented add-in/command patterns, but verify the first Import/Update
yourself.
"""
import traceback

import adsk.core
import adsk.fusion

_app = None
_ui = None
_handlers = []

CMD_IMPORT_ID = "keepoutStorageImport"
CMD_UPDATE_ID = "keepoutStorageUpdate"
PANEL_ID = "SolidCreatePanel"

# Body attribute used to remember which STEP file backs an imported body, so
# Update knows what to remove before re-importing. Just a filesystem path --
# no geometry values live in it.
ATTR_GROUP = "KeepoutStorage"
ATTR_SOURCE = "sourceStep"


def _import_step(filepath: str, target_component):
    """The only geometry-touching call in this add-in: Fusion's own STEP
    importer. Returns the list of new BRepBody objects.
    """
    import_mgr = _app.importManager
    step_options = import_mgr.createSTEPImportOptions(filepath)
    step_options.isViewFit = False
    import_result = import_mgr.importToTarget2(step_options, target_component)
    return list(import_result.bodies) if import_result else []


def _tag_bodies(bodies, filepath: str):
    for body in bodies:
        body.attributes.add(ATTR_GROUP, ATTR_SOURCE, filepath)


def _find_tagged_bodies(component, filepath: str):
    found = []
    for body in component.bRepBodies:
        attr = body.attributes.itemByName(ATTR_GROUP, ATTR_SOURCE)
        if attr and attr.value == filepath:
            found.append(body)
    return found


class ImportExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            inputs = args.command.commandInputs
            filepath = inputs.itemById("stepFile").value
            if not filepath:
                _ui.messageBox("Choose a STEP file (from dist/) first.")
                return
            design = adsk.fusion.Design.cast(_app.activeProduct)
            target = design.activeComponent
            bodies = _import_step(filepath, target)
            _tag_bodies(bodies, filepath)
            _ui.messageBox(
                f"Imported {len(bodies)} bod{'y' if len(bodies) == 1 else 'ies'} from\n{filepath}"
            )
        except Exception:  # noqa: BLE001
            _ui.messageBox(f"Import failed:\n{traceback.format_exc()}")


class UpdateExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            inputs = args.command.commandInputs
            filepath = inputs.itemById("stepFile").value
            if not filepath:
                _ui.messageBox("Choose the STEP file to update from.")
                return
            design = adsk.fusion.Design.cast(_app.activeProduct)
            target = design.activeComponent

            old_bodies = _find_tagged_bodies(target, filepath)
            new_bodies = _import_step(filepath, target)
            _tag_bodies(new_bodies, filepath)
            for body in old_bodies:
                body.deleteMe()

            _ui.messageBox(
                f"Updated: removed {len(old_bodies)}, imported "
                f"{len(new_bodies)} bod{'y' if len(new_bodies) == 1 else 'ies'} "
                f"from\n{filepath}\n\n"
                "Joints/features placed on the OLD bodies did not follow -- "
                "re-place them on the new bodies' faces."
            )
        except Exception:  # noqa: BLE001
            _ui.messageBox(f"Update failed:\n{traceback.format_exc()}")


class InputChangedHandler(adsk.core.InputChangedEventHandler):
    def notify(self, args):
        changed = args.input
        if changed.id != "browse":
            return
        dlg = _ui.createFileDialog()
        dlg.title = "Choose a Keepout Storage STEP (dist/*.step)"
        dlg.filter = "STEP files (*.step *.stp)"
        if dlg.showOpen() == adsk.core.DialogResults.DialogOK:
            args.inputs.itemById("stepFile").value = dlg.filename
        changed.value = False


class CommandCreatedHandler(adsk.core.CommandCreatedEventHandler):
    def __init__(self, execute_handler_cls):
        super().__init__()
        self._execute_handler_cls = execute_handler_cls

    def notify(self, args):
        cmd = args.command
        inputs = cmd.commandInputs
        inputs.addStringValueInput("stepFile", "STEP file", "")
        inputs.addBoolValueInput("browse", "Browse...", False, "", False)

        on_execute = self._execute_handler_cls()
        cmd.execute.add(on_execute)
        _handlers.append(on_execute)

        on_input_changed = InputChangedHandler()
        cmd.inputChanged.add(on_input_changed)
        _handlers.append(on_input_changed)


def _add_command(cmd_id: str, name: str, tooltip: str, execute_handler_cls):
    cmd_defs = _ui.commandDefinitions
    existing = cmd_defs.itemById(cmd_id)
    if existing:
        existing.deleteMe()
    cmd_def = cmd_defs.addButtonDefinition(cmd_id, name, tooltip)

    on_created = CommandCreatedHandler(execute_handler_cls)
    cmd_def.commandCreated.add(on_created)
    _handlers.append(on_created)

    panel = _ui.allToolbarPanels.itemById(PANEL_ID)
    if not panel.controls.itemById(cmd_id):
        panel.controls.addCommand(cmd_def)
    return cmd_def


def run(context):
    global _app, _ui
    try:
        _app = adsk.core.Application.get()
        _ui = _app.userInterface
        _add_command(
            CMD_IMPORT_ID, "Keepout: Import",
            "Import a Keepout Storage STEP (dist/*.step) as new bodies.",
            ImportExecuteHandler,
        )
        _add_command(
            CMD_UPDATE_ID, "Keepout: Update",
            "Re-import a Keepout Storage STEP, replacing bodies from a previous import/update.",
            UpdateExecuteHandler,
        )
    except Exception:  # noqa: BLE001
        if _ui:
            _ui.messageBox(f"Keepout Storage add-in failed to start:\n{traceback.format_exc()}")


def stop(context):
    try:
        panel = _ui.allToolbarPanels.itemById(PANEL_ID)
        for cmd_id in (CMD_IMPORT_ID, CMD_UPDATE_ID):
            control = panel.controls.itemById(cmd_id)
            if control:
                control.deleteMe()
            cmd_def = _ui.commandDefinitions.itemById(cmd_id)
            if cmd_def:
                cmd_def.deleteMe()
    except Exception:  # noqa: BLE001
        if _ui:
            _ui.messageBox(f"Keepout Storage add-in failed to stop cleanly:\n{traceback.format_exc()}")
