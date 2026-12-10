# OnionWorks

A level editor for Pikmin 4 (version 1.1.1). Edit the game's maps or build new ones and test them as a mod, on an emulator or a Switch.

## Download

Get the newest version under **Releases** on the right of this page:

- **Mac:** `OnionWorks-<version>-Mac.zip`
- **Windows:** `OnionWorks-<version>-Windows.zip`

Unzip it and start OnionWorks.

- **Mac:** the first time, right-click OnionWorks and choose **Open**.
- **Windows:** if SmartScreen appears, click **More info**, then **Run anyway**.

This is a beta: please report problems on the [Pikmin 4 Modding Discord server](https://discord.gg/B3C9xsSHeC).

## What you need

The files of your own Pikmin 4, version 1.1.1. OnionWorks never comes with game files and never sends them anywhere. The setup screen in the editor shows where to point it.
Also have Unreal Engine 4.26 to model terrain and edit pikmin paths.

## Source code

This repository holds the editor's code:

- `map-editor/backend` - the Python backend (unpacking, map building, mod export)
- `map-editor/ui` - the editor window (JavaScript, three.js)
- `map-editor/app` - the Electron shell
- `map-editor/extras/source` - the code extras (built on exlaunch, GPL-2.0)
- `p4kit` - helper code the editor uses
- `data/reflection.json` - names and types of the game's settings

The bundled Python, Electron and tools are not in the repository, only in the downloads. Easiest way to run your own changes: download a release, then replace its `OnionWorks/map-editor` folder with the one from here.

## Licence

OnionWorks is free software under the GNU General Public License v3.0 (see `LICENSE`). The code extras in `map-editor/extras/source` are built on exlaunch and stay under GPL-2.0.

## Credits

OnionWorks made by\
Piook8\
Applesaus88\
K

Based on [Dandori Desktop](https://github.com/Chagrilled/P4-DandoriDesktop) by Noodl/Chagrilled

Icon/logo made by epicwade123128

[Pikmin 4 Modding Discord server](https://discord.gg/B3C9xsSHeC)

The licences of the tools and libraries OnionWorks uses are in `THIRD_PARTY_LICENSES.txt` inside each download.

Pikmin is a trademark of Nintendo. OnionWorks is a free fan project, not made or endorsed by Nintendo. It contains no game files: it works with your own copy of Pikmin 4.


## AI disclosure

Designed and tested by Piook8, Applesaus88 and K; much of the code was written with the AI assistant Claude.
