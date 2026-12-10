// EyeMech epsilon 3.2 / Genesis Thulium 350D — V2, mm.
// Viewer for generated STL meshes. Geometry source: build_adapter_v2.py.
// Replaces the side-mounted V1 cradle; archive: adapter-concept-v1.scad.
// PROTOTYPE: physical fit, moving clearances and hardware still to check.
// part = assembly | adapter | gauge | socket | spacer
part="assembly";
show_frame=true;
explode=0;
if(part=="adapter") import("v2/adapter-spider-v2-FIT-PROTOTYPE.stl");
else if(part=="gauge") import("v2/base-hole-gauge-v2.stl");
else if(part=="socket") import("v2/socket-12mm-FIT-PROTOTYPE.stl");
else if(part=="spacer") import("v2/core-spacer-6mm-FIT-PROTOTYPE.stl");
else if(part=="assembly") {
    color("steelblue") import("v2/adapter-spider-v2-FIT-PROTOTYPE.stl");
    translate([0,0,-15-explode]) color("slategray") import("v2/socket-12mm-FIT-PROTOTYPE.stl");
    translate([0,0,-6-explode]) color("silver") import("v2/core-spacer-6mm-FIT-PROTOTYPE.stl");
    // Schematic METAL core: nominal 5/8 OD, 6 mm REPORTED THREADED length.
    // Actual overall height/flange remains to be measured; no threads modeled.
    translate([0,0,-12-explode]) color("gold") difference() {
        cylinder(d=15.875,h=6,$fn=96);
        translate([0,0,-.1]) cylinder(d=9.525,h=6.2,$fn=96);
    }
    if(show_frame) translate([-72.7000046,-40.6429755,28+explode])
        color([.6,.65,.7,.45]) import("references/original-frame.stl");
} else assert(false,"Unknown part");
