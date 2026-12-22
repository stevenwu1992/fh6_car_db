"""Read a complete map pyramid, shared by all map rebuild paths."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEGACY_IMAGE = "fh6_map_summer_4096.webp"


def load_background(map_dir: Path | None = None) -> dict:
    folder = map_dir if map_dir is not None else ROOT / "output/map"
    path = folder / "background.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") not in (1, 2) or not (folder / data["image"]).is_file():
        raise ValueError("Map overview is missing or unsupported")
    tiles = data["tiles"]
    for level in range(tiles["maxLevel"] + 1):
        layout = tiles.get("levels", [])[level] if tiles.get("levels") else {"rows": 2 ** level, "columns": 2 ** level}
        for row in range(layout["rows"]):
            for col in range(layout["columns"]):
                for template in [tiles["url"], *([tiles["fallbackUrl"]] if tiles.get("fallbackUrl") else [])]:
                    name = template.format(level=level, row=row, col=col)
                    if not (folder / name).is_file():
                        raise ValueError(f"Map tile is missing: {name}")
    return data
