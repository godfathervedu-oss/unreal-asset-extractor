# Unreal asset extractor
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
