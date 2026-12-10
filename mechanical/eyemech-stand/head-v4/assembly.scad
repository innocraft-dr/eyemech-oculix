// EyeMech V4. Original EyeMech: Will Cogley / NMRobotics, CC BY-NC-SA 4.0.
// Mesh viewer, mm. Sources: ../build_head_v4.py and original 3MF source offsets.
show_reference=true;
explode=0;
color([.23,.31,.35]) import("assembly/01-carrier.stl");
color([.70,.76,.80]) translate([0,0,explode]) import("assembly/02-hood.stl");
color([.91,.92,.90]) translate([0,-explode,0]) import("assembly/03-eye-mask.stl");
if(show_reference) {
    color([.45,.53,.57]) import("references/part-17.stl");
    color([.92,.93,.91]) import("references/part-1.stl");
    color([.92,.93,.91]) import("references/part-eye-right.stl");
    for(i=[25,29,33,37]) color([.19,.26,.30]) import(str("references/part-",i,".stl"));
}
