# Run inside Unreal Editor (enable "Python Editor Script Plugin").
# Output Log:  py "C:/path/ue_export_all.py"      Result: <Project>/AssetExport/
import unreal, os, json, traceback
OUT = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "AssetExport")
FORMATS = {"StaticMesh":"fbx","SkeletalMesh":"fbx","AnimSequence":"fbx","Texture2D":"png","TextureCube":"hdr",
           "TextureRenderTarget2D":"png","SoundWave":"wav","DataTable":"csv","CurveTable":"csv",
           "CurveFloat":"csv","CurveVector":"csv","CurveLinearColor":"csv","World":"fbx"}

def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f: json.dump(data, f, indent=1, default=str)

def export(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    t = unreal.AssetExportTask()
    t.object, t.filename, t.automated, t.prompt, t.replace_identical = obj, path, True, False, True
    if path.endswith(".fbx"):
        o = unreal.FbxExportOption(); o.collision = True; o.level_of_detail = True; t.options = o
    return unreal.Exporter.run_asset_export_task(t) and os.path.exists(path)

def attempt(fn, default=None):
    try: return fn()
    except Exception: return default

def details(a, cls):
    d = {}
    src = attempt(lambda: a.get_editor_property("asset_import_data").extract_filenames())
    if src: d["original_source_files"] = list(src)
    if cls.startswith("MaterialInstance"):
        L = unreal.MaterialEditingLibrary
        for kind, names, get in (("scalar", L.get_scalar_parameter_names, L.get_material_instance_scalar_parameter_value),
                                 ("vector", L.get_vector_parameter_names, L.get_material_instance_vector_parameter_value),
                                 ("texture", L.get_texture_parameter_names, L.get_material_instance_texture_parameter_value)):
            d[kind] = attempt(lambda: {str(n): str(get(a, n)) for n in names(a)})
        d["parent"] = attempt(lambda: a.get_editor_property("parent").get_path_name())
    if cls == "Material":
        d["textures"] = attempt(lambda: [x.get_path_name() for x in unreal.MaterialEditingLibrary.get_used_textures(a)])
    if cls in ("AnimSequence", "AnimMontage"):
        d["seconds"] = attempt(lambda: a.get_play_length())
        d["notifies"] = attempt(lambda: [{"name": str(e.notify_name), "time": unreal.AnimationLibrary.get_anim_notify_event_trigger_time(e)}
                                         for e in unreal.AnimationLibrary.get_animation_notify_events(a)])
    if cls == "PoseAsset":
        d["poses"] = attempt(lambda: [str(n) for n in a.get_pose_names()])
    return d

def main():
    reg = unreal.AssetRegistryHelpers.get_asset_registry(); reg.search_all_assets(True)
    assets = reg.get_assets_by_path("/Game", recursive=True)
    report, levels = [], []
    opts = unreal.AssetRegistryDependencyOptions()
    with unreal.ScopedSlowTask(len(assets), "Exporting assets") as bar:
        bar.make_dialog(True)
        for data in assets:
            if bar.should_cancel(): break
            bar.enter_progress_frame(1)
            pkg, name = str(data.package_name), str(data.asset_name)
            row = {"asset": pkg, "name": name}
            try:
                a = data.get_asset(); cls = a.get_class().get_name(); row["class"] = cls
                rel = pkg.replace("/Game/", "")
                if cls in FORMATS:
                    p = os.path.join(OUT, "converted", cls, rel + "." + FORMATS[cls])
                    ok = export(a, p)
                    if not ok and cls.startswith("Texture"):
                        p = p.rsplit(".", 1)[0] + ".tga"; ok = export(a, p)
                    row["status"] = "converted" if ok else "failed"
                    if cls == "World": levels.append(pkg)
                else:
                    ok = export(a, os.path.join(OUT, "needs_rebuild", cls, rel + ".t3d"))
                    row["status"] = "text_dump" if ok else "details_only"
                row["depends_on"] = [str(x) for x in (reg.get_dependencies(data.package_name, opts) or [])]
                row.update(details(a, cls))
                save_json(os.path.join(OUT, "details", rel + ".json"), row)
            except Exception:
                row["status"] = "error"; row["error"] = traceback.format_exc(limit=2)
            report.append(row)
    # actor placements, so levels can be rebuilt elsewhere
    for pkg in levels:
        def place():
            unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(pkg)
            rows = []
            for x in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
                l, r, s = x.get_actor_location(), x.get_actor_rotation(), x.get_actor_scale3d()
                meshes = [c.static_mesh.get_path_name() for c in x.get_components_by_class(unreal.StaticMeshComponent) if c.static_mesh]
                rows.append({"name": x.get_actor_label(), "class": x.get_class().get_name(), "location_cm": [l.x, l.y, l.z],
                             "rotation_pyr": [r.pitch, r.yaw, r.roll], "scale": [s.x, s.y, s.z], "meshes": meshes})
            save_json(os.path.join(OUT, "levels", pkg.replace("/Game/", "") + ".json"), rows)
        attempt(place)
    save_json(os.path.join(OUT, "manifest.json"), report)
    unreal.log("Done: %d assets -> %s" % (len(report), OUT))
main()
