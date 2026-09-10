"""
build123d port of the engine's generic `sweep_rounded()` helper.

Direct port of `vendor/gridfinity-rebuilt/src/helpers/generic-helpers.scad`'s
`sweep_rounded(size)`: sweep a 2D profile around a rectangle's 4 sides,
producing 4 straight-wall extrusions (one per side, full side length --
corners are NOT shortened) plus 4 quarter-circle corner revolves (90 deg
each, axis through the rectangle's own sharp corner point) of the SAME
profile, unioned. The corner radius this produces varies with height exactly
as the profile's own radial offset does, so every corner is a true
conical/cylindrical B-rep face, not a faceted approximation.

Matches the engine's contract exactly: takes only the profile and the
rectangle size, returns the swept shell -- no inner fill. Callers add their
own fill (block foot and baseplate pocket use different fill-cube formulas;
see `keepout_base.base_solid()` and `baseplate_cutter.baseplate_cutter_solid()`).

Extracted from `keepout_base.base_solid()`'s wall/corner loop, which passed
Phase 1's parity gate (0.0027mm vs. the OpenSCAD reference) -- this is a
pure extraction, not a rewrite; the block-vs-OpenSCAD parity gate it originally passed (parity_check.py, since removed) is what proved it
after any change here.
"""
from __future__ import annotations

import math

from build123d import Axis, Face, Part, Pos, Rotation, extrude, revolve


def sweep_rounded(profile_face: Face, rect_size: tuple[float, float]) -> Part:
    """Sweep `profile_face` (a 2D face built in the world XZ plane, Y=0,
    with local x = radial offset >= 0 and local z = height -- see
    `keepout_base._profile_face()`) around a rectangle of `rect_size`
    centered at the origin.
    """
    w, l = rect_size
    # Same path_points/path_vectors ordering as the engine's sweep_rounded():
    # start top-left, go clockwise (+X along the top, -Y down the right, ...).
    corners = [(-w / 2, l / 2), (w / 2, l / 2), (w / 2, -l / 2), (-w / 2, -l / 2)]
    directions = [(1.0, 0.0), (0.0, -1.0), (-1.0, 0.0), (0.0, 1.0)]
    normals = [(0.0, 1.0), (1.0, 0.0), (0.0, -1.0), (-1.0, 0.0)]
    lengths = [w, l, w, l]

    parts = []
    for i in range(4):
        px, py = corners[i]
        dx, dy = directions[i]
        nx, ny = normals[i]
        angle = math.degrees(math.atan2(ny, nx))
        positioned = Pos(px, py, 0) * Rotation(0, 0, angle) * profile_face
        parts.append(extrude(positioned, amount=lengths[i], dir=(dx, dy, 0)))

    for k in range(4):
        px, py = corners[k]
        nix, niy = normals[(k - 1) % 4]
        start_angle = math.degrees(math.atan2(niy, nix))
        positioned = Pos(px, py, 0) * Rotation(0, 0, start_angle) * profile_face
        # Corners turn clockwise (see walls above); axis direction -Z with a
        # +90 deg sweep gives that same clockwise turn.
        parts.append(revolve(positioned, axis=Axis((px, py, 0), (0, 0, -1)), revolution_arc=90))

    result = parts[0]
    for p in parts[1:]:
        result = result + p
    return result
