// =============================================================================
// add_floor_magnets.scad — post-generation captive floor-magnet pockets
// =============================================================================
// Cuts captive magnet cavities into a SINGLE, already-generated baseplate
// *segment* mesh. Run once per segment. The driver `scripts/add_floor_magnets.py`
// computes the corner positions from the segment geometry and invokes this file
// with the right `-D` parameters; you can also open it directly in OpenSCAD to
// eyeball a pocket layout.
//
// Coordinate frame: the imported segment is expected RECENTRED — centred in X/Y
// with its base sitting on z = 0 (exactly what scripts/pack_plates.py writes for
// each `<name>-<i>.stl`). All `points` are in that same frame.
//
// Captive-by-design: each cavity leaves a thin solid `skin` BELOW the magnet (the
// steel-facing side) and the segment's own top surface remains as a solid cap
// ABOVE it, so the magnet is fully enclosed. Insert the magnets during a filament
// pause at the layer where the cavities are open, then let the printer bridge the
// cap closed. Because the magnets grab steel (not each other), polarity does not
// matter — any magnet, any way up.
// =============================================================================

// ---- Inputs (all overridable with -D) --------------------------------------

// Path to the segment STL to modify (recentred: xy-centred, base at z=0).
segment_file = "";

// Pocket centres as [x, y, diameter] triples, in the recentred segment frame.
// `diameter` is the MAGNET diameter (mm); the printed pocket is larger by
// `diameter_clearance` below. Example: [[80,60,5],[-80,60,5],[80,-60,5],[-80,-60,5]]
points = [];

// Magnet + pocket geometry (mm).
magnet_thickness   = 2.0;    // magnet height (axis vertical, disc lies flat)
skin               = 0.4;    // solid floor left below the magnet, steel side.
                             //   0.4 = 2 layers @ 0.2 mm — reliably captive.
                             //   0.2–0.3 = closer to the steel / stronger hold,
                             //   but risk the magnet punching through. Keep >= 1
                             //   full layer and validate on a coupon.
depth_clearance    = 0.15;   // extra pocket depth over magnet_thickness
diameter_clearance = 0.15;   // added to each point's magnet diameter (slip fit)

// Fully sealed cavity (pause-insert, hidden magnet) vs. open-topped pocket
// (drop the magnet in from above and cap with glue/plug).
sealed             = true;
open_mouth_chamfer = 0.4;    // only used when sealed = false; eases insertion

// Reference only — used for an assertion, not for the cut (the import supplies
// the real top surface, which stays as the cap).
plate_height       = 4.65;
min_cap            = 0.8;    // fail loudly if the cap would be thinner than this

$fn = 64;

// ---- Derived ---------------------------------------------------------------

cavity_bottom = skin;
cavity_h      = magnet_thickness + depth_clearance;
cavity_top    = cavity_bottom + cavity_h;

assert(len(segment_file) > 0,
       "segment_file is empty — pass -D segment_file=\"dist/<name>-<i>.stl\"");
assert(len(points) > 0,
       "points is empty — pass -D points=[[x,y,dia], ...]");
assert(cavity_top + min_cap <= plate_height,
       str("Cavity too deep: skin+magnet+clearance = ", cavity_top,
           " mm leaves < ", min_cap, " mm cap under a ", plate_height,
           " mm plate. Reduce magnet_thickness/skin or thicken the plate."));

// ---- Geometry --------------------------------------------------------------

module pocket(p) {
    d = p[2] + diameter_clearance;
    translate([p[0], p[1], cavity_bottom]) {
        if (sealed) {
            cylinder(d = d, h = cavity_h);
        } else {
            // open to the top so a magnet can be dropped in; chamfered mouth
            union() {
                cylinder(d = d, h = plate_height);            // through the top
                translate([0, 0, plate_height - open_mouth_chamfer])
                    cylinder(d1 = d, d2 = d + 2 * open_mouth_chamfer,
                             h = open_mouth_chamfer + 0.01);
            }
        }
    }
}

difference() {
    import(segment_file, convexity = 10);
    for (p = points) pocket(p);
}
