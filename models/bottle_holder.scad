/**
 * @file bottle_holder.scad
 * @brief Bottle holder built on a base block.
 *
 * ############################################################################
 * # PLACEHOLDER DIMENSIONS -- NOT PRINTABLE AS-IS.                           #
 * # bottle_d / body_height / bottle_count have never been measured against a #
 * # real bottle. Measure first, then set them in the config.                  #
 * ############################################################################
 *
 * This file exists to demonstrate the layering: a product is a base block plus
 * its own top geometry. Note what is absent -- no profile constants, no
 * clearances, no corner radii. Those live in the engine and are reached only
 * through modules/keepout_base.scad, which is why this mates with the
 * baseplate without anything to keep in sync.
 */
include <../modules/keepout_base.scad>

/* [Grid] */
// Block size in cells. May be fractional.
units = [3, 1.5];
// Which edge the partial cell lands on, per axis.
partial_first = [false, false];

/* [Body] */
// Deck thickness in mm.
deck = 1.2;
// Height of the holder body above the deck. PLACEHOLDER.
body_height = 60;
// Solid material left under each pocket. PLACEHOLDER.
pocket_floor = 1.6;

/* [Bottles] */
// Pocket diameter in mm -- bottle diameter plus fit clearance. PLACEHOLDER.
bottle_d = 70;
// Number of pockets, evenly spaced along X. PLACEHOLDER.
bottle_count = 2;

/* [Hidden] */
$fa = 4;
$fs = 0.25;

span = keepout_block_span(units, CELL);
deck_top = keepout_deck_top(deck);

// Fail loudly rather than silently producing a holder with no side wall left.
assert(bottle_d < span.y,
    str("bottle_holder: bottle_d (", bottle_d, ") must be less than the block's ",
        span.y, " mm depth."));
assert(bottle_d < span.x / bottle_count,
    str("bottle_holder: ", bottle_count, " pockets of ", bottle_d,
        " mm do not fit across ", span.x, " mm."));

keepout_base_block(units, deck, CELL, partial_first);

translate([units.x * CELL.x / 2, units.y * CELL.y / 2, deck_top])
difference() {
    linear_extrude(body_height)
        rounded_square(span, BASE_TOP_RADIUS, center = true);

    for (i = [0 : bottle_count - 1])
        translate([-span.x / 2 + span.x * (i + 0.5) / bottle_count, 0, pocket_floor])
            cylinder(h = body_height, d = bottle_d);
}
