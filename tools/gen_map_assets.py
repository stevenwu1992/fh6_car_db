#!/usr/bin/env python3
"""从游戏语言包生成老版地标三语名称与地标图标（data/map_names.json / data/map_icons.json）。

注意：当前地标/赛事名称与图标已由 tools/import_map_events.py + data/map_events.json 维护；
本脚本仅作历史兜底，重新运行会覆盖 data/map_names.json 中地标部分，请先备份。
用法（在任意目录）：python tools/gen_map_assets.py
"""
import os, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
import json,zipfile,re
from PIL import Image
from build import GAME_DIR
def strings(b):
    out=[]
    for part in b.split(b"\x00"):
        try: s=part.decode("utf-8")
        except: continue
        if len(s)>=2 and not any(ord(c)<32 and c not in "\n\t" for c in s): out.append(s)
    return out
def get(lang,f):
    return strings(zipfile.ZipFile(GAME_DIR/"stringtables"/f"{lang}.zip").read(f))
land={}
for lang,skip in (("EN","VIEW"),("CHS","查看"),("CHT","檢視")):
    ss=get(lang,"Landmarks.str"); i=ss.index(skip); land[lang]=ss[i+1:i+1+75]
en_names=land["EN"]; idx={n:i for i,n in enumerate(en_names)}
M={
"airfield":"Ito Airfield","akihabara":"Akihabara Electric Town","arashiyama_bamboo_forest":"Arashiyama Bamboo Forest",
"bandai_azuma_skyline":"Bandai Azuma Skyline","bandai_azuma_snow_corridor":"Tateyama Kurobe Alpine Route",
"cedar_lane":"Cedar Avenue","cherry_fields":"Shibazakura Lawn Cherry Fields","daikoku_parking_lot":"Daikoku Parking Area",
"docks":"Tokyo City Docks","drift_circuit":"Shimanoyama Drift Circuit","edogawa_baseball_stadium":"Edogawa Baseball Stadium",
"festival_site":"Horizon Festival Site","fuji_shibazakura":"Fuji Shibazakura","ginkgo_avenue":"Meiji Jingu Gaien Gingko Avenue",
"golf_course":"Naruo Golf Course","hakone_nanamagari":"Hakone Nanamagari","hirosaki_castle":"Hirosaki Castle",
"hotel_area_06":"Hotel Thunderbird","inakadate_tanbo_rice_art":"Inakadate Tanbo Rice Art","ine":"Ine",
"irabuohashi_bridge":"Irabuohashi Bridge","izu_skyline":"Izu Skyline","jodogahama_beach":"Jodogahama Beach",
"kinkaku_ji_temple":"Kinkaku-ji Temple","kitayama_big_daisugi":"Kitayama Big Daisugi","lake_nukabira":"Lake Nukabira",
"lake_viewing_platform":"Lake Viewing Platform","legend_island_circuit":"Legend Island Circuit",
"legend_island_festival_site":"Horizon Legend Island Festival Site","loop_bridge":"Kawazu Nanadaru Loop Bridge",
"mall_cut_through":"Tokyo City Broadway","matsumi_great_bridge":"Matsumi Great Bridge","meoto_iwa":"Meoto Iwa Rock",
"minami_awa_double_road":"Minami Awa Double Road","mountain_circuit":"Hokubu Circuit","mt_haruna":"Mt. Haruna",
"narai_juku_hot_springs":"Narai-Juku","norikura_skyline":"Norikura Skyline","okishinaimura":"Okishinaimura",
"okuibuki_parking_lot":"Okuibuki Parking Area","osaka_tunnels":"Osaka Tunnels","oyashirazu_cliff_tunnels":"Oyashirazu Cliff Tunnels",
"plains_settlement":"Sawamura","radio_towers":"Radio Towers","railway_mall_cut_through":"Tokyo Railway Station Cut Through",
"rainbow_bridge":"Rainbow Bridge","rollercoaster_road":"Rollercoaster Road","ruriko_ji_temple":"Ruriko-ji Temple",
"satta_pass":"Satta Pass","seabed_road":"Seabed Road","seaside_circuit":"Sekibe Circuit",
"seaside_offroad_circuit":"Soni Circuit","seaside_park":"Seaside Park","sekibe_kaijo_bridge":"Sekibe Kaijo Bridge Road",
"shibuya_crossing":"Shibuya Crossing","shikisai_no_oka":"Shikisai-no-oka","shinjuku_national_garden":"Shinjuku Gyoen National Garden",
"shirakawa_go":"Shirakawa-go","ski_resort":"Sotoyama Ski Resort","snow_monster_forest":"Snow Monster Forest",
"soni_highlands":"Soni Highlands","spaceport":"Irokawa Space Center","stadium":"Horizon Stadium",
"sunflower_farm":"Hokuryu Sunflower Farm","tatsumi_parking_lot":"Tatsumi Parking Area","tea_farm":"Tea Farm",
"temple_of_nachi_falls":"Temple of Nachi Falls","tokyo_railway_station":"Tokyo Railway Station","tokyo_tower":"Tokyo Tower",
"torii_gate":"Torii Gate","venus_line":"Venus Line","wind_farm":"Wind Farm",
"yahikoyama_panorama_ropeway":"Yahikoyama Ropeway","yoshinoyama":"Yoshinoyama",
}
# 补一个：festival_site_parking_lot 复用 Horizon Festival Site
M["festival_site_parking_lot"]="Horizon Festival Site"

