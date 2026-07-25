/**
 * @file keepout_base.scad
 * @brief Gridfinity base primitives with fractional-cell support.
 *
 * Upstream's gridfinityBase() only takes whole cells. Our drawer has a 25 mm
 * half-row at the back (see config/billconch-50mm-v1.toml, filler_y), so
 * blocks need sizes like [3, 1.5]. This file adds that and nothing else.
 *
 * Everything mating-critical -- profile, gap, corner radius -- comes from the
 * vendored engine. Do not redefine those here. See docs/module-architecture.md
 * for why the profile does NOT scale with pitch.
 *
 * DEFINITIONS ONLY: models `include` this file, so any top-level geometry here
 * would render inside every model.
 */

// Depend on the Gridfinity Rebuilt ENGINE directly -- never through GridFlock.
// GridFlock (vendor/gridflock/) is the baseplate layout layer and is a peer of
// this module, not a dependency of it. Only models/baseplate.scad may pull in
// GridFlock; every other model reaches the shared profile through the engine
// here, which is what guarantees blocks and plates mate. See CLAUDE.md.
//
// `include` for standard.scad because we need its CONSTANTS (BASE_PROFILE_HEIGHT,
// BASE_GAP_MM, BASE_TOP_RADIUS). `use` would import modules only -- and note that
// base.scad's own `include <standard.scad>` does NOT propagate through a `use`.
include <../vendor/gridfinity-rebuilt/src/core/standard.scad>
use <../vendor/gridfinity-rebuilt/src/core/base.scad>
use <../vendor/gridfinity-rebuilt/src/helpers/shapes.scad>
use <../vendor/gridfinity-rebuilt/src/helpers/generic-helpers.scad>

/**
 * @brief Billconch cell pitch, in mm.
 * @details Pitch sets cell SPACING only. The Gridfinity profile is fixed in
 *          absolute mm by the engine (BASE_PROFILE, BASE_GAP_MM,
 *          BASE_TOP_RADIUS) and does not scale with this value -- that is
 *          exactly why a 50 mm block still mates with a 50 mm plate.
 */
CELL = [50, 50];

/**
 * @brief Standard bridge height, for reference when picking `deck`.
 * @details Upstream ties its bases together with BASE_BRIDGE_HEIGHT (2.25 mm).
 *          Our deck serves the same structural purpose but is a free parameter.
 */
KEEPOUT_STANDARD_DECK = BASE_BRIDGE_HEIGHT;

/**
 * @brief A list of `n` ones. Empty when n <= 0.
 * @details Guards against OpenSCAD's descending-range behaviour for [0:-1].
 */
function _ones(n) = n <= 0 ? [] : [for (i = [1 : n]) 1];

/**
 * @brief Split a fractional unit count into per-cell fractions.
 * @details 3 -> [1, 1, 1];  1.5 -> [1, 0.5];  0.5 -> [0.5]
 * @param units Positive unit count. May be fractional.
 * @param partial_first Put the partial cell at the low edge instead of the high
 *        edge. The drawer plate's half-row sits at the BACK (north), so which
 *        edge you want depends on how the block is oriented against it.
 * @returns List of cell fractions, summing to `units`.
 */
function cell_split(units, partial_first = false) =
    assert(is_num(units) && units > 0,
        str("cell_split: units must be a positive number, got ", units))
    let(
        full = floor(units + 1e-9),
        frac = units - full
    )
    frac < 1e-9 ? _ones(full)
    : partial_first ? concat([frac], _ones(full))
    : concat(_ones(full), [frac]);

/**
 * @brief Running prefix sum. Returns len(v)+1 items, starting at 0.
 * @details [50, 25] -> [0, 50, 75]
 */
function _cumsum(v, i = 0, acc = 0) =
    i >= len(v) ? [acc] : concat([acc], _cumsum(v, i + 1, acc + v[i]));

/**
 * @brief Gridfinity feet for a (possibly fractional) block, without a deck.
 * @details One base_solid() per cell. Adjacent feet end up BASE_GAP_MM apart,
 *          matching what gridfinityBase() does for whole cells. Origin is the
 *          block's lower-left corner; feet occupy z = [0, BASE_PROFILE_HEIGHT].
 * @param units [x, y] size in cells. May be fractional.
 * @param pitch [x, y] cell pitch in mm.
 * @param partial_first [x, y] booleans -- see cell_split().
 */
module keepout_feet(units, pitch = CELL, partial_first = [false, false]) {
    assert(is_valid_2d(units) && is_positive(units),
        "keepout_feet: units must be a positive 2d vector");
    assert(is_valid_2d(pitch) && is_positive(pitch),
        "keepout_feet: pitch must be a positive 2d vector");

    fx = cell_split(units.x, partial_first.x);
    fy = cell_split(units.y, partial_first.y);
    wx = [for (f = fx) f * pitch.x];
    wy = [for (f = fy) f * pitch.y];
    ox = _cumsum(wx);
    oy = _cumsum(wy);

    for (i = [0 : len(wx) - 1], j = [0 : len(wy) - 1]) {
        // base_solid() requires every side to exceed 2 * BASE_TOP_RADIUS.
        // A half cell at 50 mm pitch is 24.5 mm, well clear of the 7.5 mm floor,
        // but assert so an over-small `units` fails loudly instead of silently
        // producing a malformed foot.
        foot = [wx[i], wy[j]] - BASE_GAP_MM;
        assert(min(foot) > 2 * BASE_TOP_RADIUS,
            str("keepout_feet: cell [", i, ",", j, "] foot ", foot,
                " has a side at or below the ", 2 * BASE_TOP_RADIUS,
                " mm minimum required by base_solid()."));

        translate([ox[i] + wx[i] / 2, oy[j] + wy[j] / 2, 0])
            base_solid(foot);
    }
}

/**
 * @brief Feet plus a solid deck -- the blank canvas to build products on.
 * @details The deck plays the same role as upstream's _base_bridge_solid():
 *          it ties the separated feet into one body and gives a flat top face.
 *          Total height is BASE_PROFILE_HEIGHT + deck.
 * @param units [x, y] size in cells. May be fractional.
 * @param deck Deck thickness in mm. See KEEPOUT_STANDARD_DECK.
 * @param pitch [x, y] cell pitch in mm.
 * @param partial_first [x, y] booleans -- see cell_split().
 */
module keepout_base_block(units, deck = 1.2, pitch = CELL, partial_first = [false, false]) {
    assert(is_num(deck) && deck > 0,
        str("keepout_base_block: deck must be a positive number, got ", deck));

    keepout_feet(units, pitch, partial_first);

    translate([units.x * pitch.x / 2, units.y * pitch.y / 2, BASE_PROFILE_HEIGHT])
        linear_extrude(deck)
            rounded_square(keepout_block_span(units, pitch), BASE_TOP_RADIUS, center = true);
}

/**
 * @brief Outer [x, y] footprint of a block, in mm.
 * @details Cell area less the standard perimeter gap. Products building on top
 *          of a base block should size themselves with this rather than
 *          recomputing units * pitch.
 */
function keepout_block_span(units, pitch = CELL) =
    [units.x * pitch.x, units.y * pitch.y] - BASE_GAP_MM;

/**
 * @brief Z of the base block's top face -- where product geometry starts.
 */
function keepout_deck_top(deck = 1.2) = BASE_PROFILE_HEIGHT + deck;
