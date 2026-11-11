# Derives the icon files of the app from the svg of a version (icon/README.md).
#
#   python3 icon/icon_derive.py icon/20261111/icon.svg
#
# writes beside the svg given:
#   icon-1024.png   rendered by chromium (playwright), transparent background
#   icon.ico        16 24 32 48 64 128 256, for Windows (electron-builder win.icon)
#   icon.icns       16 to 1024 with @2x, for macOS (electron-builder mac.icon), made by iconutil
#   splash.bmp      the icon on the color of the page: what the portable build shows while it
#                   unpacks itself, before any code of the app runs (portable.splashImage)
#
# The svg is drawn in a square viewBox and needs no font, so nothing of it is rewritten (the script
# of electron-template, which this one follows, also turns letters into outlines).

import json, os, re, shutil, subprocess, sys, tempfile

# the playwright module node requires: PLAYWRIGHT_MODULE, else the one node finds
PLAYWRIGHT = os.environ.get("PLAYWRIGHT_MODULE", "playwright")


def png_render(svg_text: str, png_path: str, size: int) -> None:
    svg_sized = re.sub(r'width="\d+" height="\d+"', f'width="{size}" height="{size}"', svg_text, count=1)
    script = f"""
const {{ chromium }} = require({json.dumps(PLAYWRIGHT)});
(async () => {{
  const browser = await chromium.launch();
  const page = await browser.newPage({{ viewport: {{ width: {size}, height: {size} }} }});
  await page.setContent(`<html><body style="margin:0;background:transparent">` + {json.dumps(svg_sized)} + `</body></html>`);
  await page.locator('svg').screenshot({{ path: {json.dumps(png_path)}, omitBackground: true }});
  await browser.close();
}})();
"""
    subprocess.run(["node", "-e", script], check=True)


def main(svg_path: str) -> None:
    from PIL import Image
    folder = os.path.dirname(os.path.abspath(svg_path))
    with open(svg_path, encoding="utf-8") as f:
        svg_text = f.read()
    png_1024 = os.path.join(folder, "icon-1024.png")
    png_render(svg_text, png_1024, 1024)
    image = Image.open(png_1024).convert("RGBA")
    image.save(os.path.join(folder, "icon.ico"), sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    iconset = tempfile.mkdtemp(suffix=".iconset")
    try:
        for size in (16, 32, 128, 256, 512):
            image.resize((size, size), Image.LANCZOS).save(os.path.join(iconset, f"icon_{size}x{size}.png"))
            image.resize((size * 2, size * 2), Image.LANCZOS).save(os.path.join(iconset, f"icon_{size}x{size}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", os.path.join(folder, "icon.icns")], check=True)
    finally:
        shutil.rmtree(iconset)
    splash = Image.new("RGB", (380, 250), (245, 245, 245))
    mark = image.resize((96, 96), Image.LANCZOS)
    splash.paste(mark, ((380 - 96) // 2, (250 - 96) // 2), mark)
    splash.save(os.path.join(folder, "splash.bmp"))
    print("written:", ", ".join(sorted(n for n in os.listdir(folder) if n.startswith(("icon", "splash")))), "in", folder)


if __name__ == "__main__":
    main(sys.argv[1])
