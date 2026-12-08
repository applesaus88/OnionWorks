# OnionWorks - dependencies

Two downloads: **OnionWorks-<version>-Mac.zip** (Mac, Apple Silicon) and **OnionWorks-<version>-Windows.zip** (Windows 10/11, 64-bit x64).
Everything in "Comes with the editor" is inside the zip, so nothing has to be installed for the editor itself.

## You need

| What | Why | Notes |
|---|---|---|
| Your own Pikmin 4, version 1.1.1 (base game + update 1.1.1), RomFS extracted | All game maps, objects and data come from your copy | Ryujinx: right-click Pikmin 4 > Extract Data > RomFS (about 11 GB). The editor never ships or sends game files |
| About 20 GB free disk space | The unpacked game + the editor's work files | Chosen in the first-start setup |
| Mac with Apple Silicon (M1 or newer), macOS 13 or newer | Mac build | Intel Macs are not supported |
| or Windows 10 / 11, 64-bit (x64) | Windows build | |

## Optional

| What | Version | What it adds | Without it |
|---|---|---|---|
| Unreal Engine | 4.26 (Epic Games Launcher) | Your own terrain, textures and models, walking-map (nav) bake, light bake | Editing game maps, objects, enemies, treasures, texts, quests, Pikmin stats and caves still works |
| Xcode (Mac only) | with the Metal toolchain | Light bake on a Mac | Maps are built without baked light (the default) |
| Blender | 3.6 or newer | An enemy with its own 3D model | Enemies keep game models |
| An emulator or a Switch | Ryujinx, Eden, Citron, Sudachi, Suyu, yuzu, or a Switch with Atmosphere | The Test button installs the mod there (Help > Setup > "Where should the editor install your mods?"; any folder works too) | Export the mod and install it yourself |
| Ryujinx specifically | any current build | Resetting visited maps in your save, the log reader, the save editor | Use a save that has not visited the changed map |

## Comes with the editor

| Component | Version | Licence | Used for |
|---|---|---|---|
| Electron | 33.4.11 | MIT (Chromium: BSD and others, see licenses/) | The editor window |
| Python (python-build-standalone) | 3.12.14 (build 20260929) | PSF | The editor's backend |
| aiohttp (+ aiohappyeyeballs, aiosignal, attrs, frozenlist, multidict, propcache, yarl, idna, typing_extensions) | 3.13.3 | Apache 2.0 / MIT | Local web server between window and backend |
| NumPy | 2.4.6 | BSD | Terrain, meshes, ground checks |
| SciPy | 1.17.1 (ndimage, sparse, spatial) | BSD | Terrain smoothing, ground doctor |
| Pillow | 10.3.0 | MIT-CMU (HPND) | Textures, object pictures |
| texture2ddecoder | 1.0.6 | MIT | Decoding game textures (BC) for creature skins |
| .NET runtime | 10.0.12 | MIT | Runs uasset-edit and meshexport |
| retoc | 0.1.5 | MIT | Unpacks / packs the game's IoStore containers |
| repak | 0.2.3 | MIT / Apache 2.0 | Reads / writes .pak files (texts, tables) |
| UAssetAPI (in tools/uasset-edit) | bundled build | MIT | Editing game assets |
| CUE4Parse (in tools/meshexport) | bundled build | Apache 2.0 | Exporting game models and textures |
| SkiaSharp (in tools/meshexport) | bundled build | MIT | Texture decoding |
| three.js | r160 | MIT | 3D view |
| exlaunch (extras/source, built into extras/*.nso) | bundled build | GPL-2.0 | Code extras (source included in extras/source) |
| p4kit, apex-framework, the editor | - | own code | - |
| Class field list (data/reflection.json) | game 1.1.1 | made from the game code | Names and types of game settings |
| Switch main.npdm (extras/switch-main.npdm) | game 1.1.1 | the game's permission file with 4 system calls added (no code) | Code extras on a real Switch |

## Only to build the editor package (not for users)

| What | Used by |
|---|---|
| devkitPro (devkitA64) | share/make_extras_module.py (code extras module) |
| .NET SDK 10 | rebuilding uasset-edit / meshexport |
| tools/runtime-src (Mac Python) and tools/runtime-src-win (Windows downloads, checksums checked) | share/make_share.py mac / win |
