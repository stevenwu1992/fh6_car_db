"""Import public ForzaGarage event coordinates and official local game names.

Run from any directory:
    python tools/import_map_events.py --source-json work/fh6-map-sources/pois.json

Without --source-json, reads the public JSON used by the source map. Includes
authoritative replacements of the old stunt and estate markers. No game archive protection
is involved: string tables and already converted DDS images are read normally.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
import unicodedata
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).with_name("updater")))
from strtable import parse_str_bytes
from map_events import merge_poi, render

SOURCE_URL = "https://forzagarage.com/map/"
DATA_URL = SOURCE_URL + "pois.json"
DEFAULT_MEDIA = Path(r"H:\WindowsApps\Microsoft.ForteBaseGame_3.498.592.0_x64__8wekyb3d8bbwe\media")

# Explicit spelling corrections, checked against the installed English tables.
# No approximate match is ever accepted automatically.
ALIASES = {
    ("Dirt Racing Event", "Kawazu Nandaru Scramble"): "Kawazu Nanadaru Scramble",
    ("Drag Racing Event", "Irokawa Space Centre Drag Strip"): "Irokawa Space Center Drag Strip",
    ("Drag Meet", "Festival Kilometre"): "Festival Kilometer",
    ("Danger Sign", "Azure Drive"): "Azure Dive",
    ("Drift Zone", "Kawazu Nandaru Loop Bridge"): "Kawazu Nanadaru Loop Bridge",
    ("Speed Trap", "Lake Viewing"): "Lake View",
    ("Speed Zone", "Kōzokudō"): "Kōzokudōro",
    ("Festival Site", "Legend Island Festival Site"): "Horizon Legend Island Festival Site",
}

TABLES = {
    "Road Racing Event": ["CareerTrackInfo"],
    "Dirt Racing Event": ["CareerTrackInfo"],
    "Cross-Country Event": ["CareerTrackInfo"],
    "Street Racing Event": ["CareerTrackInfo"],
    "Touge Racing Event": ["CareerTrackInfo"],
    "Drag Racing Event": ["CareerTrackInfo"],
    "Time Attack": ["TimeAttack"],
    "Danger Sign": ["DangerSign"],
    "Day Trip": ["HorizonStoryData"],
    "Drift Club Japan": ["HorizonStoryData"],
    "Moto Auto Zine": ["HorizonStoryData"],
    "Yuji's Auto": ["HorizonStoryData"],
    "Food Delivery Job": ["ProgressionThreads"],
    "Horizon Event": ["CareerTrackInfo", "Map"],
    "Car Meet": ["Map"],
    "Drag Meet": ["DragEvent"],
    "Speed Trap": ["SpeedTrap"],
    "Speed Zone": ["SpeedZone"],
    "Drift Zone": ["DriftZone"],
    "Trailblazer Start Gate": ["Trailblazer"],
    "Trailblazer Finish": ["Trailblazer"],
    "Festival Site": ["Landmarks"],
    "Player House": ["PlayerHouse"],
}

# These old records were gate endpoints or unnamed estate entrances. They must
# not return when the update tool receives another native POI export.
REPLACE_NATIVE_CATEGORIES = ["SPEEDCAM", "SPEEDZONE", "DRIFT", "TRAIL", "ESTATE"]
REPLACE_NATIVE_IDS = ["POI·festival_site", "POI·festival_site_parking_lot", "POI·legend_island_festival_site"]
NATIVE_LANDMARK_NAMES = {
    "POI·mountain_circuit": "Soni Circuit",
    "POI·seaside_circuit": "Hokubu Circuit",
    "POI·seaside_offroad_circuit": "Sekibe Circuit",
}

E = "Horizon_Map/pins/Event_Icons/Swatchbin Converter/"
F = "Horizon_Map/pins/Finale_Icons/Swatchbin Converter/"
M = "Horizon_Map/icons/MapIcons/"
FILTER = "Horizon_Map/filters/default/Swatchbin Converter/"
ICON_FILES = {
    "race_road_circuit": E + "Asphalt_Circuit.dds",
    "race_road_sprint": E + "Asphalt_Sprint.dds",
    "race_dirt_circuit": E + "MixedSurface_Circuit.dds",
    "race_dirt_trail": E + "MixedSurface_Series.dds",
    "race_cc_circuit": E + "CrossCountry_Circuit.dds",
    "race_cc_sprint": E + "CrossCountry_Series.dds",
    "race_street": E + "StreetRacing.dds",
    "race_touge": FILTER + "tougeracingevents.dds",
    "race_drag": E + "DragRacing.dds",
    "race_goliath": F + "Goliath.dds",
    "race_colossus": F + "Colossus.dds",
    "race_gauntlet": F + "Gauntlet.dds",
    "race_titan": F + "Titan.dds",
    "event_time_attack": M + "HorizonLife/Swatchbin Converter/Icon_Time_Attack.dds",
    "event_danger_sign": "Horizon_Map/pins/PRStunts_Icons/Swatchbin Converter/DangerSign.dds",
    "event_story": FILTER + "horizonstories.dds",
    "event_job": FILTER + "jobs.dds",
    "event_showcase": FILTER + "showcaseevents.dds",
    "event_car_meet": FILTER + "carmeets.dds",
    "event_drag_meet": M + "HorizonLife/Swatchbin Converter/Icon_DragEvent.dds",
    "event_mech": M + "Showcases/Swatchbin Converter/Icon_Showcase_Mech.dds",
    "event_planes": M + "Showcases/Swatchbin Converter/Icon_Showcase_Planes.dds",
    "event_prologue": M + "Milestones/Swatchbin Converter/Icon_Milestone_InitialDrive.dds",
    "event_invitational": M + "Milestones/Swatchbin Converter/Icon_Milestone_Invitational.dds",
    "event_legend": M + "Milestones/Swatchbin Converter/Icon_Milestone_Legend.dds",
    "event_speed_trap": "Horizon_Map/pins/PRStunts_Icons/Swatchbin Converter/SpeedCamera.dds",
    "event_speed_zone": "Horizon_Map/pins/PRStunts_Icons/Swatchbin Converter/SpeedZone.dds",
    "event_drift_zone": "Horizon_Map/pins/PRStunts_Icons/Swatchbin Converter/DriftZone.dds",
    "event_trail_start": "Horizon_Map/pins/PRStunts_Icons/Swatchbin Converter/Trailblazer.dds",
    "event_trail_finish": "Horizon_Map/pins/PRStunts_Icons/Swatchbin Converter/Trailblazer_End.dds",
    "event_festival_main": M + "FestivalSites/Swatchbin Converter/Icon_HorizonFestival_Main.dds",
    "event_festival_legend": M + "FestivalSites/Swatchbin Converter/Icon_HorizonFestival_LegendIsland.dds",
    "event_player_house": M + "PlayerHouse/Swatchbin Converter/Icon_PlayerHouse_Default.dds",
}


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]", "", value.casefold())


def read_tables(media: Path) -> dict:
    tables = set(t for choices in TABLES.values() for t in choices)
    tables.update(["RaceDisciplines", "RaceMode", "Map"])
    out = {}
    for lang, archive in [("en", "EN"), ("zh", "CHS"), ("tw", "CHT")]:
        with zipfile.ZipFile(media / "stripped/stringtables" / (archive + ".zip")) as z:
            out[lang] = {t: parse_str_bytes(z.read(t + ".str")).mapping for t in sorted(tables)}
    return out


def resolve(point: dict, tables: dict) -> tuple[str, str, dict]:
    name = ALIASES.get((point["cat"], point["name"]), point["name"])
    if point["cat"] == "Trailblazer Finish":
        name = re.sub(r"\s+Finish(?: Gate)?$", "", name)
    for table in TABLES[point["cat"]]:
        matches = [(k, v) for k, v in tables["en"][table].items()
                   if normalize(v) == normalize(name)]
        if table == "CareerTrackInfo":
            matches = [(k, v) for k, v in matches if k.startswith("IDS_DisplayName_")]
        elif table == "HorizonStoryData":
            matches = [(k, v) for k, v in matches if k.startswith("IDS_StoryTitle_")]
        elif table == "Map":
            matches = [(k, v) for k, v in matches if k.startswith(("IDS_MapPin_CarMeets_SubTitle_", "IDS_MapPin_InitialDrive_Title"))]
        elif table in {"DangerSign", "SpeedTrap", "SpeedZone", "DriftZone", "Trailblazer"}:
            matches = [(k, v) for k, v in matches if k.startswith("IDS_AmbientGameplayId_")]
        elif table == "Landmarks":
            matches = [(k, v) for k, v in matches if k.startswith("IDS_Area_Discovered_")]
        else:
            matches = [(k, v) for k, v in matches if k.startswith("IDS_DisplayName_")]
        if len(matches) == 1:
            key = matches[0][0]
            names = {lang: tables[lang][table].get(key, "") for lang in ["zh", "tw", "en"]}
            if not all(names.values()) or any("placeholder" in v.casefold() for v in names.values()):
                raise ValueError(f"Incomplete official localization: {point}")
            return table, key, names
    raise ValueError(f"No unique official name: {point['cat']} / {point['name']}")


def categories(tables: dict) -> dict:
    def official(table: str, english: str) -> dict:
        found = [k for k, v in tables["en"][table].items() if v == english]
        if len(found) != 1:
            raise ValueError(f"Ambiguous category: {table}/{english}")
        return {lang: tables[lang][table][found[0]] for lang in ["zh", "tw", "en"]}

    modes = {short: official("RaceMode", full) for short, full in
             [("Circuit", "Circuit Race"), ("Sprint", "Sprint Race"),
              ("Scramble", "Scramble"), ("Trail", "Trail Race")]}
    result = {}
    def add(cat, names, icon, color, section="race"):
        result[cat] = {**names, "label": names["zh"], "icon": icon, "color": color, "r": 6, "section": section}

    def series(cat, discipline, mode, icon, color):
        names = {lang: tables[lang]["RaceDisciplines"]["IDS_Routes_" + discipline] for lang in ["zh", "tw", "en"]}
        add(cat, {lang: names[lang] + " · " + modes[mode][lang] for lang in names}, icon, color)

    series("ROAD_CIRCUIT", "Asphalt", "Circuit", "race_road_circuit", "#169bfa")
    series("ROAD_SPRINT", "Asphalt", "Sprint", "race_road_sprint", "#169bfa")
    add("ROAD_FINALE", {"zh":"公路竞速赛 · 决赛", "tw":"公路競速賽 · 決賽", "en":"Road Racing · Finale"}, "race_goliath", "#169bfa")
    series("DIRT_CIRCUIT", "Dirt", "Scramble", "race_dirt_circuit", "#ff811c")
    series("DIRT_TRAIL", "Dirt", "Trail", "race_dirt_trail", "#ff811c")
    add("DIRT_FINALE", {"zh":"泥地竞速赛 · 决赛", "tw":"泥地競速賽 · 決賽", "en":"Dirt Racing · Finale"}, "race_gauntlet", "#ff811c")
    series("CC_CIRCUIT", "CrossCountry", "Circuit", "race_cc_circuit", "#4bd668")
    series("CC_SPRINT", "CrossCountry", "Sprint", "race_cc_sprint", "#4bd668")
    add("CC_FINALE", {"zh":"越野赛 · 决赛", "tw":"越野賽 · 決賽", "en":"Cross Country · Finale"}, "race_titan", "#4bd668")
    for cat, discipline, icon, color in [("STREET_RACE","StreetRace","race_street","#d342dc"),("TOUGE_RACE","Touge","race_touge","#e6b645"),("DRAG_RACE","Drag","race_drag","#f0b52c")]:
        add(cat,{lang:tables[lang]["RaceDisciplines"]["IDS_Routes_"+discipline] for lang in ["zh","tw","en"]},icon,color)
    for cat, key, icon, section in [("TIME_ATTACK","IDS_Filter_TimeAttack","event_time_attack","race"),("DANGER_SIGN","IDS_Filter_DangerSigns","event_danger_sign","activity"),("STORY_EVENT","IDS_Filter_Stories","event_story","activity"),("JOB_EVENT","IDS_Filter_Jobs","event_job","activity"),("SHOWCASE_EVENT","IDS_Filter_ShowcaseEvents","event_showcase","activity"),("CAR_MEET","IDS_Filter_CarMeets","event_car_meet","activity"),("DRAG_MEET","IDS_Filter_DragMeets","event_drag_meet","activity")]:
        names={lang:tables[lang]["Map"][key] for lang in ["zh","tw","en"]}
        add(cat,names,icon,"#58c3cf",section)
    result["DANGER_SIGN"]["section"] = "native"
    for cat, key, icon in [
        ("SPEEDCAM", "IDS_Filter_SpeedTraps", "event_speed_trap"),
        ("SPEEDZONE", "IDS_Filter_SpeedZones", "event_speed_zone"),
        ("DRIFT", "IDS_Filter_DriftZones", "event_drift_zone"),
        ("TRAIL", "IDS_MapPin_Trailblazer", "event_trail_start"),
        ("FESTIVAL_SITE", "IDS_Filter_FestivalSites", "event_festival_main"),
        ("PLAYER_HOUSE", "IDS_Filter_PlayerHouses", "event_player_house"),
    ]:
        add(cat, {lang:tables[lang]["Map"][key] for lang in ["zh", "tw", "en"]}, icon, "#58c3cf", "native")
    add("TRAIL_FINISH", {"zh":"拓荒者门 · 终点", "tw":"拓荒者門 · 終點", "en":"Trailblazer Finish Gate"}, "event_trail_finish", "#58c3cf", "native")
    return result


def classify(point: dict) -> str:
    cat, name = point["cat"], point["name"]
    if cat == "Road Racing Event":
        if name.endswith("Circuit"): return "ROAD_CIRCUIT"
        if name.endswith("Sprint"): return "ROAD_SPRINT"
        if name in {"The Goliath", "The Colossus"}: return "ROAD_FINALE"
        raise ValueError(f"Unknown road race format: {name}")
    if cat == "Dirt Racing Event":
        if name.endswith("Scramble"): return "DIRT_CIRCUIT"
        if name.endswith("Trail"): return "DIRT_TRAIL"
        if name == "The Gauntlet": return "DIRT_FINALE"
        raise ValueError(f"Unknown dirt race format: {name}")
    if cat == "Cross-Country Event":
        if name.endswith("Circuit"): return "CC_CIRCUIT"
        if name.endswith("Cross-Country"): return "CC_SPRINT"
        if name == "The Titan": return "CC_FINALE"
        raise ValueError(f"Unknown cross-country race format: {name}")
    return {"Street Racing Event":"STREET_RACE", "Touge Racing Event":"TOUGE_RACE", "Drag Racing Event":"DRAG_RACE", "Time Attack":"TIME_ATTACK", "Danger Sign":"DANGER_SIGN", "Day Trip":"STORY_EVENT", "Drift Club Japan":"STORY_EVENT", "Moto Auto Zine":"STORY_EVENT", "Yuji's Auto":"STORY_EVENT", "Food Delivery Job":"JOB_EVENT", "Horizon Event":"SHOWCASE_EVENT", "Car Meet":"CAR_MEET", "Drag Meet":"DRAG_MEET", "Speed Trap":"SPEEDCAM", "Speed Zone":"SPEEDZONE", "Drift Zone":"DRIFT", "Trailblazer Start Gate":"TRAIL", "Trailblazer Finish":"TRAIL_FINISH", "Festival Site":"FESTIVAL_SITE", "Player House":"PLAYER_HOUSE"}[cat]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-json", type=Path)
    parser.add_argument("--game-media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--check", action="store_true", help="Validate without modifying the site")
    args = parser.parse_args()
    if args.source_json:
        raw = args.source_json.read_bytes()
    else:
        req = urllib.request.Request(DATA_URL, headers={"User-Agent":"FH6 fan map source import"})
        with urllib.request.urlopen(req, timeout=30) as response:
            raw = response.read()
    source = json.loads(raw)
    tables = read_tables(args.game_media)
    cats = categories(tables)
    points = []
    for p in source:
        if p["cat"] not in TABLES:
            continue
        if not all(isinstance(p.get(k), (int, float)) and math.isfinite(p[k]) for k in ["x","z"]):
            raise ValueError(f"Invalid coordinates: {p}")
        if not (-12548 <= p["x"] <= 9487 and -11281 <= p["z"] <= 10754):
            raise ValueError(f"Point outside the existing world map: {p}")
        table, key, names = resolve(p, tables)
        cat = classify(p)
        identity = table.upper() + "_" + re.sub(r"[^A-Za-z0-9_]", "_", key.removeprefix("IDS_"))
        if p["cat"] in {"Trailblazer Start Gate", "Trailblazer Finish"}:
            identity += "_START" if p["cat"] == "Trailblazer Start Gate" else "_FINISH"
        entry = {"id":"EVENT_"+identity, "category":cat, "x":p["x"], "z":p["z"], "names":names, "locale_table":table, "locale_key":key, "source_name":p["name"], "source_category":p["cat"]}
        override = {"The Goliath":"race_goliath", "The Colossus":"race_colossus", "The Gauntlet":"race_gauntlet", "The Titan":"race_titan", "Prologue":"event_prologue", "Horizon Invitational":"event_invitational", "Horizon Legend":"event_legend", "Mech My Day":"event_mech", "Flight Club":"event_planes"}.get(p["name"])
        if p["cat"] == "Festival Site":
            override = "event_festival_legend" if "Legend Island" in p["name"] else "event_festival_main"
        if override:
            entry["icon"] = override
        points.append(entry)
    if not points or len({p["id"] for p in points}) != len(points):
        raise ValueError("Missing or duplicate event identities")
    name_corrections = {}
    for identity, english in NATIVE_LANDMARK_NAMES.items():
        keys = [k for k,v in tables["en"]["Landmarks"].items()
                if k.startswith("IDS_Area_Discovered_") and v == english]
        if len(keys) != 1:
            raise ValueError(f"No unique official circuit landmark name: {english}")
        names = {lang:tables[lang]["Landmarks"][keys[0]] for lang in ["zh", "tw", "en"]}
        if not all(names.values()):
            raise ValueError(f"Incomplete official circuit landmark name: {english}")
        name_corrections[identity] = {"names":names, "locale_table":"Landmarks", "locale_key":keys[0]}
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    events = {"schema_version":2, "source":{"name":"ForzaGarage", "url":SOURCE_URL, "data_url":DATA_URL, "retrieved_at":stamp, "coordinates":"Game world X/Z; source does not supply Y", "localization":"Installed game CHS.zip / CHT.zip / EN.zip; exact shared string keys", "coverage":"Events listed by this third-party source; not a claim that every in-game activity is covered"}, "replace_native_categories":REPLACE_NATIVE_CATEGORIES, "replace_native_ids":REPLACE_NATIVE_IDS, "native_name_corrections":name_corrections, "categories":cats, "points":points}
    for icon in {c["icon"] for c in cats.values()} | {p["icon"] for p in points if "icon" in p}:
        if not (ROOT / ICON_FILES[icon]).is_file():
            raise FileNotFoundError(ROOT / ICON_FILES[icon])
    print(json.dumps({"points":len(points), "categories":dict(Counter(p["category"] for p in points)), "official_localization":len(points), "source_spelling_corrections":len(ALIASES)}, ensure_ascii=False, indent=2))
    if args.check:
        return
    backup = ROOT / "work/fh6-map-sources" / ("before-"+datetime.now().strftime("%Y%m%d-%H%M%S"))
    for rel in ["data/map_events.json","data/map_poi.json","data/map_names.json","data/map_icons.json","output/map.html"]:
        src = ROOT / rel
        if src.exists():
            dest = backup / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    def write(path: Path, value) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=1)+"\n", encoding="utf-8")
    write(ROOT / "data/map_events.json", events)
    for name in ["map_names", "map_icons"]:
        path = ROOT / "data" / (name+".json")
        data = {k:v for k,v in json.loads(path.read_text(encoding="utf-8")).items() if not k.startswith("EVENT_")}
        for p in points:
            if name == "map_names": data[p["id"]] = p["names"]
            elif p.get("icon"): data[p["id"]] = p["icon"]+".png"
        if name == "map_names":
            data.update({identity:value["names"] for identity,value in name_corrections.items()})
        write(path,data)
    from PIL import Image
    icon_dir = ROOT / "output/assets/map-icons"
    for icon in {c["icon"] for c in cats.values()} | {p["icon"] for p in points if "icon" in p}:
        image = Image.open(ROOT / ICON_FILES[icon]).convert("RGBA")
        image.save(icon_dir / (icon+".png"))
    path = ROOT / "data/map_poi.json"
    poi = merge_poi(json.loads(path.read_text(encoding="utf-8")), events)
    write(path, poi)
    (ROOT / "output/map.html").write_text(render(poi,"fh6_map_summer_4096.webp"),encoding="utf-8")
    print("Updated map.html; source snapshot and official localization keys saved in data/map_events.json")
    print("Backup:", backup)


if __name__ == "__main__":
    main()
