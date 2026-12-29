"""FH6 车辆数据库更新核心：比对 → 应用 → 缩略图 → 更新记录 → 备份/回滚。

只依赖标准库 + Pillow（站点构建本来就用到）。
所有路径相对项目根目录，工具在任意位置启动都不受影响。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from map_events import merge_poi as merge_event_poi, render as render_map_html  # noqa: E402
from map_background import load_background  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output"
SITE_DB = OUT / "FH6_车辆数据库_中文版.sqlite"
CAR_DIR = OUT / "assets" / "car"
DATA_DIR = ROOT / "data"
UPDATES_JSON = DATA_DIR / "updates.json"
SITE_META = DATA_DIR / "site.json"
ACQ_PATCH = DATA_DIR / "acq_patch.json"
MAP_POI = DATA_DIR / "map_poi.json"
MAP_DEFAULT = Path(r"C://Users//STWU//WorkBuddy//2026-11-06-17-53-22//fh6_analysis//out")
BACKUP_DIR = ROOT / "backups"
BUILD_SCRIPT = ROOT / "build_web.py"

DICT_TABLES = ["_中文字典", "_字段字典", "_枚举字典", "_表目录"]
CODE_FILES = [
    "build.py", "build_web.py", "web_template.py", "dictionary.py",
    "build_assets.py", "tables.py", "strtable.py", "field_names.py",
    "physics_dict.py", "updates_page.py",
    "tools/import_map_events.py", "tools/updater/map_events.py",
    "tools/updater/map_template.html", "tools/updater/map_mobile.py",
    "tools/import_map_background.py", "tools/updater/map_background.py",
    "tools/import_map_roads.py",
    "tools/import_official_map.py",
]
CLASS_ORDER = {0: "D", 1: "C", 2: "B", 3: "A", 4: "S1", 5: "S2", 6: "R", 7: "X"}

Logger = Callable[[str], None]


def _log_default(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- #
# 基础读取
# --------------------------------------------------------------------------- #
def _connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def site_stats() -> dict[str, Any]:
    """当前站点库概况，用于界面顶部展示。"""
    if not SITE_DB.exists():
        return {"cars": 0, "version": "", "updated": ""}
    con = _connect(SITE_DB)
    try:
        cars = con.execute("SELECT COUNT(*) FROM Data_Car").fetchone()[0]
    finally:
        con.close()
    meta = _read_json(SITE_META, {})
    return {"cars": cars, "version": meta.get("game_version", ""),
            "updated": meta.get("data_updated", "")}


# --------------------------------------------------------------------------- #
# 本地化（车名 / 品牌 / 枚举）
# --------------------------------------------------------------------------- #
_LOC_CACHE: dict[str, Any] = {}


def game_dir() -> Path:
    """本机最新安装的游戏数据目录；可用 FH6_GAME_DIR 覆盖。"""
    env = os.environ.get("FH6_GAME_DIR")
    if env:
        return Path(env)
    base = Path(r"H://WindowsApps")
    cands = []
    if base.exists():
        for p in base.glob("Microsoft.ForteBaseGame_*"):
            m = re.search(r"_(\d+(?:\.\d+){2,3})_", p.name)
            stripped = p / "media" / "stripped"
            if m and (stripped / "stringtables").exists():
                cands.append((tuple(int(x) for x in m.group(1).split(".")), stripped))
    if cands:
        return max(cands)[1]
    return Path(r"H://WindowsApps//Microsoft.ForteBaseGame_3.483.970.0_x64__8wekyb3d8bbwe//media//stripped")


class _ZipLocalizer:
    """只读 zip 里的 *.str，避免为了取车名把 openpyxl 等构建依赖拖进界面进程。"""

    def __init__(self, zip_path: Path) -> None:
        import zipfile
        self._zip = zip_path
        with zipfile.ZipFile(zip_path) as zf:
            self._members = set(zf.namelist())
        self._cache: dict[str, Any] = {}

    def table(self, name: str):
        if name not in self._cache:
            import zipfile
            from strtable import parse_str_bytes  # noqa: PLC0415
            member = f"{name}.str"
            if member not in self._members:
                return None
            with zipfile.ZipFile(self._zip) as zf:
                self._cache[name] = parse_str_bytes(zf.read(member))
        return self._cache[name]

    def get(self, table: str, column: str, row_id: Any, default: str = "") -> str:
        tbl = self.table(table)
        if tbl is None:
            return default
        return tbl.get(f"IDS_{column}_{row_id}", default)


def _localizers() -> dict[str, Any]:
    if _LOC_CACHE:
        return _LOC_CACHE
    sys.path.insert(0, str(ROOT))
    gd = game_dir()
    for lang in ("CHS", "CHT", "EN"):
        p = gd / "stringtables" / f"{lang}.zip"
        if p.exists():
            _LOC_CACHE[lang] = _ZipLocalizer(p)
    return _LOC_CACHE


def _loc(lang: str) -> Any:
    return _localizers().get(lang)


def new_car_entries(new_db: Path, ids: list[int]) -> list[dict[str, Any]]:
    """按 build.py 的规则，生成新车的中文字典行 + 展示信息。"""
    loc = _loc("CHS")
    con = _connect(new_db)
    try:
        m_make = {r[0]: loc.get("List_CarMake", "DisplayName", r[0])
                  for r in con.execute("SELECT ID FROM List_CarMake")} if loc else {}
        m_class = {r[0]: (r[1] or "").replace("CLASS_", "")
                   for r in con.execute("SELECT Id, BadgeTexturePathPrefix FROM CarClasses")}
        m_type = {r[0]: loc.get("List_CarType", "DisplayName", r[0])
                  for r in con.execute("SELECT Id FROM List_CarType")} if loc else {}
        m_fam = {r[0]: loc.get("List_FamilyModel", "DisplayName", r[0])
                 for r in con.execute("SELECT Id FROM List_FamilyModel")} if loc else {}
        m_body = {r[0]: loc.get("List_FamilyBody", "DisplayName", r[0])
                  for r in con.execute("SELECT Id FROM List_FamilyBody")} if loc else {}
        m_country = {r[0]: loc.get("List_Country", "Country", r[0])
                     for r in con.execute("SELECT CountryID FROM List_Country")} if loc else {}
        m_drive = {r[0]: loc.get("List_DriveType", "DisplayName", r[0])
                   for r in con.execute("SELECT ID FROM List_DriveType")} if loc else {}
        m_place = {r[0]: loc.get("List_EnginePlacement", "DisplayName", r[0])
                   for r in con.execute("SELECT ID FROM List_EnginePlacement")} if loc else {}
        m_cfg = {r[0]: r[1] for r in con.execute("SELECT ConfigID, EngineConfig FROM List_EngineConfig")}
        m_cyl = {r[0]: (f"{r[1]} 缸" if r[1] else "")
                 for r in con.execute("SELECT CylinderID, Number FROM List_Cylinders")}
        m_asp = {r[0]: loc.get("List_Aspiration", "DisplayName", r[0])
                 for r in con.execute("SELECT AspirationID FROM List_Aspiration")} if loc else {}

        out = []
        for cid in ids:
            row = con.execute("SELECT * FROM Data_Car WHERE Id=?", (cid,)).fetchone()
            if row is None:
                continue
            d = dict(row)
            brand = m_make.get(d["MakeID"], "")
            model = loc.get("Data_Car", "DisplayName", cid) if loc else ""
            short = loc.get("Data_Car", "ModelShort", cid) if loc else ""
            if not model:
                model = str(d.get("MediaName") or f"车辆 {cid}")
            full = model if (brand and model.startswith(brand)) else f"{brand} {model}".strip()
            out.append({
                "car": (cid, full, brand, model, short,
                        m_class.get(d["ClassID"], ""), m_type.get(d["CarTypeID"], "（未定义）"),
                        m_fam.get(d["FamilyModelID"], "（未定义）"), m_body.get(d["FamilyBodyID"], "（未定义）"),
                        m_country.get(d["CountryID"], "（未定义）"), m_drive.get(d["DriveTypeID"], "（未定义）"),
                        m_place.get(d["EnginePlacementID"], "（未定义）"), m_cfg.get(d["EngineConfigID"], "（未定义）"),
                        m_cyl.get(d["CylinderID"], "（未定义）"), m_asp.get(d["AspirationTypeId"], "（未定义）")),
                "id": cid, "name": full, "brand": brand, "model": model,
                "year": d.get("Year"), "cls": CLASS_ORDER.get(d.get("ClassID"), ""),
                "pi": d.get("PI"), "media": d.get("MediaName"),
            })
    finally:
        con.close()
    return out


# --------------------------------------------------------------------------- #
# 差异比对
# --------------------------------------------------------------------------- #
def _fmt_val(v: Any) -> Any:
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, bytes):
        return f"<{len(v)}B>"
    return v


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-6
    return a == b


# 官方「Series History」奖励车：数据库没有专门表，只有 OnDiscContent 赛季号；
# 雷诺 4L 还被塞进 BarnfindCars（其余 12 台谷仓车 OnDisc=0，只有它是 9），
# 因此这里用名单覆盖，避免被标成「车房宝物」。
SERIES_HISTORY = {
    1587: "Series history Reward",   # 1972 Mazda Cosmo 110S Series II
    3191: "Series history Reward",   # 1973 Lamborghini Espada 400
    3261: "Series history Reward",   # 1968 Renault 4L Export
}

REWARD_LABELS = {
    # 官方第 8 / 9 赛季季节赛奖励（数据库只给赛季号，具体奖励档位在这里补）
    4302: "季节赛奖励", 4274: "季节赛奖励", 1460: "季节赛奖励",
    4309: "季节赛奖励", 3188: "季节赛奖励",
    4327: "系列赛奖励（60 分）", 3898: "夏季赛奖励（15 分）",
    4071: "秋季赛奖励（15 分）", 2985: "冬季赛奖励（15 分）",
    2656: "春季赛奖励（15 分）",
}


def derive_acquisition(new_db: Path, ids: list[int]) -> tuple[dict[int, dict[str, Any]], int]:
    """从游戏库推断新车的获取方式与赛季。

    赛季以 `OnDiscContent.ReleaseOrder` 为准（车 → 上线赛季）；
    Car Pass 车看 `ContentOffers.ReleaseOrder`；
    奖励档位（Series/Summer…）数据库没有，用官方信息修正表补。
    """
    con = _connect(new_db)
    try:
        ond: dict[int, int] = {}
        for cid, ct, order in con.execute("SELECT ContentId, ContentType, ReleaseOrder FROM OnDiscContent"):
            try:
                if int(ct) == 1 and int(order) > 0:
                    ond[int(cid)] = int(order)
            except (TypeError, ValueError):
                continue
        offers: dict[int, int] = {}
        for cid, order, style in con.execute(
                "SELECT m.ContentId, o.ReleaseOrder, o.Style FROM ContentOffersMapping m "
                "JOIN ContentOffers o ON o.Id=m.OfferId"):
            try:
                if str(style).lower() == "car":
                    offers[int(cid)] = int(order or 0)
            except (TypeError, ValueError):
                continue
        barn = {r[0] for r in con.execute("SELECT CarId FROM BarnfindCars")}
        prize = {r[0] for r in con.execute("SELECT CarId FROM PrizeCars")}
        seasons = [v for v in list(ond.values()) + list(offers.values()) if v > 0]
        season = max(seasons) if seasons else 1

        out: dict[int, dict[str, Any]] = {}
        for cid in ids:
            sea = [ond[cid]] if cid in ond else ([offers[cid]] if cid in offers else [])
            if cid in offers:
                out[cid] = {"acq": "Car Pass", "sea": [offers[cid]], "cp": 1,
                            "src": f"ContentOffers.ReleaseOrder={offers[cid]}"}
            elif cid in SERIES_HISTORY:
                out[cid] = {"acq": SERIES_HISTORY[cid], "sea": sea, "cp": 0,
                            "src": "官方 Series History 名单（覆盖谷仓/奖品表）"}
            elif cid in REWARD_LABELS:
                out[cid] = {"acq": REWARD_LABELS[cid], "sea": sea, "cp": 0,
                            "src": f"OnDiscContent.ReleaseOrder={ond.get(cid, '?')} + 官方奖励档位"}
            elif cid in barn:
                out[cid] = {"acq": "车房宝物", "sea": sea, "cp": 0, "src": "BarnfindCars"}
            elif cid in prize:
                out[cid] = {"acq": "赛季赛奖励", "sea": sea, "cp": 0, "src": "PrizeCars"}
            else:
                out[cid] = {"acq": "Autoshow / Wheelspin", "sea": sea, "cp": 0,
                            "src": (f"OnDiscContent.ReleaseOrder={ond[cid]}" if cid in ond else "默认（车展 / 轮盘）")}
        return out, season
    finally:
        con.close()


def _jsonable(v: Any) -> Any:
    if isinstance(v, bytes):
        return f"<{len(v)}B>"
    if isinstance(v, float):
        return round(v, 6)
    return v


def diff_tables(old_con: sqlite3.Connection, new_con: sqlite3.Connection,
                car_ids: set[int]) -> list[dict[str, Any]]:
    """逐表逐行比对，并把行归到车辆上（Ordinal / CarId 列）。

    返回每张表的新增 / 删除 / 修改行，字段名用 _字段字典 的中文名。
    """
    field_cn: dict[tuple[str, str], str] = {}
    table_cn: dict[str, str] = {}
    if SITE_DB.exists():
        s = _connect(SITE_DB)
        try:
            for t, f, cn in s.execute("SELECT 表名,字段名,中文字段名 FROM _字段字典"):
                field_cn[(t, f)] = cn or f
            for t, cn in s.execute("SELECT 表名,中文表名 FROM _表目录"):
                table_cn[t] = cn or t
        finally:
            s.close()

    out: list[dict[str, Any]] = []
    tbls = [r[0] for r in new_con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    for t in sorted(tbls):
        if t.startswith("_") or t.startswith("sqlite_"):
            continue
        info = new_con.execute(f'PRAGMA table_info("{t}")').fetchall()
        if not info:
            continue
        cols = [r[1] for r in info]
        pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
        key_cols = pk or cols
        try:
            old_rows = {tuple(_jsonable(r[c]) for c in key_cols): {c: _jsonable(r[c]) for c in cols}
                        for r in old_con.execute(f'SELECT * FROM "{t}"')}
        except sqlite3.Error:
            continue
        new_rows = {tuple(_jsonable(r[c]) for c in key_cols): {c: _jsonable(r[c]) for c in cols}
                    for r in new_con.execute(f'SELECT * FROM "{t}"')}

        car_cols = [c for c in cols if c.lower() in ("ordinal", "carid")]

        def car_of(row: dict[str, Any]) -> int | None:
            for c in car_cols:
                v = row.get(c)
                try:
                    iv = int(v)
                except (TypeError, ValueError):
                    continue
                if iv in car_ids:
                    return iv
            return None

        def key_str(k: tuple[Any, ...]) -> str:
            return "|".join(str(x) for x in k)

        added, removed, changed = [], [], []
        for k, row in new_rows.items():
            if k not in old_rows:
                added.append({"key": key_str(k), "car": car_of(row),
                              "fields": [{"f": c, "cn": field_cn.get((t, c), c), "v": row[c]} for c in cols]})
        for k, row in old_rows.items():
            if k not in new_rows:
                removed.append({"key": key_str(k), "car": car_of(row),
                                "fields": [{"f": c, "cn": field_cn.get((t, c), c), "v": row[c]} for c in cols]})
        for k, row in new_rows.items():
            old = old_rows.get(k)
            if old is None:
                continue
            diff = [{"f": c, "cn": field_cn.get((t, c), c), "old": _jsonable(old[c]), "new": row[c]}
                    for c in cols if not _same(old[c], row[c])]
            if diff:
                changed.append({"key": key_str(k), "car": car_of(row), "changes": diff})

        if added or removed or changed:
            out.append({"t": t, "cn": table_cn.get(t, t),
                        "old": len(old_rows), "new": len(new_rows),
                        "added": added[:600], "removed": removed[:600], "changed": changed[:600],
                        "truncated": max(len(added), len(removed), len(changed)) > 600})
    return out


def diff_databases(old_db: Path, new_db: Path) -> dict[str, Any]:
    """比对两份游戏库：新增车、删除车、共同车的字段变化。"""
    if not old_db.exists() or not new_db.exists():
        raise FileNotFoundError("数据库文件不存在")

    old, new = _connect(old_db), _connect(new_db)
    try:
        cols = [r[1] for r in new.execute("PRAGMA table_info(Data_Car)")]
        a = {r["Id"]: dict(r) for r in old.execute("SELECT * FROM Data_Car")}
        b = {r["Id"]: dict(r) for r in new.execute("SELECT * FROM Data_Car")}
        if not a or not b:
            raise ValueError("Data_Car 为空，文件可能不是游戏数据库")

        new_ids = sorted(set(b) - set(a))
        gone_ids = sorted(set(a) - set(b))

        # 中文字段名 / 关联枚举：取站点库里的字典
        cn_map: dict[str, str] = {}
        enum_of: dict[str, str] = {}
        enum_zh: dict[tuple[str, str], str] = {}
        if SITE_DB.exists():
            s = _connect(SITE_DB)
            try:
                for r in s.execute("SELECT 字段名,中文字段名,关联枚举表 FROM _字段字典 WHERE 表名='Data_Car'"):
                    cn_map[r[0]] = r[1]
                    if r[2]:
                        enum_of[r[0]] = r[2]
                for r in s.execute("SELECT 枚举表,枚举ID,中文含义 FROM _枚举字典"):
                    enum_zh[(r[0], str(r[1]))] = r[2]
            finally:
                s.close()

        changes: list[dict[str, Any]] = []
        field_hits: dict[str, int] = {}
        for cid in sorted(set(a) & set(b)):
            ra, rb = a[cid], b[cid]
            diff = []
            for c in cols:
                if _same(ra[c], rb[c]):
                    continue
                cn = cn_map.get(c, c)
                old_v, new_v = _fmt_val(ra[c]), _fmt_val(rb[c])
                enum_name = enum_of.get(c)
                if enum_name:
                    old_v = enum_zh.get((enum_name, str(ra[c])), old_v)
                    new_v = enum_zh.get((enum_name, str(rb[c])), new_v)
                delta = None
                if isinstance(ra[c], (int, float)) and isinstance(rb[c], (int, float)):
                    delta = round(rb[c] - ra[c], 4)
                diff.append({"f": c, "cn": cn, "old": old_v, "new": new_v, "delta": delta})
                field_hits[c] = field_hits.get(c, 0) + 1
            if diff:
                changes.append({"id": cid, "changes": diff})

        # 逐表逐行比对（归到车辆）
        table_diffs = diff_tables(old, new, set(a) | set(b))
        tables = [{"t": x["t"], "cn": x["cn"], "old": x["old"], "new": x["new"],
                   "added": len(x["added"]), "removed": len(x["removed"]), "changed": len(x["changed"])}
                  for x in table_diffs]
        car_rows: dict[int, list[dict[str, Any]]] = {}
        for x in table_diffs:
            for rec in x["added"]:
                if rec["car"] is not None:
                    car_rows.setdefault(rec["car"], []).append(
                        {"t": x["t"], "cn": x["cn"], "key": rec["key"], "op": "added", "fields": rec["fields"]})
            for rec in x["removed"]:
                if rec["car"] is not None:
                    car_rows.setdefault(rec["car"], []).append(
                        {"t": x["t"], "cn": x["cn"], "key": rec["key"], "op": "removed", "fields": rec["fields"]})
            for rec in x["changed"]:
                if rec["car"] is not None:
                    car_rows.setdefault(rec["car"], []).append(
                        {"t": x["t"], "cn": x["cn"], "key": rec["key"], "op": "changed", "changes": rec["changes"]})
    finally:
        old.close()
        new.close()

    cars = new_car_entries(new_db, new_ids)
    return {
        "cars_before": len(a), "cars_after": len(b),
        "new_ids": new_ids, "gone_ids": gone_ids,
        "new_cars": cars, "changed_cars": changes,
        "field_hits": field_hits, "tables": tables,
        "table_diffs": table_diffs, "car_rows": car_rows,
    }


# --------------------------------------------------------------------------- #
# 应用更新
# --------------------------------------------------------------------------- #
def _copy_dict_tables(con: sqlite3.Connection, old_db: Path) -> None:
    con.execute("ATTACH DATABASE ? AS old", (str(old_db),))
    try:
        for t in DICT_TABLES:
            row = con.execute(
                "SELECT sql FROM old.sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
            if row is None:
                continue
            con.execute(f'DROP TABLE IF EXISTS main."{t}"')
            con.execute(row[0])
            con.execute(f'INSERT INTO main."{t}" SELECT * FROM old."{t}"')
        view = con.execute(
            "SELECT sql FROM old.sqlite_master WHERE type='view' AND name='vw_车辆总览'").fetchone()
        if view:
            con.execute('DROP VIEW IF EXISTS main."vw_车辆总览"')
            con.execute(view[0])
        con.commit()
    finally:
        con.execute("DETACH DATABASE old")


def _refresh_table_catalog(con: sqlite3.Connection) -> None:
    """_表目录 里记了行数/字段数，换库后要跟着更新。"""
    try:
        rows = con.execute("SELECT 表名 FROM _表目录").fetchall()
        for (t,) in rows:
            try:
                n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                k = len(con.execute(f'PRAGMA table_info("{t}")').fetchall())
                con.execute("UPDATE _表目录 SET 行数=?, 字段数=? WHERE 表名=?", (n, k, t))
            except sqlite3.Error:
                continue
        con.commit()
    except sqlite3.Error:
        pass


def _import_new_car_dict(con: sqlite3.Connection, entries: list[dict[str, Any]]) -> None:
    existing = {r[0] for r in con.execute("SELECT 车辆ID FROM _中文字典")}
    rows = [e["car"] for e in entries if e["id"] not in existing]
    if rows:
        con.executemany("INSERT INTO _中文字典 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        con.commit()


def strip_thumb_shadow(im):
    """去掉缩略图自带的半透明黑色阴影：alpha 1–179、RGB 暗且近中性的像素置透明。"""
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if 0 < a < 180:
                mx = r if r >= g and r >= b else (g if g >= b else b)
                mn = r if r <= g and r <= b else (g if g <= b else b)
                if mx < 90 and mx - mn < 30:
                    px[x, y] = (r, g, b, 0)
    return im


def make_thumbnail(src: Path, dest: Path, width: int = 420, quality: int = 80) -> None:
    from PIL import Image  # noqa: PLC0415

    im = Image.open(src).convert("RGBA")
    alpha = im.split()[3]
    bbox = alpha.getbbox()
    if bbox:
        im = im.crop(bbox)
    if im.width > width:
        h = round(im.height * width / im.width)
        im = im.resize((width, h), Image.LANCZOS)
    im = strip_thumb_shadow(im)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "WEBP", quality=quality, method=6)


def _find_thumb(folder: Path, cid: int) -> Path | None:
    if not folder or not folder.exists():
        return None
    pat = re.compile(rf"^thumbnail_{cid}(?:_big)?\.(dds|png|webp|tga|jpg|jpeg)$", re.I)
    cands = [p for p in folder.iterdir() if p.is_file() and pat.match(p.name)]
    if not cands:
        return None
    order = {".dds": 0, ".png": 1, ".webp": 2, ".tga": 3, ".jpg": 4, ".jpeg": 5}
    cands.sort(key=lambda p: order.get(p.suffix.lower(), 9))
    return cands[0]


def import_thumbnails(folder: Path, ids: list[int], log: Logger = _log_default) -> dict[str, Any]:
    ok, missing = [], []
    for cid in ids:
        src = _find_thumb(folder, cid)
        if not src:
            missing.append(cid)
            continue
        dest = CAR_DIR / f"{cid}.webp"
        big = CAR_DIR / "big" / f"{cid}.webp"
        make_thumbnail(src, dest)
        make_thumbnail(src, big, width=680, quality=82)
        ok.append(cid)
        log(f"  缩略图 {cid} ← {src.name}  ({dest.stat().st_size / 1024:.1f} KB)"
            f" + 大图 {big.stat().st_size / 1024:.1f} KB")
    return {"ok": ok, "missing": missing}


def _map_html(html: str, poi: list, img_name: str) -> str:
    """保留旧调用接口，使用站内模板，避免同步上游地图时丢失赛事功能。"""
    return render_map_html(poi, img_name, map_dir=OUT / "map")


def sync_map(src_dir: Path | None, log: Logger = _log_default) -> dict[str, Any] | None:
    """把地图项目的点位与底图同步到站点 output/map.html。

    返回本次点位变化（新增/删除/移动/改分类）；没有地图目录时返回 None（不阻断更新）。
    """
    src = Path(src_dir) if src_dir else MAP_DEFAULT
    html_path, poi_path = src / "fh6_map.html", src / "poi.json"
    img_jpg = src / "fh6_map_summer_4096.jpg"
    if not html_path.exists() or not poi_path.exists():
        log(f"  地图：未找到 {html_path} 或 poi.json，跳过")
        return None
    try:
        poi = json.loads(poi_path.read_text(encoding="utf-8"))
        html = html_path.read_text(encoding="utf-8")
    except Exception as exc:
        log(f"  地图：读取失败（{exc}），跳过")
        return None

    # 校准点位独立维护；覆盖旧端点/房产记录，重复同步也不会增添副本。
    poi = merge_event_poi(poi)

    dest_dir = OUT / "map"
    dest_dir.mkdir(parents=True, exist_ok=True)
    background = load_background(dest_dir)
    if background:
        img_name = background["image"]
        log(f"  地图：保留{background.get('label', '高清底图')}（{background['width']}×{background['height']}）")
    else:
        img_name = "fh6_map_summer_4096.webp"
        try:
            from PIL import Image  # noqa: PLC0415
            im = Image.open(img_jpg).convert("RGB")
            im.save(dest_dir / img_name, "WEBP", quality=86, method=6)
        except Exception:
            img_name = "fh6_map_summer_4096.jpg"
            if img_jpg.exists():
                shutil.copy2(img_jpg, dest_dir / img_name)

    (OUT / "map.html").write_text(_map_html(html, poi, img_name), encoding="utf-8")

    # 点位变化：id + 分类 + 坐标
    prev = {p[0]: p for p in _read_json(MAP_POI, []) if isinstance(p, list) and p}
    cur = {p[0]: p for p in poi if isinstance(p, list) and p}
    added = [k for k in cur if k not in prev]
    removed = [k for k in prev if k not in cur]
    moved = [k for k in cur if k in prev and any(
        (a != b if a is None or b is None else abs(float(a) - float(b)) > 0.05)
        for a, b in zip(cur[k][2:5], prev[k][2:5]))]
    recat = [k for k in cur if k in prev and cur[k][1] != prev[k][1]]
    cats: dict[str, int] = {}
    for p in poi:
        cats[p[1]] = cats.get(p[1], 0) + 1
    _write_json(MAP_POI, poi)

    log(f"  地图：{len(poi)} 个点位（新增 {len(added)} / 删除 {len(removed)} / 移动 {len(moved)} / 改类 {len(recat)}）")
    return {"total": len(poi), "added": added[:60], "removed": removed[:60],
            "moved": moved[:60], "recat": recat[:60], "cats": cats,
            "img": img_name, "src": str(src)}


def apply_map_only(src_dir: Path | None, log: Logger = _log_default) -> dict[str, Any]:
    """只同步地图并重建页面（游戏数据库没更新时用）。"""
    make_backup(version="map-only", log=log)
    info = sync_map(src_dir, log=log)
    if info is None:
        raise FileNotFoundError("地图数据目录里缺少 fh6_map.html 或 poi.json")
    hist = _read_json(UPDATES_JSON, [])
    if hist:
        hist[0]["map"] = info
        _write_json(UPDATES_JSON, hist)
    run_build(log)
    return info


def _swap_site_db(new_db: Path, entries: list[dict[str, Any]], log: Logger) -> None:
    tmp = SITE_DB.with_name("FH6_车辆数据库_中文版.new.sqlite")
    for suffix in ("", "-wal", "-shm"):
        p = SITE_DB.with_name(SITE_DB.name + suffix)
        if p.exists() and suffix:
            p.unlink()
    shutil.copy2(new_db, tmp)
    con = sqlite3.connect(tmp)
    try:
        _copy_dict_tables(con, SITE_DB)
        _import_new_car_dict(con, entries)
        _refresh_table_catalog(con)
        con.commit()
    finally:
        con.close()
    SITE_DB.unlink()
    tmp.replace(SITE_DB)
    log(f"  站点库已替换：{SITE_DB.name}（{SITE_DB.stat().st_size / 1024 / 1024:.1f} MB）")


# --------------------------------------------------------------------------- #
# 备份 / 回滚
# --------------------------------------------------------------------------- #
def list_backups() -> list[dict[str, Any]]:
    if not BACKUP_DIR.exists():
        return []
    out = []
    for p in sorted(BACKUP_DIR.glob("site-*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(p) as zf:
                info = json.loads(zf.read("manifest.json").decode("utf-8"))
        except Exception:
            info = {}
        out.append({"path": str(p), "name": p.name, "size": p.stat().st_size,
                    "created": info.get("created_at", ""), "version": info.get("version", ""),
                    "cars": info.get("cars", 0)})
    return out


def make_backup(version: str = "", log: Logger = _log_default) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = BACKUP_DIR / f"site-{stamp}.zip"
    manifest = {"created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "version": version, "cars": site_stats().get("cars", 0)}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        for rel in CODE_FILES:
            p = ROOT / rel
            if p.exists():
                zf.write(p, rel)
        for p in sorted(OUT.glob("*.html")):
            zf.write(p, f"output/{p.name}")
        if SITE_DB.exists():
            zf.write(SITE_DB, f"output/{SITE_DB.name}")
        for p in (UPDATES_JSON, SITE_META, ACQ_PATCH, MAP_POI,
                  DATA_DIR / "map_events.json", DATA_DIR / "map_names.json",
                  DATA_DIR / "map_icons.json", DATA_DIR / "map_roads.json"):
            if p.exists():
                zf.write(p, f"data/{p.name}")
    prune_backups(keep=3)
    log(f"  已备份网站源码：{path.name}（{path.stat().st_size / 1024 / 1024:.1f} MB）")
    return path


def prune_backups(keep: int = 3) -> None:
    items = sorted(BACKUP_DIR.glob("site-*.zip"), reverse=True)
    for p in items[keep:]:
        try:
            p.unlink()
        except OSError:
            pass


def rollback(backup_zip: Path, rebuild: bool = True, log: Logger = _log_default) -> None:
    if not backup_zip.exists():
        raise FileNotFoundError(backup_zip)
    log(f"回滚到 {backup_zip.name} …")
    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(backup_zip) as zf:
            zf.extractall(td)
            names = set(zf.namelist())
        # 备份里没有的记录文件，说明当时还不存在：回滚后要一并清掉，否则会留下"未来"的记录
        for rel in ("data/updates.json", "data/site.json", "data/acq_patch.json"):
            if rel not in names and (ROOT / rel).exists():
                (ROOT / rel).unlink()
                log(f"  移除 {rel}")
        tmp = Path(td)
        for p in tmp.rglob("*"):
            if p.is_dir() or p.name == "manifest.json":
                continue
            rel = p.relative_to(tmp)
            dest = ROOT / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            log(f"  恢复 {rel.as_posix()}")
    # 清掉回滚点之后新增的车辆缩略图
    if SITE_DB.exists() and CAR_DIR.exists():
        con = _connect(SITE_DB)
        ids = {str(r[0]) for r in con.execute("SELECT Id FROM Data_Car")}
        con.close()
        removed = 0
        for img in CAR_DIR.glob("*.webp"):
            if img.stem not in ids:
                img.unlink(missing_ok=True)
                removed += 1
        if removed:
            log(f"  清理新增缩略图 {removed} 张")
    if rebuild:
        run_build(log)


# --------------------------------------------------------------------------- #
# 构建 & 更新记录
# --------------------------------------------------------------------------- #
_BUILD_PY: str | None = None


def build_python() -> str:
    """找一个装了 openpyxl / zhconv 的解释器来跑 build_web.py。

    界面用的 Python（通常系统 3.11）只要带 tkinter + Pillow 就够了；
    构建脚本依赖更多，不能假设同一个解释器，所以这里逐个探测。
    """
    global _BUILD_PY
    if _BUILD_PY:
        return _BUILD_PY
    import shutil as _sh

    cands: list[str] = []
    env_py = os.environ.get("FH6_BUILD_PYTHON")
    if env_py:
        cands.append(env_py)
    cands.append(sys.executable)
    for name in ("python", "python3", "py"):
        p = _sh.which(name)
        if p:
            cands.append(p)
    # 本机常见安装位置（含 WorkBuddy 自带解释器）
    for pat in ("AppData/Local/Programs/Python/Python*/python.exe",
                ".workbuddy/binaries/python/versions/*/python.exe"):
        cands.extend(str(p) for p in sorted(Path.home().glob(pat), reverse=True))
    seen = set()
    for exe in cands:
        if not exe or exe in seen:
            continue
        seen.add(exe)
        try:
            r = subprocess.run([exe, "-c", "import openpyxl, zhconv"],
                               capture_output=True, timeout=30)
        except Exception:
            continue
        if r.returncode == 0:
            _BUILD_PY = exe
            return exe
    _BUILD_PY = sys.executable
    return _BUILD_PY


def run_build(log: Logger = _log_default) -> None:
    log("重建页面 …")
    r = subprocess.run([build_python(), str(BUILD_SCRIPT)], cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "")[-1500:]
        raise RuntimeError(f"build_web.py 失败：\n{tail}")
    for line in (r.stdout or "").strip().splitlines()[-6:]:
        log("  " + line)


def append_history(entry: dict[str, Any]) -> None:
    hist = _read_json(UPDATES_JSON, [])
    # 同一版本 + 同一数据库时间视为一次更新的重跑，覆盖旧记录而不是堆两条
    key = (entry.get("version"), entry.get("db_time"))
    hist = [e for e in hist if (e.get("version"), e.get("db_time")) != key]
    hist.insert(0, entry)
    # 只留最近 30 次，页面不用背着全部历史
    _write_json(UPDATES_JSON, hist[:30])


def _trim_changes(changes: list[dict[str, Any]], max_cars: int = 40, max_fields: int = 8) -> list[dict[str, Any]]:
    out = []
    for c in changes[:max_cars]:
        out.append({"id": c["id"], "name": c.get("name", ""), "changes": c["changes"][:max_fields]})
    return out


def apply_update(old_db: Path, new_db: Path, thumbs: Path | None,
                 version: str, db_time: str, log: Logger = _log_default,
                 acq: dict[int, dict[str, Any]] | None = None,
                 map_dir: Path | None = None) -> dict[str, Any]:
    """执行一次完整更新：备份 → 比对 → 换库 → 缩略图 → 更新记录 → 重建页面。"""
    log("① 备份当前网站 …")
    make_backup(version="", log=log)

    log("② 比对数据库 …")
    d = diff_databases(old_db, new_db)
    log(f"  车辆 {d['cars_before']} → {d['cars_after']}（新增 {len(d['new_ids'])}，减少 {len(d['gone_ids'])}）")
    name_of = {c["id"]: c["name"] for c in d["new_cars"]}
    if SITE_DB.exists():
        con = _connect(SITE_DB)
        for r in con.execute("SELECT 车辆ID, 完整车名 FROM _中文字典"):
            name_of.setdefault(r[0], r[1])
        con.close()
    for c in d["changed_cars"]:
        c["name"] = name_of.get(c["id"], f"车辆 {c['id']}")
    log(f"  已有车辆数据变化：{len(d['changed_cars'])} 台 / {sum(len(c['changes']) for c in d['changed_cars'])} 项")

    auto_acq, season = derive_acquisition(new_db, d["new_ids"])
    if acq:
        for cid, rec in acq.items():
            if int(cid) in auto_acq:
                auto_acq[int(cid)].update({k: rec[k] for k in ("acq", "sea", "cp") if k in rec})
    # 官方 Series History 名单里的老车也要纠正（它们不在本次新增里）
    con = _connect(new_db)
    try:
        for cid, label in SERIES_HISTORY.items():
            row = con.execute(
                "SELECT ReleaseOrder FROM OnDiscContent WHERE ContentId=? AND ContentType=1",
                (cid,)).fetchone()
            sea = [int(row[0])] if row and row[0] else []
            auto_acq[cid] = {"acq": label, "sea": sea, "cp": 0,
                             "src": "官方 Series History 名单（覆盖谷仓/奖品表）"}
    finally:
        con.close()
    new_count = len(d["new_ids"])
    log(f"  获取方式：新增 {new_count} 台已标注；另纠正 Series History {len(SERIES_HISTORY)} 台")

    log("③ 替换站点数据库（保留字典表）…")
    _swap_site_db(new_db, d["new_cars"], log)

    thumbs_res = {"ok": [], "missing": []}
    if thumbs:
        log("④ 导入缩略图 …")
        thumbs_res = import_thumbnails(thumbs, d["new_ids"], log=log)
        if thumbs_res["missing"]:
            log(f"  缺少缩略图：{thumbs_res['missing']}")

    car_diffs = []
    new_id_set = set(d["new_ids"])
    for cid, rows in d.get("car_rows", {}).items():
        if cid in new_id_set:      # 新车算「新增」，不算旧车数据变化
            continue
        car_diffs.append({"id": cid, "name": name_of.get(cid, f"车辆 {cid}"), "rows": rows})
    car_diffs.sort(key=lambda x: (-len(x["rows"]), x["id"]))

    stamp = datetime.now()
    entry = {
        "id": stamp.strftime("%Y%m%d-%H%M%S"),
        "version": version or "未命名版本",
        "db_time": db_time,
        "published_at": stamp.strftime("%Y-%m-%d %H:%M:%S"),
        "cars_before": d["cars_before"], "cars_after": d["cars_after"],
        "new_cars": [{
            **{k: c[k] for k in ("id", "name", "brand", "year", "cls", "pi", "media")},
            "acq": auto_acq.get(c["id"], {}).get("acq", ""),
            "sea": auto_acq.get(c["id"], {}).get("sea", []),
        } for c in d["new_cars"]],
        "changed_cars": d["changed_cars"],          # 完整差异，独立页面展示
        "changed_total": len(d["changed_cars"]),
        "changed_fields": sum(len(c["changes"]) for c in d["changed_cars"]),
        "thumbs": len(thumbs_res["ok"]),
        "tables": d["tables"],
        "car_diffs": car_diffs,
        "car_rows_total": sum(len(x["rows"]) for x in car_diffs),
    }
    patch = _read_json(DATA_DIR / "acq_patch.json", {})
    for cid, rec in auto_acq.items():
        patch[str(cid)] = {"acq": rec.get("acq", ""), "sea": rec.get("sea", []), "cp": rec.get("cp", 0)}
    _write_json(DATA_DIR / "acq_patch.json", patch)

    log("⑤ 同步地图点位 …")
    map_info = sync_map(map_dir, log=log)
    if map_info:
        entry["map"] = map_info

    append_history(entry)
    log(f"⑥ 写入更新记录（{len(entry['new_cars'])} 台新车，{entry['changed_total']} 台车数据调整）")
    _write_json(SITE_META, {"game_version": version or "", "data_updated": db_time})

    log("⑦ 重建页面 …")
    run_build(log)

    return {"diff": d, "thumbs": thumbs_res, "entry": entry, "backup": list_backups()[0] if list_backups() else None}


def preview_update(old_db: Path, new_db: Path) -> dict[str, Any]:
    """只读预览：给界面展示，不写任何文件。"""
    d = diff_databases(old_db, new_db)
    acq, season = derive_acquisition(new_db, d["new_ids"])
    for c in d["new_cars"]:
        c.update({k: acq[c["id"]][k] for k in ("acq", "sea", "cp", "src")})
    d["season"] = season
    d["acq"] = acq
    names: dict[int, str] = {}
    if SITE_DB.exists():
        con = _connect(SITE_DB)
        names = {r[0]: r[1] for r in con.execute("SELECT 车辆ID, 完整车名 FROM _中文字典")}
        con.close()
    names.update({c["id"]: c["name"] for c in d["new_cars"]})
    for c in d["changed_cars"]:
        c["name"] = names.get(c["id"], f"车辆 {c['id']}")
    d["names"] = names
    return d
