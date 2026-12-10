// V5 mesh assembly, mm. Original EyeMech: Will Cogley / NMRobotics.
// CC BY-NC-SA 4.0. Geometry source: ../build_head_v5.py.
show_reference=true;
explode=0;
color([.22,.30,.34]) import("assembly/01-carrier.stl");
color([.74,.80,.83]) translate([0,0,explode]) import("assembly/02-hood.stl");
color([.91,.93,.91]) translate([0,-explode/2,0]) import("assembly/03-eye-mask.stl");
if(show_reference) {
    color([.45,.53,.57]) import("references/part-17.stl");
    color([.92,.93,.91]) import("references/part-1.stl");
    color([.92,.93,.91]) import("references/part-eye-right.stl");
    for(i=[25,29,33,37]) color([.19,.26,.30]) import(str("references/part-",i,".stl"));
    color([.1,.55,.43]) translate([-32,68,8]) cube([64,28,1.6]);
}
