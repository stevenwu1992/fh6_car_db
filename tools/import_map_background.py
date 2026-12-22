"""Import the game's ordinary ZIP / BC1 map textures without changing game files.

The native 1024px tiles are converted losslessly to WebP. A small overview and
an on-demand pyramid keep the website from decoding an entire 8192px image.
Only the documented, unprotected texture layout is accepted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/updater"))
from map_events import render  # noqa: E402

DEFAULT_MEDIA = Path(r"H:\WindowsApps\Microsoft.ForteBaseGame_3.498.592.0_x64__8wekyb3d8bbwe\media")


def decode_tile(raw: bytes) -> Image.Image:
    if raw[:4] != b"burG" or len(raw) != 140 + 1024 * 1024 // 2:
        raise ValueError("Unsupported map texture; expected a native BC1 tile")
    if struct.unpack_from("<II", raw, 76) != (1024, 1024):
        raise ValueError("Unexpected map tile dimensions")
    return Image.frombytes("RGBA", (1024, 1024), raw[140:], "bcn", 1).convert("RGB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--season", choices=["Summer", "Autumn", "Winter", "Spring"], default="Summer")
    parser.add_argument("--export-png", type=Path, help="Optional native full-size image")
    args = parser.parse_args()
    archive = args.game_media / "ui/textures/data_bound" / f"Map_Brio_{args.season}.zip"
    fingerprint = hashlib.sha256(archive.read_bytes()).hexdigest()
    map_dir = ROOT / "output/map"
    tile_dir = map_dir / f"{args.season.lower()}-native-{fingerprint[:12]}"
    tile_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as source:
        native = [e for e in source.infolist() if re.fullmatch(r"\d+-\d+-\d+\.swatchbin", e.filename)]
        if any(e.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for e in native):
            raise ValueError("Only ordinary unprotected ZIP entries are supported")
        max_level = max(int(e.filename.split("-")[0]) for e in native)
        overview_name = f"{args.season.lower()}-overview-{fingerprint[:12]}.webp"
        for level in range(max_level + 1):
            count = 2 ** level
            layer = Image.new("RGB", (1024 * count, 1024 * count))
            for row in range(count):
                for col in range(count):
                    tile = decode_tile(source.read(f"{level}-{row}-{col}.swatchbin"))
                    layer.paste(tile, (col * 1024, row * 1024))
            if level == 0:
                layer.save(map_dir / overview_name, "WEBP", quality=88, method=5)
            # One-pixel gutters use real neighbouring pixels to prevent seams.
            padded = Image.new("RGB", (layer.width + 2, layer.height + 2))
            padded.paste(layer, (1, 1))
            padded.paste(layer.crop((0, 0, 1, layer.height)), (0, 1))
            padded.paste(layer.crop((layer.width - 1, 0, layer.width, layer.height)), (layer.width + 1, 1))
            padded.paste(padded.crop((0, 1, padded.width, 2)), (0, 0))
            padded.paste(padded.crop((0, layer.height, padded.width, layer.height + 1)), (0, layer.height + 1))
            for row in range(count):
                for col in range(count):
                    tile = padded.crop((col * 1024, row * 1024, col * 1024 + 1026, row * 1024 + 1026))
                    tile.save(tile_dir / f"{level}-{row}-{col}.webp", "WEBP", lossless=True, method=4)
            print(f"Native level {level}: {layer.width} x {layer.height}, {count * count} lossless tiles", flush=True)
            if level == max_level and args.export_png:
                args.export_png.parent.mkdir(parents=True, exist_ok=True)
                layer.save(args.export_png, "PNG", compress_level=6)
    manifest = {
        "schema": 1,
        "image": overview_name,
        "width": 1024 * 2 ** max_level,
        "height": 1024 * 2 ** max_level,
        "season": args.season,
        "tiles": {"url": tile_dir.name + "/{level}-{row}-{col}.webp", "size": 1024, "gutter": 1, "maxLevel": max_level},
        "projection": {"size": 22035, "ox": -12548, "oz": -11281, "logicalPixels": 4096},
        "source": {"archive": str(archive), "sha256": fingerprint, "nativeTiles": len(native), "encoding": "BC1 -> lossless WebP; overview quality 88"},
    }
    (map_dir / "background.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    poi = json.loads((ROOT / "data/map_poi.json").read_text(encoding="utf-8"))
    (ROOT / "output/map.html").write_text(render(poi), encoding="utf-8")
    print("Updated output/map.html with the native map pyramid")


if __name__ == "__main__":
    main()
