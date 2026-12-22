"""Batch GLB -> FBX in one Blender session. argv[1]: folder, converted in place."""
import os, sys, pathlib, bpy
for src in pathlib.Path(sys.argv[1]).rglob('*.glb'):
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.render.fps = 30
        bpy.ops.import_scene.gltf(filepath=str(src))
        shapes = {p.custom_shape for o in bpy.data.objects if o.type == 'ARMATURE' for p in o.pose.bones if p.custom_shape}
        for s in shapes: bpy.data.objects.remove(s)      # importer's bone widgets
        acts = [a.frame_range for a in bpy.data.actions]
        if acts: bpy.context.scene.frame_start, bpy.context.scene.frame_end = int(min(a[0] for a in acts)), int(max(a[1] for a in acts))
        # characters stay mesh+rig; clips are exported as their own files
        bpy.ops.export_scene.fbx(filepath=str(src.with_suffix('.fbx')), add_leaf_bones=False, path_mode='COPY', embed_textures=True,
                                 bake_anim='Animations' in src.parts,
                                 bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)
    except Exception as e: print('FBX failed', src.name, e)
sys.stdout.flush(); os._exit(0)   # bpy can segfault on normal exit
