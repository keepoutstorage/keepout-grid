# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.9"]
# ///
"""
Dispenser: a parametric, open-top reservoir on a keepout base block, with a
side spout (a conical guide boss on the inside of one wall feeding a
stepped hole through it) and a press-fit lid carrying a threaded spigot
around a central through-passage. Two printable pieces from one config so
they always agree on footprint.

Fully parametric -- no captured asset. The reference is the hand-modeled
Fusion 360 pair ~/Desktop/prints/"1x1 dispenser.step" +
"1x1 dispenser lid.step" (2026-09-07 12:50 revision, which added the
skirt's half-wall 45 deg lead-in); every dimension in DEFAULTS was read off
that geometry (face dump + axis-plane sections + thread-flank sampling, see
.claude/skills/step-to-brep/SKILL.md, "reference-only STEP"). The one
deliberate departure: the reference's own outer corner radius (4.4645 mm)
is replaced by the engine's BASE_TOP_RADIUS via keepout_corner_radius(),
so wall meets deck meets foot as ONE flush surface -- the reference's foot
was not built on this engine and left a visible ledge at every corner.
Widen the footprint with `units`; the lid follows.

`[corner_magnets]` (optional, same keys as the baseplate's `[floor_magnets]`
-- see keepout_base.corner_magnet_pockets()) cuts one captive magnet pocket
into each of the BODY's 4 corner feet (the piece that mounts to the grid);
the lid never gets magnets, so the baked print pause follows the body's
plate only (MAGNET_PIECES, read by scripts/generate.py).

Supports: the lid prints plate-down (plate on the bed, boss up), so the
skirt, nubs and lead-in print clean with no support contact. What that
leaves is inside the well, which reaches the bed: two downward-facing
rings over it -- the spigot's top annulus (~10.7 mm up) and the well
floor's rim (~25.7 mm up). Those supports are HAND-PAINTED in Bambu
Studio (enforcers on the spigot's top annulus) and captured as a
support-paint asset the config's [support_paint] section points at;
scripts/generate.py re-applies the paint to every regenerated lid mesh
and sets the lid (per-object) to the template's manual support mode, so
Bambu builds supports only where painted. Boss-down was tried (2026-09-08)
and rejected: the plate underside and the whole skirt then sat on
supports. The body needs none (the spout is a 45 deg cone and a small
hole), so PIECE_PRINT_SETTINGS opts it out per-object while the config's
print_settings template turns supports on project-wide.

Frames: modeled assembled (lid sitting on the body, z up from the foot
bottom, same as every other product). The lid piece is then flipped
plate-down for output -- the painted-support asset was captured in that
orientation, and support_paint.match_paint() needs the regenerated mesh
in the same one.
"""
from __future__ import annotations

import math
from pathlib import Path

from build123d import (
    Align,
    Axis,
    Cone,
    Cylinder,
    Face,
    Helix,
    Part,
    Plane,
    Polyline,
    Pos,
    Rectangle,
    RectangleRounded,
    Shell,
    Solid,
    Vector,
    Wire,
    extrude,
    make_face,
)

from sweep_rounded import sweep_rounded
from keepout_base import (
    CELL,
    corner_magnet_pockets,
    keepout_base_block,
    keepout_block_span,
    keepout_corner_radius,
    keepout_deck_top,
)

REPO = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "units": (1, 1),
    "partial_first": (False, False),
    "deck": 1.2,
    # -- body --
    "wall": 2.54,
    "height": 42.037,            # cavity depth above the deck top
    "spout_z": 14.24,            # spout axis above the deck top
    "spout_hole": 3.556,         # through-hole dia at the outer face
    "spout_skin": 1.27,          # length of that through-hole (outer skin)
    "spout_counterbore": 5.842,  # dia from the boss face to the skin
    "spout_boss_face": 8.382,    # flat face dia of the inner guide boss
    "spout_boss_protrude": 2.032,  # boss stand-off from the inner wall (45 deg cone)
    # -- lid --
    "lid_gap": 0.127,            # body top -> plate underside, assembled
    "lid_plate": 2.54,
    "skirt_height": 6.35,
    "skirt_wall": 1.27,
    "skirt_clearance": 0.02,     # per side, skirt outer -> cavity wall
    "nub_radius": 1.0443,        # press-fit nub, one per skirt side
    "nub_inset": 0.714,          # nub axis behind the skirt's outer face
    "skirt_chamfer": 0.635,      # 45 deg lead-in on the skirt's bottom OUTER
                                  # edge: its horizontal (= vertical) size. The
                                  # rest of the wall (skirt_wall - this) stays
                                  # a flat land at the rim. 0.635 = half the
                                  # wall, per the reference; skirt_wall would
                                  # be a knife edge. One planar cut, so it
                                  # slices the nubs' bottoms flush too.
    "boss_od": 34.29,
    "boss_depth": 25.654,        # plate underside -> boss bottom
    "well_dia": 29.21,           # open through the plate top, down to the well floor
    "well_floor": 2.54,          # boss bottom -> well floor
    "spigot_od": 23.368,
    "spigot_bore": 15.748,       # through-passage, boss bottom -> spigot top
    "spigot_height": 14.986,     # well floor -> spigot top
    "thread_pitch": 2.5,
    "thread_depth": 0.935,       # 60 deg V groove, sharp root, right-hand
}

