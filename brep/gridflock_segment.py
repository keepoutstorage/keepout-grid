"""
Per-segment geometry, ported from GridFlock's `segment()` (and the
`cell()`/`segment_rectangle()`/`chamfer_triangle()`/numbering it composes).

This does NOT literally reconstruct the source's intersect-then-union
construction (a full-height extrusion of the outer boundary intersected
with a union of padding-cubes + per-cell boxes). That construction is
mathematically equivalent to extruding the outer boundary directly and
subtracting each feature, because the padding cubes and cells exactly tile
the sharp-cornered `size` rectangle with no gaps and no per-cell pocket
extends outside its own cell -- this port uses that simpler, checked-
equivalent construction instead (matches how `keepout_base.base_solid()`
already works: extrude outer boundary, cut features).
"""
from __future__ import annotations

from build123d import (
    Align,
    Cone,
    Cylinder,
    Part,
    Plane,
    Pos,
    Rectangle,
    Rotation,
    Text,
    Vector,
    Wire,
    extrude,
    fillet,
    make_face,
)

from baseplate_cutter import cell_cutter
from gridflock_layout import SegmentPlan, navigate_cell_position


def segment_rectangle_face(size: tuple[float, float], connector: tuple[bool, bool, bool, bool], radius: float):
    """Port of `segment_rectangle()`/`segment_corner()`, restricted to
    `plate_wall_thickness = [0,0,0,0]` (guarded by
    `gridflock_layout.validate_supported`) -- with that locked, every
    corner's bounding offset is the SAME `radius` regardless of
    `connector`; only whether each corner is rounded (ellipse, i.e. a
    circle since the two radii are equal) or left sharp (square, reaching
    the true rectangle corner) depends on `connector`. `connector` is
    (N, E, S, W); a corner is sharp iff either adjoining side is a
    connector (an interior seam between segments -- must NOT be rounded or
    it won't butt flush with the neighboring segment).
    """
    n, e, s, w = connector
    round_sw = not (s or w)
    round_se = not (s or e)
    round_ne = not (n or e)
    round_nw = not (n or w)

    rect = Rectangle(size[0], size[1])
    to_fillet = []
    for v in rect.vertices():
        if v.X < 0 and v.Y < 0 and round_sw:
            to_fillet.append(v)
        elif v.X > 0 and v.Y < 0 and round_se:
            to_fillet.append(v)
        elif v.X > 0 and v.Y > 0 and round_ne:
            to_fillet.append(v)
        elif v.X < 0 and v.Y > 0 and round_nw:
            to_fillet.append(v)
    if to_fillet:
        rect = fillet(to_fillet, radius=radius)
    return rect


def _bevel_triangle_2d(edge_u: float, bevel_sign: float, chamfer: float, z0: float, z_sign: float, margin: float) -> list[tuple[float, float]]:
    """A right triangle (in local (u, z) coordinates) that, when extruded
    along the perpendicular axis and subtracted, cuts a 45 deg wedge at
    u=edge_u starting at z=z0 and penetrating `chamfer` mm toward
    (bevel_sign, z_sign). `margin` extends the triangle well past the true
    cut so the boolean subtraction is robust at the segment's own corners
    (same role as the source's `extend=20` in `chamfer_triangle()`).
    """
    outside = (edge_u - bevel_sign * margin, z0 - z_sign * margin)
    along_u = (edge_u + bevel_sign * chamfer, z0)
    along_z = (edge_u, z0 + z_sign * chamfer)
    return [outside, along_u, along_z]


def _chamfer_wedge(
    direction: str,
    size: tuple[float, float],
    total_height: float,
    chamfer: float,
    is_top: bool,
    margin: float = 20.0,
) -> Part:
    """The solid to subtract for one edge's chamfer. `direction` in
    {"N", "E", "S", "W"}.
    """
    sx, sy = size
    z0 = total_height if is_top else 0.0
    z_sign = -1.0 if is_top else 1.0

    if direction in ("S", "N"):
        edge_u = -sy / 2 if direction == "S" else sy / 2
        bevel_sign = 1.0 if direction == "S" else -1.0
        along_extent = sx
        pts_uz = _bevel_triangle_2d(edge_u, bevel_sign, chamfer, z0, z_sign, margin)
        # (u, z) -> (X=along, Y=u, Z=z); extrude along +X.
        face = make_face(Wire.make_polygon([Vector(0.0, u, z) for u, z in pts_uz], close=True))
        positioned = Pos(-along_extent / 2 - margin, 0, 0) * face
        return extrude(positioned, amount=along_extent + 2 * margin, dir=(1, 0, 0))
    else:
        edge_u = sx / 2 if direction == "E" else -sx / 2
        bevel_sign = -1.0 if direction == "E" else 1.0
        along_extent = sy
        pts_uz = _bevel_triangle_2d(edge_u, bevel_sign, chamfer, z0, z_sign, margin)
        # (u, z) -> (X=u, Y=along, Z=z); extrude along +Y.
        face = make_face(Wire.make_polygon([Vector(u, 0.0, z) for u, z in pts_uz], close=True))
        positioned = Pos(0, -along_extent / 2 - margin, 0) * face
        return extrude(positioned, amount=along_extent + 2 * margin, dir=(0, 1, 0))


