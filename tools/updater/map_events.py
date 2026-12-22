"""Render the maintained map template with optional, attributed event points.

Supplemental coordinates have no altitude. Keep Y as None rather than inventing
a zero height. The source snapshot and official localization keys live in
data/map_events.json so normal map updates work offline and preserve the events.
"""

from __future__ import annotations

import json
from pathlib import Path

from map_mobile import patch as patch_mobile
from map_background import LEGACY_IMAGE, load_background

ROOT = Path(__file__).resolve().parents[2]
EVENTS_PATH = ROOT / "data" / "map_events.json"
TEMPLATE = Path(__file__).with_name("map_template.html")
PREFIX = "EVENT_"


def load_events() -> dict:
    if not EVENTS_PATH.exists():
        return {"source": {}, "categories": {}, "points": []}
    return json.loads(EVENTS_PATH.read_text(encoding="utf-8"))


def merge_poi(poi: list, events: dict | None = None) -> list:
    """Replace stable event IDs and the explicitly recalibrated native categories."""
    events = load_events() if events is None else events
    replaced = set(events.get("replace_native_categories", []))
    replaced_ids = set(events.get("replace_native_ids", []))
    native = [p for p in poi if not p[0].startswith(PREFIX)
              and p[1] not in replaced and p[0] not in replaced_ids]
    supplement = [[p["id"], p["category"], p["x"], None, p["z"]]
                  for p in events["points"]]
    merged = native + supplement
    if len({p[0] for p in merged}) != len(merged):
        raise ValueError("Duplicate map point IDs")
    return merged


def render(poi: list, img_name: str | None = None, *, map_dir: Path | None = None) -> str:
    events = load_events()
    background = load_background(map_dir)
    img_name = background.get("image", img_name or LEGACY_IMAGE)
    roads_path = ROOT / "data/map_roads.json"
    roads = (json.loads(roads_path.read_text(encoding="utf-8"))
             if roads_path.exists() and not background.get("roadsBaked") else {"roads": [], "source": {}})
    names = json.loads((ROOT / "data" / "map_names.json").read_text(encoding="utf-8"))
    icons = json.loads((ROOT / "data" / "map_icons.json").read_text(encoding="utf-8"))
    for identity, correction in events.get("native_name_corrections", {}).items():
        names[identity] = correction["names"]
    for p in events["points"]:
        names[p["id"]] = p["names"]
        if p.get("icon"):
            icons[p["id"]] = p["icon"] + ".png"
    metadata = {p["id"]: {"table": p["locale_table"], "key": p["locale_key"]}
                for p in events["points"]}
    values = {
        "__MAP_POI__": merge_poi(poi, events),
        "__MAP_NAMES__": names,
        "__MAP_ICONS__": icons,
        "__EVENT_CATEGORIES__": events["categories"],
        "__EVENT_POINTS__": metadata,
        "__EVENT_SOURCE__": events["source"],
        "__MAP_BACKGROUND__": {key: background[key] for key in ("width", "height", "tiles", "season", "bounds", "label", "subtitle", "roadsBaked") if key in background},
        "__MAP_ROADS__": {key: roads[key] for key in ("roads", "source")},
    }
    html = TEMPLATE.read_text(encoding="utf-8")
    for marker, value in values.items():
        if html.count(marker) != 1:
            raise ValueError(f"Expected exactly one template marker: {marker}")
        serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        html = html.replace(marker, serialized.replace("</", "<\\/"))
    html = html.replace("__MAP_IMAGE__", img_name)
    return patch_mobile(html)