# Where the groove root crosses +X, measured up from the well floor, so the
# regenerated thread is phase-identical to the reference (not just same-form).
THREAD_PHASE = 1.289

# Pieces whose plate gets the magnet-insertion pause when [corner_magnets]
# is enabled (scripts/generate.py). Only the body sits on the grid; the lid
# has no pockets and must print straight through.
MAGNET_PIECES = frozenset({"dispenser_base"})

# Per-object Bambu print-setting overrides (scripts/generate.py writes them
# into the 3MF's model_settings.config, same as adding an object setting
# in Bambu Studio). Values are Bambu's own string form.
# seam_position "back" on both pieces (per-object, so the shared template's
# "aligned" stays for every other product): the seam is then a single line
# on the -Y face, away from the spout and the front of the reservoir.
PIECE_PRINT_SETTINGS = {
    "dispenser_base": {"enable_support": "0", "seam_position": "back"},
    "dispenser_lid": {"seam_position": "back"},
}


def _rounded(cx: float, cy: float, z: float, w: float, h: float, r: float):
    sk = RectangleRounded(w, h, r) if r > 1e-6 else Rectangle(w, h)
    return Pos(cx, cy, z) * sk


def _cyl_x(x0: float, x1: float, y: float, z: float, r: float) -> Part:
    """Cylinder along +X from x0 to x1."""
    return Plane(origin=(x0, y, z), z_dir=(1, 0, 0)) * Cylinder(
        r, x1 - x0, align=(Align.CENTER, Align.CENTER, Align.MIN)
    )


