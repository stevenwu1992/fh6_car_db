"""Register public road polylines to the native game map, then rebuild the page.

Input is an offline snapshot of the source page plus a verified image alignment.
No external JavaScript is executed. Existing POIs and official names are untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/updater"))
from map_events import render  # noqa: E402

SOURCE_URL = "https://labsgg.com/interactive-map"
OFFICIAL_IMAGE = "https://cdn.forza.net/strapi-uploads/assets/FH_6_Map_Reveal_2160x2700_74bd92cbbc.jpg"


def build_roads(page: str, alignment: dict) -> dict:
    match = re.search(r"const roads = (.*?);\s*const mapMeta = (.*?);", page, re.S)
    if not match:
        raise ValueError("Road data not found in the source snapshot")
    roads, meta = json.loads(match[1]), json.loads(match[2])
    if [meta["width"], meta["height"]] != alignment["official_size"]:
        raise ValueError("Source map size does not match the image registration")
    if alignment["native_size"] != [8192, 8192] or alignment["inliers"] < 100:
        raise ValueError("Native map registration is not sufficiently verified")
    if alignment["p95_error_native_px"] > 4:
        raise ValueError("Image registration error is too high")
    matrix = alignment["matrix"]
    out = []
    for road in roads:
        if len(road["points"]) < 2:
            continue
        if road["type"] not in {"asphalt", "dirt", "dirtSnow"}:
            raise ValueError("Unknown road style")
        points = []
        for p in road["points"]:
            x, y = float(p["x"]), float(p["y"])
            if not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= meta["width"] and 0 <= y <= meta["height"]):
                raise ValueError("Road point outside the source image")
            u = matrix[0][0] * x + matrix[0][1] * y + matrix[0][2]
            v = matrix[1][0] * x + matrix[1][1] * y + matrix[1][2]
            points.append([round(u / 8192 * 22035 - 12548, 1), round((1 - v / 8192) * 22035 - 11281, 1)])
        out.append({"id": road["id"], "type": road["type"], "points": points})
    if len({road["id"] for road in out}) != len(out):
        raise ValueError("Duplicate road IDs")
    return {"schema": 1,
            "source": {"name": "LabsGG", "url": SOURCE_URL, "referenceImage": OFFICIAL_IMAGE,
                       "snapshotSha256": hashlib.sha256(page.encode("utf-8")).hexdigest(),
                       "inputRoads": len(roads), "skippedEmptyOrSinglePoint": len(roads) - len(out),
                       "note": "Community traced polylines; image registration accuracy does not measure tracing accuracy."},
            "alignment": alignment, "counts": dict(Counter(road["type"] for road in out)), "roads": out}


def export_map(data: dict, base: Path, target: Path) -> None:
    from PIL import Image, ImageDraw
    image = Image.open(base).convert("RGB")
    if image.size != (8192, 8192):
        raise ValueError("Export requires the native 8192px map")
    draw = ImageDraw.Draw(image, "RGBA")
    styles = {"asphalt": ((249, 249, 242, 250), 6), "dirt": ((228, 160, 102, 245), 5),
              "dirtSnow": ((218, 192, 154, 230), 4)}
    for kind in ["dirtSnow", "dirt", "asphalt"]:
        for road in data["roads"]:
            if road["type"] != kind:
                continue
            pts = [((x + 12548) / 22035 * 8192, (1 - (z + 11281) / 22035) * 8192) for x, z in road["points"]]
            color, width = styles[kind]
            draw.line(pts, fill=(12, 20, 22, 145), width=width+4, joint="curve")
            draw.line(pts, fill=color, width=width, joint="curve")
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, "PNG", compress_level=6)
    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    image.save(target.with_name(target.stem + "_预览.jpg"), "JPEG", quality=94, subsampling=0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-page", type=Path, required=True)
    parser.add_argument("--alignment", type=Path, required=True)
    parser.add_argument("--base-image", type=Path)
    parser.add_argument("--export-png", type=Path)
    args = parser.parse_args()
    data = build_roads(args.source_page.read_text(encoding="utf-8"), json.loads(args.alignment.read_text(encoding="utf-8")))
    (ROOT / "data/map_roads.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    poi = json.loads((ROOT / "data/map_poi.json").read_text(encoding="utf-8"))
    (ROOT / "output/map.html").write_text(render(poi), encoding="utf-8")
    if args.export_png:
        if not args.base_image:
            parser.error("--export-png also requires --base-image")
        export_map(data, args.base_image, args.export_png)
    print(f"Installed {len(data['roads'])} polylines: {data['counts']}")


if __name__ == "__main__":
    main()
