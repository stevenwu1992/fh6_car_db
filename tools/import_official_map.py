"""Build a rectangular, multiresolution AVIF map with WebP fallback.

Only the user's chosen image is used. Source PNG metadata (including editor
workflows) is deliberately omitted from all web images. The map registration
keeps the existing world coordinate projection and POIs unchanged.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/updater"))
from map_events import render  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--registration", type=Path, required=True)
    parser.add_argument("--tile-size", type=int, default=512, choices=[512, 1024])
    parser.add_argument("--avif-quality", type=int, default=70)
    parser.add_argument("--webp-quality", type=int, default=90)
    args = parser.parse_args()
    registration = json.loads(args.registration.read_text(encoding="utf-8"))
    image = Image.open(args.image).convert("RGB")
    image.info.clear()
    width, height = image.size
    if registration["source_size"] != [width, height] or registration["inliers"] < 100:
        raise ValueError("Source image registration is missing or inconsistent")
    if registration["p95_native_px"] > 5 or abs(registration["rotation_degrees"]) > .01:
        raise ValueError("Source image registration needs review")
    fingerprint = hashlib.sha256(args.image.read_bytes()).hexdigest()
    settings = f"{fingerprint}:{args.tile_size}:{args.avif_quality}:{args.webp_quality}:gutter8"
    version = hashlib.sha256(settings.encode()).hexdigest()[:12]
    folder = ROOT / "output/map"
    dest = folder / f"official-{version}"
    dest.mkdir(parents=True, exist_ok=True)
    size, gutter = args.tile_size, 8
    max_level = max(0, math.ceil(math.log2(max(width, height) / size)))
    levels, avif_bytes, webp_bytes, count = [], 0, 0, 0
    overview_name = f"official-overview-{version}.webp"

    def encode(job: tuple) -> tuple[int, int]:
        tile, stem = job
        tile.save(dest / (stem + ".avif"), "AVIF", quality=args.avif_quality,
                  speed=4, subsampling="4:4:4", max_threads=2)
        tile.save(dest / (stem + ".webp"), "WEBP", quality=args.webp_quality, method=6)
        return (dest / (stem + ".avif")).stat().st_size, (dest / (stem + ".webp")).stat().st_size

    with ThreadPoolExecutor(max_workers=4) as executor:
        for level in range(max_level + 1):
            factor = 2 ** (max_level - level)
            w, h = math.ceil(width / factor), math.ceil(height / factor)
            layer = image.resize((w, h), Image.Resampling.LANCZOS) if factor != 1 else image
            layer.info.clear()
            rows, columns = math.ceil(h / size), math.ceil(w / size)
            levels.append({"width": w, "height": h, "rows": rows, "columns": columns})
            if level == 0:
                layer.save(folder / overview_name, "WEBP", quality=78, method=6)
            padded = Image.fromarray(np.pad(np.asarray(layer), ((gutter, gutter), (gutter, gutter), (0, 0)), mode="edge"))
            jobs = []
            for row in range(rows):
                for col in range(columns):
                    x, y = col * size, row * size
                    tile = padded.crop((x, y, min(x + size, w) + 2 * gutter, min(y + size, h) + 2 * gutter))
                    jobs.append((tile, f"{level}-{row}-{col}"))
            for a, b in executor.map(encode, jobs):
                avif_bytes += a
                webp_bytes += b
                count += 1
            print(f"Level {level}: {w} x {h}, {columns} x {rows} tiles", flush=True)

    probe = io.BytesIO()
    Image.new("RGB", (1, 1), "white").save(probe, "AVIF", quality=50, speed=8)
    manifest = {
        "schema": 2, "label": "官方道路地图", "subtitle": "Brio · 官方道路图 · 夏季",
        "image": overview_name, "width": width, "height": height, "season": "Summer", "roadsBaked": True,
        "bounds": registration["logical_bounds"],
        "tiles": {"url": dest.name + "/{level}-{row}-{col}.avif",
                  "fallbackUrl": dest.name + "/{level}-{row}-{col}.webp",
                  "probe": "data:image/avif;base64," + base64.b64encode(probe.getvalue()).decode(),
                  "size": size, "gutter": gutter, "maxLevel": max_level, "levels": levels},
        "projection": {"size": 22035, "ox": -12548, "oz": -11281, "logicalPixels": 4096},
        "source": {"kind": "user-upscaled-official", "file": args.image.name, "sha256": fingerprint,
                   "bytes": args.image.stat().st_size, "registration": registration, "editorMetadataRemoved": True},
        "compression": {"avifQuality": args.avif_quality, "avifSubsampling": "4:4:4", "webpQuality": args.webp_quality,
                        "tilesPerFormat": count, "avifBytes": avif_bytes, "webpBytes": webp_bytes,
                        "overviewBytes": (folder / overview_name).stat().st_size},
    }
    (folder / "background.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    poi = json.loads((ROOT / "data/map_poi.json").read_text(encoding="utf-8"))
    (ROOT / "output/map.html").write_text(render(poi), encoding="utf-8")
    print(json.dumps(manifest["compression"], indent=2), flush=True)
    print("Updated output/map.html with the user's official road image")


if __name__ == "__main__":
    main()