poi=json.load(open("data/map_poi.json",encoding="utf-8"))
names={}
for p in poi:
    if p[1]=="LANDMARK":
        slug=p[0].split("·",1)[1]
        en=M.get(slug)
        if en and en in idx:
            i=idx[en]; names[p[0]]={"en":en,"zh":land["CHS"][i],"tw":land["CHT"][i]}
# 区间（沿用 ID 顺序）
zones={}
for lang in ("EN","CHS","CHT"):
    zones[lang]={"SPEEDZONE":get(lang,"SpeedZone.str")[1:31],
                 "DRIFT":get(lang,"DriftZones.str")[2:22],
                 "TRAIL":get(lang,"Trailblazers.str")[4:16]}
def base_zone(pid):
    m=re.match(r"^(SPEEDCAMERAZONE|DRIFTZONEMARKER|TRAILBLAZER)_(\d+)",pid)
    return m.group(0) if m else None
for cat,key in (("SPEEDZONE","SPEEDZONE"),("DRIFT","DRIFT"),("TRAIL","TRAIL")):
    ids=[]
    for p in poi:
        if p[1]!=cat: continue
        b=base_zone(p[0])
        if b and b not in ids: ids.append(b)
    ids.sort()
    for i,b in enumerate(ids):
        if i<len(zones["EN"][key]):
            names[b]={"en":zones["EN"][key][i],"zh":zones["CHS"][key][i],"tw":zones["CHT"][key][i]}
json.dump(names,open("data/map_names.json","w",encoding="utf-8"),ensure_ascii=False,indent=0)

# 地标图标：按 slug 对齐 DDS，缺的用别名
src=pathlib.Path("Horizon_Map/icons/MapIcons/Landmarks/Swatchbin Converter")
out=pathlib.Path("output/assets/map-icons"); out.mkdir(parents=True,exist_ok=True)
alias={
"bandai_azuma_snow_corridor":"snow_road","cedar_lane":"cedar_avenue","festival_site":"stadium",
"festival_site_parking_lot":"stadium","golf_course":"naruo_golf_course","hotel_area_06":"hotel",
"ine":"ine","irabuohashi_bridge":"irobuohashi_bridge","kinkaku_ji_temple":"kinakuji_temple",
"legend_island_festival_site":"legend_island_circuit","mall_cut_through":"nakano_broadway",
"meoto_iwa":"meoto_iwa_rock","narai_juku_hot_springs":"narai_juku","shirakawa_go":"shirakawa_go",
"temple_of_nachi_falls":"nachi_falls","tokyo_railway_station":"railway_mall_cut_through",
"yoshinoyama":"yoshinoyama",
}
icons={}
def find_dds(slug):
    for pre in ("landmark_place_","landmark_biome_","landmark_town_"):
        f=src/f"{pre}{slug}.dds"
        if f.exists(): return f
    if slug in alias:
        for pre in ("landmark_place_","landmark_biome_","landmark_town_"):
            f=src/f"{pre}{alias[slug]}.dds"
            if f.exists(): return f
    return None
missing=[]
for p in poi:
    if p[1]!="LANDMARK": continue
    slug=p[0].split("·",1)[1]
    dds=find_dds(slug)
    if not dds: missing.append(slug); continue
    im=Image.open(dds).convert("RGBA")
    canvas=Image.new("RGBA",(96,96),(0,0,0,0)); im.thumbnail((96,96),Image.LANCZOS)
    canvas.alpha_composite(im,((96-im.width)//2,(96-im.height)//2))
    fn=f"landmark_{slug}.png"; canvas.save(out/fn); icons[p[0]]=fn
json.dump(icons,open("data/map_icons.json","w",encoding="utf-8"),ensure_ascii=False,indent=0)
print("names",len(names),"icons",len(icons),"missing",missing)
