"""
build123d port of the engine's baseplate pocket cutter.

Port of `baseplate_cutter()` / `_baseplate_cutter_polygon()` in
`vendor/gridfinity-rebuilt/src/core/gridfinity-baseplate.scad` -- the
negative (socket) a Gridfinity bin's foot presses into. Structurally the
same `sweep_rounded()`-based construction as the block foot
(`keepout_base.base_solid()`), but a different profile and a different
inner-fill-cube formula -- the two are NOT interchangeable, only the
wall/corner sweep mechanism (brep/sweep_rounded.py) is shared.

Z-placement: GridFlock's `cutter()` (vendor/gridflock/gridflock.scad) wraps
this in height/offset math that depends on `_extra_height`, `solid_base`,
and `top_slice`. This port only supports the case those are all locked at
their production-config defaults (0 / false -- see
`gridflock_layout.validate_supported`), which the offset below is derived
for: with those locked, GridFlock's two nested z-translates
(`_profile_height_raw - cutter_height` and `cutter_height - BASEPLATE_HEIGHT`)
algebraically collapse to a single constant `profile_height_raw -
baseplate_height` (the `cutter_height` terms cancel), landing the pocket's
top face exactly flush with the cell box's top face. If `top_slice`,
`solid_base`, or stacked printing are ever supported, this offset needs
re-deriving from `cutter()`'s full branch logic -- don't reuse it blindly.
"""
from __future__ import annotations

from build123d import Align, Box, Face, Part, Pos, Vector, Wire, make_face

from gridfinity_baseplate_profile import BaseplateProfileConstants
from sweep_rounded import sweep_rounded


def _cutter_polygon_points(
    pc: BaseplateProfileConstants, height: float
) -> list[tuple[float, float]]:
    """Port of `_baseplate_cutter_polygon(height)`."""
    clearance_height = height - pc.baseplate_profile[3][1]
    if clearance_height <= 0:
        raise ValueError(f"baseplate cutter height {height} too short (must exceed profile height)")
    translated = [(r + pc.baseplate_inner_radius, z + clearance_height) for r, z in pc.baseplate_profile]
    return translated + [(0.0, height), (0.0, 0.0), (translated[0][0], 0.0)]


def _cutter_face(pc: BaseplateProfileConstants, height: float) -> Face:
    pts = _cutter_polygon_points(pc, height)
    wire = Wire.make_polygon([Vector(r, 0.0, z) for r, z in pts], close=True)
    return make_face(wire)


def baseplate_cutter_solid(
    pc: BaseplateProfileConstants, size: tuple[float, float], height: float | None = None
) -> Part:
    """The negative of a single baseplate pocket, spanning local z = [0, height].
    Port of `baseplate_cutter(size, height)`.
    """
    height = pc.baseplate_height if height is None else height
    if min(size) <= pc.baseplate_outer_diameter:
        raise ValueError(
            f"baseplate_cutter_solid: size {size} must exceed "
            f"{pc.baseplate_outer_diameter} mm per side (BASEPLATE_OUTER_DIAMETER)"
        )

    inner_dimensions = (size[0] - pc.baseplate_outer_diameter, size[1] - pc.baseplate_outer_diameter)
    delta = pc.baseplate_inner_diameter - pc.baseplate_outer_diameter
    inner_size = (size[0] + delta, size[1] + delta)
    cube_dimensions = (inner_size[0] - pc.baseplate_inner_radius, inner_size[1] - pc.baseplate_inner_radius)

    face = _cutter_face(pc, height)
    shell = sweep_rounded(face, inner_dimensions)
    cube = Box(cube_dimensions[0], cube_dimensions[1], height, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return shell + cube


def cell_cutter(
    pc: BaseplateProfileConstants, size: tuple[float, float], profile_height_raw: float
) -> Part:
    """The pocket to subtract from a single cell's box, positioned so its top
    face is flush with the cell box's top (z = profile_height_raw). Only
    valid when `_extra_height`/`solid_base`/`top_slice` are all at their
    locked defaults -- see this module's docstring.
    """
    solid = baseplate_cutter_solid(pc, size)
    z_offset = profile_height_raw - pc.baseplate_height
    return Pos(0, 0, z_offset) * solid