def chamfer_cuts(
    size: tuple[float, float],
    total_height: float,
    connector: tuple[bool, bool, bool, bool],
    bottom_chamfer: tuple[float, float, float, float],
    top_chamfer: tuple[float, float, float, float],
) -> list[Part]:
    """All chamfer wedges to subtract from this segment. `connector` and
    `bottom_chamfer`/`top_chamfer` are all (N, E, S, W). A chamfer only
    applies to true plate-boundary edges -- never to an interior seam
    (`connector[dir]`), matching the source's `!connector[direction]` gate.
    """
    dirs = ("N", "E", "S", "W")
    cuts = []
    for i, d in enumerate(dirs):
        if not connector[i]:
            if bottom_chamfer[i] > 0:
                cuts.append(_chamfer_wedge(d, size, total_height, bottom_chamfer[i], is_top=False))
            if top_chamfer[i] > 0:
                cuts.append(_chamfer_wedge(d, size, total_height, top_chamfer[i], is_top=True))
    return cuts


def segment_number_text(
    plan: SegmentPlan,
    cell_dims: tuple[float, float],
    number_depth: float,
    number_size: float,
    number_squeeze_size: float,
    number_font: str,
) -> Part:
    """Engraved segment-number cut, subtracted from the segment's bottom
    face (z=0 upward by number_depth). Port of the `text()` call in
    `segment()`. "Squeeze" narrows the digit when this segment's own
    X-trace has exactly one cell-column -- a pure structural check
    (`len(trace.x) <= 1`), not a measured-text-width one.

    Not held to the parity gate's Hausdorff threshold (see
    scripts/parity_check.py) -- OpenSCAD's and OCCT's font/glyph backends
    won't produce matching geometry even for the same nominal font name.
    Verify this visually, not by mesh diff.
    """
    squeeze = len(plan.trace_x) <= 1
    font_size = number_squeeze_size if squeeze else number_size

    cell0 = navigate_cell_position(cell_dims, plan.size, plan.trace_x, plan.trace_y, plan.padding, (0, 0))
    anchor_x = cell0[0] + cell_dims[0] * plan.trace_x[0] / 2 - (2.95 / 2 if squeeze else 0.0)
    anchor_y = cell0[1] - cell_dims[1] / 2 + 4.0

    label = str(plan.global_segment_index + 1)
    text_sketch = Text(label, font_size, font=number_font, align=(Align.MAX, Align.CENTER))
    # Port of `mirror([0, 1]) rotate([0, 0, 90])`: rotate then mirror across
    # the local X axis (Y -> -Y), matching the source's transform order.
    text_sketch = Rotation(0, 0, 90) * text_sketch
    text_sketch = text_sketch.mirror(Plane.XZ)
    positioned = Pos(anchor_x, anchor_y, 0) * text_sketch
    return extrude(positioned, amount=number_depth)


def floor_magnet_centers(plan: SegmentPlan, cfg: dict) -> list[tuple[float, float, float]]:
    """Four (x, y, magnet_diameter) pocket centers for one segment, in the
    segment's own local frame. Port of `add_floor_magnets.py`'s
    `corner_points()`, but reads seam-vs-outer directly off
    `plan.connector` instead of inferring it from mesh bounds against a
    tolerance -- we already know this exactly, since we built the layout.

    North/South insets/diameters are applied unconditionally (not gated on
    `plan.connector`'s N/S flags): this port's scope guarantees a single Y
    segment (`gridflock_layout.plan_axis_single_or_raise`), so every
    segment's N and S sides are always true plate edges, never a seam --
    exactly the case the original script's world-position check also
    resolves to. East/West DO need the connector check: X can split into
    multiple segments, and a seam-side corner must pull inboard by
    `inner_offset` instead of using the outer `inset_east`/`inset_west`.
    """
    sx, sy = plan.size
    _n, e, _s, w = plan.connector
    x_w = -sx / 2 + (cfg["inner_offset"] if w else cfg["inset_west"])
    x_e = sx / 2 - (cfg["inner_offset"] if e else cfg["inset_east"])
    y_s = -sy / 2 + cfg["inset_south"]
    y_n = sy / 2 - cfg["inset_north"]

    pts = []
    for x in (x_w, x_e):
        for y, dia in ((y_s, cfg["front_magnet_diameter"]), (y_n, cfg["magnet_diameter"])):
            pts.append((x, y, dia))
    return pts


