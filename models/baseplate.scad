/**
 * @file baseplate.scad
 * @brief The Billconch baseplate -- our wrapper around GridFlock.
 *
 * THIS IS THE ONLY FILE IN THE PROJECT THAT DEPENDS ON GRIDFLOCK.
 *
 * GridFlock (vendor/gridflock/gridflock.scad) is the baseplate LAYOUT engine:
 * fractional-cell fillers, per-edge padding, segmentation, connectors, magnets.
 * Reimplementing it would be a large, pointless effort, so the baseplate simply
 * delegates to it. Every GridFlock parameter arrives as an OpenSCAD `-D` flag
 * from the config TOML (scripts/generate.py flattens the config), so there is
 * nothing to pass through here -- including the file renders the plate.
 *
 * GridFlock in turn uses the Gridfinity Rebuilt engine for the actual recess
 * profile. Our blocks/bins use that SAME engine directly (via
 * modules/keepout_base.scad), never through GridFlock -- which is why a block
 * mates with this plate by construction. See docs/module-architecture.md.
 *
 * Requires the puzzle-connector paths to have been extracted first
 * (`just setup`, or the `baseplate` recipe which depends on it). That step is a
 * GridFlock-specific concern and is owned by the baseplate pipeline, not by the
 * generic generator.
 *
 * Render:  just baseplate           (or)  just generate
 */
include <../vendor/gridflock/gridflock.scad>
