# The icons of the app

One folder per build target (`app-target.yaml`, `doc/dmt_impl_build.md#build-targets`), and in it one folder per version, named by its date (`YYYYMMDD`), so the versions line up by time in a file browser (as `electron-template/icon/` keeps the icon of ElectronUtils):

```text
icon/
  icon_derive.py          derives the files of a version from its svg
  db-migration-tool/
    20261111/
      icon.svg            the icon as drawn: a square viewBox 0 0 256 256, shapes only (no font)
      icon-1024.png       rendered from icon.svg, transparent around its tile
      icon.ico            16 to 256: the icon of the Windows executable
      icon.icns           16 to 1024: the icon of the macOS app
      splash.bmp          the icon on the color of the page: shown by the portable build while it
                          unpacks itself
  migration-check/
    20261118/             the same files
  sql2fetchxml/
    20261113/             the same files
  migrationcheck-input/
    20261206/             the same files
  migration-check-exec/
    20261211/             the same files: the icon of the Migration check execution tool (check-exec-rust/),
                          named by its tauri.conf.json, not by app-target.yaml
```

What they draw, each on a dark tile so it reads on any taskbar:

- `db-migration-tool`: a source database (outlined), a target database (filled), and the right-angled line of a migration between them;
- `migration-check`: a source database (outlined) and a target database (filled) side by side, and over them the mark of a check that found them the same;
- `sql2fetchxml`: the letters SQL (outlined; drawn as shapes), the same right-angled line, and the angle brackets of the FetchXML it becomes;
- `migrationcheck-input`: the two databases of the migration check, and over them a pencil: what is checked between them is written here;
- `migration-check-exec`: the two databases of the migration check, and over them the mark of something run (a triangle): the check is run here.

A new version: a new folder `icon/{target}/YYYYMMDD/` with its `icon.svg`, then

```sh
python3 icon/icon_derive.py icon/{target}/YYYYMMDD/icon.svg
```

and the folder named in `app-target.yaml` (`icon: {target}/YYYYMMDD`). Nothing else names an icon: the build gives the executable of the target its `icon.ico` / `icon.icns` and the portable file its `splash.bmp` (`script-build/run-build.js`), and the pages show the svg itself (`frontend/vite.config.mjs`: the cover of the start, the header line). It needs Pillow, `iconutil`, and playwright with chromium (the module named by `PLAYWRIGHT_MODULE`, else the one node finds) to render.
