// EyeMech epsilon 3.2 V3. Mesh assembly viewer; source: ../build_head_v3.py.
// Units mm. Printed part files are separately oriented for the print bed.
// Original EyeMech: Will Cogley / NMRobotics, CC BY-NC-SA 4.0.
explode=0;
show_frame=true;
show_adapter=true;
color([.29,.38,.44]) import("assembly/01-carrier.stl");
translate([0,0,explode]) color([.85,.89,.90]) import("assembly/02-hood.stl");
translate([0,-explode/3,0]) color([.20,.27,.33]) import("assembly/03-visor.stl");
if(show_frame) translate([-72.7000046,-40.6429755,3])
    color([.5,.56,.6]) import("../references/original-frame.stl");
if(show_adapter) translate([0,0,-28])
    color([.12,.56,.72]) import("../v2/adapter-spider-v2-FIT-PROTOTYPE.stl");
// Simplified PCB outline only; connector positions and mounting holes are not modeled.
translate([-32,68,8]) color([.11,.63,.49]) cube([64,28,1.6]);
