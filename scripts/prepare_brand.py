"""Deterministic brand derivatives. Tooling: Pillow, fonttools, brotli.

Run with a user-supplied PNG; no logo generation or vector tracing is performed.
"""

import argparse
import json
import re
import shutil
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend/public/brand"
MODULES = ROOT / "frontend/node_modules"
ICONS = {
    "LoaderCircle": "spinner",
    "Menu": "menu-burger",
    "Moon": "moon",
    "PanelLeftClose": "angle-left",
    "PanelLeftOpen": "angle-right",
    "Sun": "sun",
    "X": "cross",
    "Database": "database",
    "FlaskConical": "flask",
    "ListTodo": "list-check",
    "WandSparkles": "magic-wand",
    "Boxes": "cubes",
    "FileText": "document",
    "Search": "search",
    "Settings2": "settings-sliders",
    "BookOpen": "book-open-cover",
    "Box": "cube",
    "FolderPlus": "folder",
    "ChevronRight": "angle-right",
    "ArrowLeft": "arrow-left",
    "ArrowRight": "arrow-right",
    "Check": "check",
    "CircleAlert": "exclamation",
    "FileCheck2": "document-signed",
    "Fingerprint": "fingerprint",
    "Play": "play",
    "ShieldAlert": "shield-exclamation",
    "ArrowUpRight": "arrow-up-right",
    "Award": "badge",
    "FileCode2": "file-code",
    "FolderKanban": "folder",
    "Package": "box-open",
    "Save": "disk",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logo", type=Path)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args.logo, OUT / "logo-original.png")
    image = Image.open(args.logo).convert("RGBA")
    # Crop near-transparent export noise; preserve the original alpha in the mark.
    image = image.crop(
        image.getchannel("A").point(lambda alpha: 255 if alpha > 16 else 0).getbbox()
    )
    image.save(OUT / "logo.png", optimize=True)
    for size in (64, 128, 256, 512):
        thumb = ImageOps.contain(image, (size, size), Image.Resampling.LANCZOS)
        thumb.save(OUT / f"logo-{size}.webp", quality=92, method=6)
    square = Image.new("RGBA", (max(image.size),) * 2)
    square.alpha_composite(
        image, ((square.width - image.width) // 2, (square.height - image.height) // 2)
    )
    for size in (16, 32, 180):
        square.resize((size, size), Image.Resampling.LANCZOS).save(
            OUT / f"icon-{size}-v1.png", optimize=True
        )
    square.save(OUT / "favicon-v1.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    license_dir = OUT / "licenses"
    license_dir.mkdir(exist_ok=True)
    for family in ("geist", "jetbrains-mono", "funnel-display"):
        shutil.copyfile(
            MODULES / f"@fontsource-variable/{family}/LICENSE",
            license_dir / f"{family}.txt",
        )
    package = MODULES / "@flaticon/flaticon-uicons"
    shutil.copyfile(package / "LICENSE", license_dir / "flaticon.txt")
    css = (package / "css/regular/rounded.css").read_text()
    font = TTFont(next((package / "css").glob("uicons-regular-rounded-*.woff2")))
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    units = font["head"].unitsPerEm
    paths = {}
    for name, source in ICONS.items():
        match = re.search(
            r"\.fi-rr-" + re.escape(source) + r':before\{content:"\\([0-9a-f]+)"', css
        )
        if not match:
            raise ValueError(f"Missing licensed icon: {source}")
        pen = SVGPathPen(glyphs)
        glyphs[cmap[int(match[1], 16)]].draw(pen)
        paths[name] = pen.getCommands()
    target = ROOT / "frontend/src/components/icon-paths.json"
    target.write_text(
        json.dumps(
            {"units": units, "ascender": font["hhea"].ascent, "paths": paths},
            separators=(",", ":"),
        )
    )
    (OUT / "icon-sources.json").write_text(
        json.dumps(
            {
                "package": "@flaticon/flaticon-uicons@3.3.1",
                "family": "Regular Rounded",
                "icons": ICONS,
            },
            indent=2,
        )
    )
    print(
        f"Prepared {len(paths)} licensed icons and source-preserving logo derivatives "
        f"in {OUT}"
    )


if __name__ == "__main__":
    main()