def _cyl_z(cx: float, cy: float, z0: float, z1: float, r: float) -> Part:
    return Pos(cx, cy, z0) * Cylinder(r, z1 - z0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def _thread_groove(cx: float, cy: float, z_floor: float, spigot_h: float, r_od: float, p: dict) -> Part:
    """Helical 60 deg V-groove around the spigot: pitch/depth from p, sharp
    root at r_od - depth, mouth opened past r_od so the cut is clean.

    Built from three helical edges joined by ruled faces plus two planar end
    caps (the way bd_warehouse builds threads), NOT a pipe sweep: OCCT's
    frenet sweep of this profile along a Helix yields a "valid" solid the
    boolean engine nonetheless treats as disjoint from the spigot (cut and
    common both return nothing), and the non-frenet modes twist the V.
    Verified against the reference's own flanks: root/crest z-phase within
    0.001 mm, see the step-to-brep session notes.
    """
    pitch, depth = p["thread_pitch"], p["thread_depth"]
    r_root = r_od - depth
    r_open = r_od + 0.5
    half = (r_open - r_root) * math.tan(math.radians(30))
    # start one full turn below the floor so the root phase lands on
    # z_floor + THREAD_PHASE at +X, run past the spigot top.
    z_start = z_floor + THREAD_PHASE - pitch
    height = spigot_h + 2 * pitch
    root = Helix(pitch, height, r_root, center=(cx, cy, z_start))
    top = Helix(pitch, height, r_open, center=(cx, cy, z_start + half))
    bot = Helix(pitch, height, r_open, center=(cx, cy, z_start - half))
    faces = [
        Face.make_surface_from_curves(root, top),
        Face.make_surface_from_curves(top, bot),
        Face.make_surface_from_curves(bot, root),
    ]
    for t in (0.0, 1.0):
        faces.append(make_face(Polyline(root.position_at(t), top.position_at(t), bot.position_at(t), close=True)))
    return Solid(Shell(faces))


def _body(p: dict) -> tuple[Part, dict]:
    units, partial_first, deck = p["units"], p["partial_first"], p["deck"]
    wall, height = p["wall"], p["height"]
    span = keepout_block_span(units, CELL)
    cx, cy = units[0] * CELL[0] / 2, units[1] * CELL[1] / 2
    r_out = keepout_corner_radius()
    z_deck = keepout_deck_top(deck)
    z_top = z_deck + height
    x_out = cx + span[0] / 2
    x_in = x_out - wall
    zs = z_deck + p["spout_z"]

    base = keepout_base_block(units, deck, CELL, partial_first)
    # walls start at the deck's bottom (same outline as the deck) so the
    # fuse is a real overlap, not a coincident face.
    walls = extrude(_rounded(cx, cy, z_deck - deck, span[0], span[1], r_out), height + deck)
    cavity = extrude(_rounded(cx, cy, z_deck, span[0] - 2 * wall, span[1] - 2 * wall, r_out - wall), height + 1)

    r_face = p["spout_boss_face"] / 2
    protrude = p["spout_boss_protrude"]
    x_face = x_in - protrude
    boss = Plane(origin=(x_in + 0.01, cy, zs), z_dir=(-1, 0, 0)) * Cone(
        r_face + protrude + 0.01, r_face, protrude + 0.01, align=(Align.CENTER, Align.CENTER, Align.MIN)
    )
    x_skin = x_out - p["spout_skin"]
    counterbore = _cyl_x(x_face - 1, x_skin, cy, zs, p["spout_counterbore"] / 2)
    through = _cyl_x(x_skin - 0.01, x_out + 1, cy, zs, p["spout_hole"] / 2)

    body = base + walls - cavity + boss - counterbore - through

    corner_magnets = p.get("corner_magnets") or {}
    if corner_magnets.get("enabled", False):
        for cut in corner_magnet_pockets(units, CELL, partial_first, corner_magnets):
            body = body - cut

    frame = {"span": span, "cx": cx, "cy": cy, "r_out": r_out, "z_top": z_top, "wall": wall}
    return body, frame


def _lid(p: dict, f: dict) -> Part:
    span, cx, cy, r_out, wall = f["span"], f["cx"], f["cy"], f["r_out"], f["wall"]
    z_pu = f["z_top"] + p["lid_gap"]          # plate underside
    z_pt = z_pu + p["lid_plate"]              # plate top
    clr, st, sh = p["skirt_clearance"], p["skirt_wall"], p["skirt_height"]

    plate = extrude(_rounded(cx, cy, z_pu, span[0], span[1], r_out), p["lid_plate"])

    sk_w, sk_h = span[0] - 2 * (wall + clr), span[1] - 2 * (wall + clr)
    sk_r = r_out - wall - clr
    z_rim = z_pu - sh
    skirt = extrude(_rounded(cx, cy, z_rim, sk_w, sk_h, sk_r), sh + 0.5)

    # press-fit nubs, one per side, fused BEFORE the pocket is cut so they
    # stop flush at the skirt's inner face (the reference's do; fusing them
    # after the pocket left each one poking 0.5 mm into the cavity at the rim)
    nr, ni = p["nub_radius"], p["nub_inset"]
    for (nx, ny) in (
        (cx - sk_w / 2 + ni, cy), (cx + sk_w / 2 - ni, cy),
        (cx, cy - sk_h / 2 + ni), (cx, cy + sk_h / 2 - ni),
    ):
        skirt += _cyl_z(nx, ny, z_rim, z_pu + 0.5, nr)

    lead = min(p["skirt_chamfer"], st)
    if lead > 1e-6:
        # Lead-in on the contact lip: ONE 45 deg surface that starts
        # `st - lead` outside the skirt's inner face at the rim (the flat
        # land that remains) and flares outward going up -- through the skirt wall AND on through the
        # nubs, exactly as the reference is modeled (an edge chamfer on
        # the skirt alone, with the nubs fused afterwards, left each nub's
        # bottom standing proud of the chamfer plane). The cutter is a
        # 45 deg wedge swept around the pocket outline with the engine's
        # own sweep_rounded() -- the same planes + 45 deg corner cones the
        # reference's face dump shows (OCCT's chamfer() refuses a chamfer
        # this deep, and a tapered extrude gives B-splines). It is cut
        # from the still-solid skirt prism BEFORE the pocket, so its tip
        # line lies inside material and even a full-thickness lead (a
        # knife edge) is an ordinary face/face intersection, not a
        # coincident edge. The pocket's corners are already sharp on our base (the
        # engine's BASE_TOP_RADIUS leaves sk_r < st), so the sweep path is
        # the pocket outline's own sharp-corner rectangle then.
        r_pk = max(sk_r - st, 0.0)        # pocket corner radius (0 = sharp)
        x0 = r_pk + (st - lead)           # wedge tip radius vs pocket corner centre
        h = sh + 1.0                      # plane is ~7 mm outside the 1.9 mm skirt by z_pu
        wedge = make_face(Wire.make_polygon(
            [Vector(x0, 0, 0), Vector(x0 + h, 0, h), Vector(x0 + h, 0, -1), Vector(x0, 0, -1)], close=True))
        cutter = sweep_rounded(wedge, (sk_w - 2 * st - 2 * r_pk, sk_h - 2 * st - 2 * r_pk))
        skirt -= Pos(cx, cy, z_rim) * cutter

    pocket = extrude(_rounded(cx, cy, z_rim - 1, sk_w - 2 * st, sk_h - 2 * st, sk_r - st), sh + 1)
    skirt -= pocket

    z_bb = z_pu - p["boss_depth"]             # boss bottom
    z_wf = z_bb + p["well_floor"]             # well floor
    boss = _cyl_z(cx, cy, z_bb, z_pu + 0.5, p["boss_od"] / 2)
    well = _cyl_z(cx, cy, z_wf, z_pt + 1, p["well_dia"] / 2)

    r_sp = p["spigot_od"] / 2
    spigot = _cyl_z(cx, cy, z_wf - 0.5, z_wf + p["spigot_height"], r_sp)
    spigot = spigot - _thread_groove(cx, cy, z_wf, p["spigot_height"], r_sp, p)
    bore = _cyl_z(cx, cy, z_bb - 1, z_pt + 1, p["spigot_bore"] / 2)

    return plate + skirt + boss - well + spigot - bore


def build(params: dict, print_orientation: bool = True) -> dict[str, Part]:
    """Two printable pieces. `print_orientation=False` leaves the lid
    assembled on the body (for checking against the reference)."""
    p = {**DEFAULTS, **{k: v for k, v in params.items() if k in DEFAULTS}}
    p["units"] = tuple(p["units"])
    p["partial_first"] = tuple(p["partial_first"])
    # nested, not flattened -- see scripts/generate.py's skip_sections
    p["corner_magnets"] = params.get("corner_magnets", {})

    body, frame = _body(p)
    lid = _lid(p, frame)

    if print_orientation:
        # plate-down, floored, parked beside the body
        lid = lid.rotate(Axis((frame["cx"], frame["cy"], 0), (1, 0, 0)), 180)
        bb = lid.bounding_box()
        lid = Pos(frame["span"][0] + 10 - bb.min.X, -bb.min.Y + 0.25, -bb.min.Z) * lid

    body.label = "dispenser_base"
    lid.label = "dispenser_lid"
    return {"dispenser_base": body, "dispenser_lid": lid}


if __name__ == "__main__":
    import sys
    import tomllib

    from build123d import export_step, export_stl

    config = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "config" / "dispenser-1x1.toml"
    with open(config, "rb") as f:
        doc = tomllib.load(f)
    # [corner_magnets] stays nested (matches scripts/generate.py's
    # skip_sections treatment) -- corner_magnet_pockets() reads it as a
    # dict, not flattened top-level keys.
    nested_sections = {"corner_magnets"}
    params: dict = {}
    for section, value in doc.items():
        if section == "meta":
            continue
        if section in nested_sections:
            params[section] = value
        elif isinstance(value, dict):
            params.update(value)
        else:
            params[section] = value

    pieces = build(params)
    outdir = REPO / "dist" / "dev"
    outdir.mkdir(parents=True, exist_ok=True)
    name = config.stem
    for piece_name, part in pieces.items():
        print(f"{piece_name}: faces={len(part.faces())} volume={part.volume:.3f} mm^3")
        export_stl(part, str(outdir / f"{name}__{piece_name}.brep.stl"))
        export_step(part, str(outdir / f"{name}__{piece_name}.step"))
    print(f"wrote {len(pieces)} piece(s) to {outdir}")
