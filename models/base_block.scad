/**
 * @file base_block.scad
 * @brief A blank Gridfinity base block -- feet plus a flat deck.
 *
 * This is the platform you build products on: drop it into the baseplate and
 * model whatever you want on top of the deck. Supports fractional sizes such
 * as [3, 1.5] so a block can span the drawer plate's rear half-row.
 *
 * Render:  uv run scripts/generate.py config/block-3x1.5.toml
 */
include <../modules/keepout_base.scad>

/* [Grid] */
// Block size in cells. May be fractional (e.g. [3, 1.5]).
units = [3, 1.5];
// Put the partial cell at the low edge instead of the high edge, per axis.
partial_first = [false, false];

/* [Body] */
// Deck thickness in mm. Upstream's equivalent bridge is 2.25 mm.
deck = 1.2;

/* [Hidden] */
$fa = 4;
$fs = 0.25;

keepout_base_block(units, deck, CELL, partial_first);
