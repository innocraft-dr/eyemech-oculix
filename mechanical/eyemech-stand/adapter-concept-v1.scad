// EyeMech epsilon 3.2 -> Genesis stand, concept v0.1, units mm.
// MEASURED: fixed frame from user's MG90s A/B 3MF, object 17.
// Frame 145.4 x 95 x 15.891; side rail thickness 6.
// Side bores: diameter 4.6, pitch 16.81667, axis 3.90012 above frame bottom.
// PROVISIONAL: printed clearances, motion envelope, mass/CG, stand thread,
// and ALL dimensions of the purchased metal nut. Confirm before printing assembly.
// The 3/8 thread is METAL; no thread is printed by this file.
// part: assembly | cradle | socket | side_gauge | nut_gauge | front_concept
part = "assembly";
$fn = 64;

frame_width = 145.4;
frame_depth = 95;
frame_bottom = 26;              // provisional: 20 mm above carrier deck
rail_hole_z = 3.90012;
rail_hole_y = [-24.68333, -7.86666, 8.95];
side_gap = 0.35;                // each side; use shims to avoid bending original frame
ear_thickness = 6;
plate_width = 160;
plate_depth = 104;
plate_thickness = 6;
m4_clearance = 4.4;
nut_af = 16;                   // PLACEHOLDER: measure actual 3/8-16 metal nut
nut_thickness = 8;             // PLACEHOLDER: measure actual metal nut
nut_clearance = 0.3;
socket_lip = 3;
socket_height = nut_thickness + nut_clearance + socket_lip;
socket_width = 46;
stand_passage = 10.2;          // clearance only, NOT a thread
socket_bolt_pitch = 30;
show_reference = true;

module rounded_plate(w,d,h,r=4) {
    linear_extrude(h) offset(r=r)
        square([w-2*r,d-2*r],center=true);
}
module vertical_bore(x,y,z,h,d=m4_clearance) {
    translate([x,y,z]) cylinder(h=h,d=d);
}
module cradle() {
    difference() {
        union() {
            rounded_plate(plate_width,plate_depth,plate_thickness);
            for (s=[-1,1]) {
                // Integral ears: two outer holes used for bolts; middle is optional.
                translate([s*(frame_width/2+side_gap+ear_thickness/2),-7.86666,
                           (plate_thickness+frame_bottom+10)/2])
                    cube([ear_thickness,51,frame_bottom+10-plate_thickness],center=true);
                // Support only the fixed outer rail, clear of pivot snap features.
                translate([s*(frame_width/2+side_gap-2.7),-7.86666,frame_bottom-1.5])
                    cube([5.6,51,3],center=true);
            }
        }
        // Access windows under the mechanism; center beam retains stand socket.
        for (s=[-1,1]) translate([s*38,0,-0.1])
            rounded_plate(36,64,plate_thickness+0.2,3);
        for (s=[-1,1], y=rail_hole_y)
            translate([s*(frame_width/2+side_gap+ear_thickness/2),y,frame_bottom+rail_hole_z])
                rotate([0,90,0]) cylinder(h=ear_thickness+2,d=m4_clearance,center=true);
        for (x=[-socket_bolt_pitch/2,socket_bolt_pitch/2],y=[-socket_bolt_pitch/2,socket_bolt_pitch/2])
            vertical_bore(x,y,-0.1,plate_thickness+0.2);
        vertical_bore(0,0,-0.1,plate_thickness+0.2,stand_passage);
    }
}
module socket() {
    difference() {
        rounded_plate(socket_width,socket_width,socket_height,4);
        // Hex recess opens upwards; carrier deck closes and captures the nut.
        translate([0,0,socket_lip])
            cylinder(h=socket_height,d=(nut_af+nut_clearance)/cos(30),$fn=6);
        vertical_bore(0,0,-0.1,socket_height+0.2,stand_passage);
        for (x=[-socket_bolt_pitch/2,socket_bolt_pitch/2],y=[-socket_bolt_pitch/2,socket_bolt_pitch/2]) {
            vertical_bore(x,y,-0.1,socket_height+0.2);
            // Underside pockets for four M4 hex nuts. Check actual nut dimensions.
            translate([x,y,-0.1]) cylinder(h=3.6,d=7.3/cos(30),$fn=6);
        }
    }
}
module side_gauge() {
    difference() {
        rounded_plate(48,12,3,2);
        for(x=[-16.81667,0,16.81667]) vertical_bore(x,0,-0.1,3.2);
    }
}
module nut_gauge() {
    difference() {
        rounded_plate(30,30,socket_height,3);
        translate([0,0,socket_lip])
            cylinder(h=socket_height,d=(nut_af+nut_clearance)/cos(30),$fn=6);
        vertical_bore(0,0,-0.1,socket_height+0.2,stand_passage);
    }
}
module front_concept() {
    // Separate facade concept only. Its enclosure fasteners are not designed yet.
    // Front aperture leaves the moving camera/eyes unobstructed in this sketch;
    // verify the complete camera field and moving eyelid envelope on the real unit.
    difference() {
        rounded_plate(176,92,2.4,12);
        translate([0,-6,-0.1]) rounded_plate(134,62,2.6,20);
    }
}

if(part=="cradle") cradle();
else if(part=="socket") socket();
else if(part=="side_gauge") side_gauge();
else if(part=="nut_gauge") nut_gauge();
else if(part=="front_concept") front_concept();
else if(part=="assembly") {
    color("steelblue") cradle();
    translate([0,0,-socket_height]) color("silver") socket();
    if(show_reference)
        translate([-frame_width/2,-frame_depth/2,frame_bottom])
            color([.75,.75,.75,.65]) import("references/original-frame.stl");
} else assert(false,"Unknown part");

echo("CONCEPT v0.1: metal thread profile, nut dimensions, full moving assembly and load NOT verified.");
