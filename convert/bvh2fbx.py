# BVH -> FBX with a simple box mannequin. Needs Blender:  blender -b -P bvh2fbx.py -- in.bvh out.fbx   (or python with `pip install bpy`)
import bpy, sys, mathutils
src, dst = sys.argv[-2:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_anim.bvh(filepath=src, axis_up='Z', axis_forward='Y', global_scale=0.01, update_scene_fps=True, update_scene_duration=True)
rig = bpy.context.object
sc = bpy.context.scene
sc.frame_start, sc.frame_end = map(int, rig.animation_data.action.frame_range)
verts, faces, groups = [], [], {}
for bone in rig.data.bones:
    for child in bone.children:
        a, b = bone.head_local, child.head_local; d = b - a
        if d.length < 0.005: continue
        u = d.orthogonal().normalized() * min(0.05, d.length * 0.18); v = d.normalized().cross(u)
        n = len(verts)
        verts += [p + q for p in (a, b) for q in (u, v, -u, -v)]
        faces += [[n+i, n+(i+1)%4, n+4+(i+1)%4, n+4+i] for i in range(4)] + [[n+3, n+2, n+1, n], [n+4, n+5, n+6, n+7]]
        groups.setdefault(bone.name, []).extend(range(n, n + 8))
me = bpy.data.meshes.new('Mannequin'); me.from_pydata(verts, [], faces)
ob = bpy.data.objects.new('Mannequin', me); bpy.context.collection.objects.link(ob)
for name, ids in groups.items(): ob.vertex_groups.new(name=name).add(ids, 1.0, 'REPLACE')
ob.parent = rig; ob.modifiers.new('Armature', 'ARMATURE').object = rig
bpy.ops.export_scene.fbx(filepath=dst, add_leaf_bones=False, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)
print('WROTE', dst)
