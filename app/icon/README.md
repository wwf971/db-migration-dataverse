# The icon of db-migration-tool

One folder per version, named by its date (`YYYYMMDD`), so the versions line up by time in a file browser (as `electron-template/icon/` keeps the icon of ElectronUtils):

```text
icon/
  icon_derive.py          derives the files of a version from its svg
  20261111/
    icon.svg              the icon as drawn: a square viewBox 0 0 256 256, shapes only (no font)
    icon-1024.png         rendered from icon.svg, transparent around its tile
    icon.ico              16 to 256, Windows (build-script/electron-builder-*-win.json, win.icon)
    icon.icns             16 to 1024, macOS (build-script/electron-builder-dir-mac.json, mac.icon)
    splash.bmp            the icon on the color of the page: shown by the portable build while it
                          unpacks itself (build-script/electron-builder-single-win.json, portable.splashImage, a path from app/)
```

What it draws: a source database (outlined), a target database (filled), and the right-angled line of a migration between them, on a dark tile so it reads on any taskbar.

A new version: a new folder `icon/YYYYMMDD/` with its `icon.svg`, then

```sh
python3 icon/icon_derive.py icon/YYYYMMDD/icon.svg
```

and the folder name changed in the three `build-script/electron-builder-*.json` (`"icon": "../icon/YYYYMMDD/icon.ico"`, `.icns` for mac) and in `frontend/vite.config.mjs` (`ICON_DIR`: the cover of the start and the header line show the svg itself). It needs Pillow, `iconutil`, and playwright with chromium (the module named by `PLAYWRIGHT_MODULE`, else the one node finds) to render.