def floor_magnet_pockets(plan: SegmentPlan, cfg: dict, profile_height_raw: float) -> list[Part]:
    """Captive magnet-pocket cuts for one segment. Port of
    `add_floor_magnets.scad`'s `pocket()`: a thin solid `skin` is left below
    each magnet (the steel-facing side) and the segment's own top surface
    remains as the cap above it, so `sealed=true` magnets are fully
    enclosed (insert during a filament pause, then the printer bridges the
    cap closed). `sealed=false` cuts through to the top instead, with a
    chamfered mouth for dropping a magnet in from above.
    """
    skin = cfg.get("skin", 0.4)
    magnet_thickness = cfg.get("magnet_thickness", 2.0)
    depth_clearance = cfg.get("depth_clearance", 0.15)
    diameter_clearance = cfg.get("diameter_clearance", 0.15)
    sealed = cfg.get("sealed", True)
    open_mouth_chamfer = cfg.get("open_mouth_chamfer", 0.4)
    min_cap = cfg.get("min_cap", 0.8)
    plate_height = cfg.get("plate_height", profile_height_raw)

    cavity_bottom = skin
    cavity_h = magnet_thickness + depth_clearance
    cavity_top = cavity_bottom + cavity_h
    if cavity_top + min_cap > plate_height:
        raise ValueError(
            f"floor_magnets: cavity too deep: skin+magnet_thickness+depth_clearance="
            f"{cavity_top} mm leaves less than min_cap={min_cap} mm of cap under a "
            f"{plate_height} mm plate. Reduce magnet_thickness/skin or thicken the plate."
        )

    cuts = []
    for x, y, magnet_dia in floor_magnet_centers(plan, cfg):
        d = magnet_dia + diameter_clearance
        if sealed:
            cuts.append(
                Pos(x, y, cavity_bottom) * Cylinder(d / 2, cavity_h, align=(Align.CENTER, Align.CENTER, Align.MIN))
            )
        else:
            through_h = plate_height - cavity_bottom
            through = Pos(x, y, cavity_bottom) * Cylinder(
                d / 2, through_h, align=(Align.CENTER, Align.CENTER, Align.MIN)
            )
            cone_h = open_mouth_chamfer + 0.01
            cone = Pos(x, y, plate_height - open_mouth_chamfer) * Cone(
                d / 2, d / 2 + open_mouth_chamfer, cone_h, align=(Align.CENTER, Align.CENTER, Align.MIN)
            )
            cuts.append(through + cone)
    return cuts


def build_segment(plan: SegmentPlan, pc, cell_dims: tuple[float, float], profile_height_raw: float, params: dict) -> Part:
    """Assemble one physical segment. `pc` is the
    `gridfinity_baseplate_profile.BaseplateProfileConstants` for the pocket
    cutter. `params` supplies `plate_corner_radius`, `bottom_chamfer`,
    `top_chamfer`, `numbering`, `number_depth`, `number_size`,
    `number_squeeze_size`, `number_font`, and (nested, see
    `floor_magnet_pockets`) `floor_magnets`.
    """
    radius = params.get("plate_corner_radius", 4.0)
    bottom_chamfer = tuple(params.get("bottom_chamfer", [0, 0, 0, 0]))
    top_chamfer = tuple(params.get("top_chamfer", [0, 0, 0, 0]))
    numbering = params.get("numbering", False)

    outline = segment_rectangle_face(plan.size, plan.connector, radius)
    slab = extrude(outline, amount=profile_height_raw)

    pockets = []
    for ix, tx in enumerate(plan.trace_x):
        for iy, ty in enumerate(plan.trace_y):
            cell_size = (tx * cell_dims[0], ty * cell_dims[1])
            center = navigate_cell_position(cell_dims, plan.size, plan.trace_x, plan.trace_y, plan.padding, (ix, iy))
            pockets.append(Pos(center[0], center[1], 0) * cell_cutter(pc, cell_size, profile_height_raw))

    result = slab
    for pocket in pockets:
        result = result - pocket

    for wedge in chamfer_cuts(plan.size, profile_height_raw, plan.connector, bottom_chamfer, top_chamfer):
        result = result - wedge

    if numbering:
        number_depth = params.get("number_depth", 0.5)
        number_size = params.get("number_size", 3.0)
        number_squeeze_size = params.get("number_squeeze_size", 2.0)
        number_font = params.get("number_font", "sans-serif")
        result = result - segment_number_text(plan, cell_dims, number_depth, number_size, number_squeeze_size, number_font)

    floor_magnets_cfg = params.get("floor_magnets", {})
    if floor_magnets_cfg.get("enabled", False):
        for cut in floor_magnet_pockets(plan, floor_magnets_cfg, profile_height_raw):
            result = result - cut

    return result
