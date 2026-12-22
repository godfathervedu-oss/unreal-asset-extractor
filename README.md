# Unreal asset extractor

## What converts now
| Content | Output | How far it is checked |
|---|---|---|
| UE5 static meshes (guns, props) | GLB, FBX with bpy | A public UE5 project: 11 converted; shape not compared with Unreal |
| UE5 skeletal meshes with skin weights | GLB, FBX | Same project: 2 converted; deformation not visually checked |
| UE5 and UE4 animations | GLB (with box figure), FBX | UE5: 68 clips converted, 2 failed |
| Ragdoll (PhysicsAsset), montages, material instances, Blueprints, level actors | JSON property dumps in `Analysis/` | Values not verified; UE 5.4+ only |

Not converted: Niagara effects, Blueprint and animation graph logic, motion matching, materials' node graphs, packaged games.
UE4 mesh conversion is unverified. FBX export of large projects can take many minutes.

## On a phone
- Sort and convert to GLB in the browser: https://godfathervedu-oss.github.io/unreal-asset-extractor/
- Full conversion (GLB/FBX): https://colab.research.google.com/github/godfathervedu-oss/unreal-asset-extractor/blob/main/colab.ipynb

`Reports/all/coverage.json` shows how many animations were found and converted; `manifest.json` lists each failure.

## Start here: full pipeline (UE4 and UE5)
    pip install pyooz numpy pillow        # plus bpy==4.2.0 on Python 3.11 for FBX
    python extract.py --ui                # web page at http://127.0.0.1:8765
    python extract.py project.zip out.zip --json
Output: `Converted/`, `Already_Portable/`, `Raw_Data/` (unpacked, not yet converted), `Needs_Unreal/`, `Reports/`, `Tools/`.
UE5 meshes, animations, ragdolls and Blueprint logic are not converted by this pipeline.
1. Open `index.html` (Chrome or Edge is best; needs internet once for zip.js). Drop your project zip and save the sorted zip.
2. In Unreal Editor, enable *Python Editor Script Plugin*, then in the Output Log run `py "path/to/ue_export_all.py"`. Results go to `<Project>/AssetExport/`.

## Limits
- The browser does not convert meshes or animations. Recovery only finds uncompressed PNG/WAV data.
- Asset types are detected by a heuristic, so some may be mislabelled.
- Blueprint, Niagara and material graphs do not convert; you get text dumps and details for rebuilding.
- The Unreal script has not yet been run against a real editor.
- Check marketplace and Epic content licences before using assets in another engine.

## Command line and AI agents
`npm install`, then `node cli.mjs project.zip out.zip`. See `AGENTS.md`.

## Tested (browser logic run in Node) on public UE projects
| Project | Files sorted | PNG/WAV recovered |
|---|---|---|
| tomlooman/StealthGameUdemy (UE4) | 133 | 118 |
| QianMo/UE4-Battery-Collector (UE4) | 119 | 96 |
| Silvertooth98/ThirdPersonTemplate-UE5 (UE5) | 43 | 0 |

Many recovered images are small editor thumbnails, not source textures.

## UE4 animation to FBX, without Unreal
    python3 convert/anim2bvh.py project.zip out/          # skeleton + AnimSequence -> BVH (plain Python)
    pip install bpy==4.2.0                                # needs Python 3.11
    python convert/bvh2fbx.py -- out/Run.bvh out/Run.fbx  # FBX with a box mannequin

Checked on 14 animations from two public UE4 projects: all converted, re-imported into Blender, and kept bone lengths.
Not compared side by side with Unreal. UE4 uncooked assets only (not UE5 or packaged games). 30 fps is assumed.
The mannequin is box geometry built from the bones; the original skinned character mesh is not extracted.
Epic's mannequin, starter pack and Game Animation Sample content is licensed for Unreal Engine only.
