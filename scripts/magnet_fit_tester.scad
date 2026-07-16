// =============================================================================
// magnet_fit_tester.scad — "shotgun" tolerance coupon for the floor magnets
// =============================================================================
// Prints a small bar with a ROW of blind magnet pockets, each cut at a
// DIFFERENT diameter clearance. Drop a real magnet into each, feel the fit, and
// read the winning clearance off the raised label. Feed that number back into
// the [floor_magnets] `diameter_clearance` in config/billconch-50mm-v1.toml.
//
// Why this is representative of the real part:
//   * Pocket axis is vertical (Z) and the walls are printed as a vertical
//     cylinder — exactly like the captive pockets in add_floor_magnets.scad,
//     which are cut into the plate the same way (skin on the bed, walls up).
//   * The pocket diameter is computed identically: magnet_diameter + clearance.
//   * Skin thickness here is intentionally thicker (sturdier coupon); skin does
//     NOT affect the radial fit, only how captive/close-to-steel the magnet is.
//
// Print it FLAT, skin on the bed, pockets opening UP — no supports.
// A small ejection hole in each pocket floor lets you push the magnet back out
// with a pin/toothpick.
//
// Render:  OpenSCAD  magnet_fit_tester.scad  ->  export STL
// =============================================================================

// ---- Magnet under test (match config/billconch-50mm-v1.toml) ---------------
magnet_diameter   = 5.0;    // nominal disc diameter (mm)
magnet_thickness  = 2.0;    // disc height (mm) — sets pocket depth

// ---- Clearance sweep -------------------------------------------------------
// One pocket per value. Pocket bore = magnet_diameter + clearance.
// Sweep spans the full bore range 5.00 mm (zero clearance) -> 5.15 mm (current
// production value, known to rattle). That 0.15 mm span divided by 5 = 0.03 mm
// steps; inclusive of both ends that is 6 pockets.
clearances = [0.00, 0.03, 0.06, 0.09, 0.12, 0.15];

// ---- Coupon geometry -------------------------------------------------------
skin        = 1.0;    // solid floor left under each pocket (coupon stiffness)
depth_slop  = 0.00;   // extra pocket depth over magnet_thickness (0 = flush top)
pitch       = 13.0;   // centre-to-centre pocket spacing (mm)
margin      = 7.0;    // material around the outermost pockets (mm)
label_row   = 8.5;    // Y span reserved below the pockets for the labels (mm)
eject_dia   = 1.8;    // ejection hole through the floor (does not touch the fit)

// ---- Label text ------------------------------------------------------------
text_size   = 3.4;
text_h      = 0.6;    // raised text height (mm)
font        = "Liberation Sans:style=Bold";

$fn = 96;

// ---- Derived ---------------------------------------------------------------
n            = len(clearances);
base_thick   = skin + magnet_thickness + depth_slop;
plate_w      = (n - 1) * pitch + 2 * margin;
plate_d      = 2 * margin + label_row;
y_pocket     =  plate_d/2 - margin;                 // pocket-row centre (Y)
y_label      = -plate_d/2 + margin/2 + 1.0;         // label-row centre (Y)
x0           = -(n - 1) * pitch / 2;                // first pocket X

function bore(c) = magnet_diameter + c;
function lbl(c)  = c == 0 ? "0"
                          : str(c > 0 ? "+" : "-", // sign
                                // strip leading 0 -> ".05", ".10" ...
                                let(a = abs(c))
                                a < 1 ? str(".", floor(a*100 + 0.5) < 10
                                                 ? str("0", floor(a*100 + 0.5))
                                                 : floor(a*100 + 0.5))
                                      : str(a));

module pocket(cx, c) {
    translate([cx, y_pocket, skin])
        cylinder(d = bore(c), h = magnet_thickness + depth_slop + 0.1);
    // ejection hole straight through the floor
    translate([cx, y_pocket, -0.1])
        cylinder(d = eject_dia, h = skin + 0.2);
}

difference() {
    // base bar with rounded ends
    linear_extrude(base_thick)
        offset(r = 3) offset(r = -3)
            square([plate_w, plate_d], center = true);

    for (i = [0:n-1]) pocket(x0 + i*pitch, clearances[i]);
}

// raised labels under each pocket + a title
for (i = [0:n-1])
    translate([x0 + i*pitch, y_label, base_thick])
        linear_extrude(text_h)
            text(lbl(clearances[i]), size = text_size, font = font,
                 halign = "center", valign = "center");

// title along the top edge
translate([0, plate_d/2 - 2.6, base_thick])
    linear_extrude(text_h)
        text(str("MAG ", magnet_diameter, "x", magnet_thickness, "  clr(mm)"),
             size = 2.6, font = font, halign = "center", valign = "center");
