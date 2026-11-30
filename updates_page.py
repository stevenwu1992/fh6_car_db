"""独立「数据更新记录」页面生成器。

放在单独 HTML 里，避免把逐车逐字段的完整差异塞进主页，拖慢首屏。
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
UPDATES_JSON = ROOT / "data" / "updates.json"


def _e(v: Any) -> str:
    return html.escape(str(v if v is not None else ""), quote=True)


ACQ_CN = {
    "Autoshow / Wheelspin": "车展 / 幸运转盘",
    "Autoshow": "车展",
    "Wheelspin": "幸运转盘",
}


def _acq(v: Any) -> str:
    return ACQ_CN.get(str(v), str(v or ""))


def _num(v: Any) -> str:
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        return f"{v:g}"
    return _e(v) if v is not None and v != "" else "—"


def _entry_html(u: dict[str, Any], latest: bool) -> str:
    cars = u.get("new_cars") or []
    chg = u.get("changed_cars") or []
    tables = u.get("tables") or []
    changed_total = u.get("changed_total", len(chg))
    field_total = u.get("changed_fields", sum(len(c.get("changes") or []) for c in chg))

    head = f"""
    <section class="entry">
      <div class="ehead">
        <div>
          <h2>{_e(u.get("version") or "未命名版本")}{'<span class="tag">最新</span>' if latest else ''}</h2>
          <p class="meta">数据库时间 <b>{_e(u.get("db_time") or "—")}</b>
            · 车辆 <b>{u.get("cars_before", "—")}</b> → <b>{u.get("cars_after", "—")}</b>
            · 新增 <b>{len(cars)}</b> 台
            · 数据调整 <b>{changed_total}</b> 台 / <b>{field_total}</b> 项</p>
        </div>
        <span class="stamp">更新于 {_e(u.get("published_at") or "—")}</span>
      </div>"""

    new_html = ""
    if cars:
        cards = "".join(
            f'<article class="car"><img src="assets/car/{int(c["id"])}.webp" alt="" loading="lazy" '
            f'onerror="this.style.visibility=\'hidden\'">'
            f'<div><b>{_e(c.get("name"))}</b>'
            f'<span class="spec">{_e(c.get("year"))} · {_e(c.get("cls"))} {_e(c.get("pi"))}</span>'
            f'<span class="acq">{_e(_acq(c.get("acq")))}'
            f'{(" · 第 " + "/".join(str(x) for x in c.get("sea") or []) + " 赛季") if c.get("sea") else ""}'
            f'</span></div></article>'
            for c in cars)
        new_html = f'<h3>新增车辆 <em>{len(cars)}</em></h3><div class="cars">{cards}</div>'

    chg_html = ""
    if chg:
        rows = []
        for c in chg:
            changes = c.get("changes") or []
            for j, x in enumerate(changes):
                car_cell = (f'<td class="car" rowspan="{len(changes)}"><b>{_e(c.get("name"))}</b>'
                            f'<span>#{_e(c.get("id"))}</span></td>') if j == 0 else ""
                delta = x.get("delta")
                delta_txt = "" if delta in (None, "") else (f"{delta:+g}" if isinstance(delta, (int, float)) else _e(delta))
                rows.append(f'<tr>{car_cell}<td>{_e(x.get("cn") or x.get("f"))}'
                            f'<span class="fld">{_e(x.get("f"))}</span></td>'
                            f'<td class="old">{_num(x.get("old"))}</td>'
                            f'<td class="new">{_num(x.get("new"))}</td>'
                            f'<td class="delta">{delta_txt}</td></tr>')
        note = ""
        if changed_total > len(chg):
            note = f'<p class="hint">仅列出前 {len(chg)} 台，共 {changed_total} 台有变化。</p>'
        chg_html = (f'<h3>已有车辆数据变动 <em>{changed_total} 台 / {field_total} 项</em></h3>'
                    f'<div class="tablewrap"><table class="changes"><thead><tr>'
                    f'<th style="width:230px">车辆</th><th style="width:200px">字段</th>'
                    f'<th style="width:150px">旧值</th><th style="width:150px">新值</th><th style="width:90px">变化</th>'
                    f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>{note}')

    tab_html = ""
    if tables:
        rows = "".join(
            f'<tr><td>{_e(t.get("t"))}</td><td>{_e(t.get("old"))}</td><td>{_e(t.get("new"))}</td>'
            f'<td>{"" if not isinstance(t.get("old"), int) or not isinstance(t.get("new"), int) else t["new"] - t["old"]:+d}</td></tr>'
            for t in tables)
        tab_html = (f'<details class="more"><summary>其他数据表行数变化（{len(tables)} 张）</summary>'
                    f'<table class="tables"><thead><tr><th>数据表</th><th>旧行数</th><th>新行数</th><th>变化</th></tr></thead>'
                    f'<tbody>{rows}</tbody></table></details>')

    return head + new_html + chg_html + tab_html + "</section>"


TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>数据更新记录 · Forza Horizon 6 车辆索引</title>
<script>
  try { if (localStorage.getItem("fh6-theme") === "dark") document.documentElement.dataset.theme = "dark"; } catch (e) {}
</script>
<style>
  @font-face{font-family:Selawik;src:url(assets/fonts/selawik-400.woff2) format("woff2");font-weight:400;font-display:swap}
  @font-face{font-family:Selawik;src:url(assets/fonts/selawik-600.woff2) format("woff2");font-weight:600;font-display:swap}
  :root{
    --paper:#fff;--paper-2:#f4f4f5;--ink:#111114;--ink-2:#33333a;--steel:#65656d;--steel-2:#8a8a93;
    --rule:#e3e3e6;--rule-soft:#eeeef0;--accent:#e8185f;--shadow:rgba(11,11,14,.08);
    --disp:Selawik,"Bahnschrift","Segoe UI","Microsoft YaHei UI","PingFang SC",sans-serif;
    --text:Selawik,"Segoe UI","Microsoft YaHei UI","PingFang SC",sans-serif;
    --mono:"Cascadia Mono",Consolas,monospace;
    color-scheme:light;
  }
  html[data-theme=dark]{
    --paper:#0b0b0e;--paper-2:#141419;--ink:#f4f4f7;--ink-2:#d6d6dd;--steel:#a0a0aa;--steel-2:#7c7c86;
    --rule:#2a2a31;--rule-soft:#222228;--accent:#ff2d6f;--shadow:rgba(0,0,0,.4);color-scheme:dark;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--paper-2);color:var(--ink);font:400 14px/1.65 var(--text)}
  header.top{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:14px;flex-wrap:wrap;
    padding:14px 22px;background:var(--paper);border-bottom:1px solid var(--rule)}
  header.top a.back{color:var(--steel);text-decoration:none;font-size:13px}
  header.top a.back:hover{color:var(--ink)}
  header.top h1{margin:0;font:600 17px/1.2 var(--disp);letter-spacing:-.01em}
  header.top .sp{flex:1}
  header.top button{padding:7px 12px;border:1px solid var(--rule);border-radius:99px;background:none;
    color:var(--ink-2);cursor:pointer;font:500 12.5px/1 var(--text)}
  main{max-width:1040px;margin:0 auto;padding:20px 22px 80px}
  .entry{background:var(--paper);border:1px solid var(--rule);border-radius:6px;padding:20px 22px;margin-bottom:18px}
  .ehead{display:flex;gap:12px;align-items:flex-start;flex-wrap:wrap}
  .ehead h2{margin:0 0 4px;font:600 22px/1.2 var(--disp)}
  .ehead .tag{display:inline-block;margin-left:8px;padding:3px 8px;border:1px solid var(--accent);
    border-radius:99px;color:var(--accent);font:600 10.5px/1 var(--mono);letter-spacing:.06em;vertical-align:3px}
  .meta{margin:0;color:var(--steel);font-size:12.5px}
  .meta b{color:var(--ink)}
  .stamp{margin-left:auto;color:var(--steel-2);font-size:12px;white-space:nowrap}
  h3{margin:22px 0 10px;font:600 13px/1.3 var(--text);letter-spacing:.05em;color:var(--steel)}
  h3 em{font-style:normal;color:var(--ink);margin-left:6px;letter-spacing:0}
  .cars{display:grid;grid-template-columns:repeat(auto-fill,minmax(215px,1fr));gap:10px}
  .car{display:flex;align-items:center;gap:10px;padding:8px 10px;border:1px solid var(--rule-soft);
    border-radius:5px;background:var(--paper-2)}
  .car img{width:92px;height:52px;object-fit:contain;flex:none}
  .car b{display:block;font-size:12.5px;line-height:1.35}
  .car span{display:block;color:var(--steel);font-size:11.5px;margin-top:2px}
  .car .spec{margin-top:3px}
  .car .acq{color:var(--steel-2);font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .tablewrap{overflow:auto;border:1px solid var(--rule-soft);border-radius:5px}
  table{width:100%;border-collapse:collapse;font-size:12.5px}
  th,td{padding:7px 10px;border-bottom:1px solid var(--rule-soft);text-align:left;vertical-align:top}
  th{background:var(--paper-2);font-weight:600;color:var(--steel);white-space:nowrap}
  tbody tr:last-child td{border-bottom:0}
  td.car b{display:block;font-size:12.5px}
  td.car span{color:var(--steel-2);font-size:11px}
  .fld{display:block;color:var(--steel-2);font:400 10.5px/1.3 var(--mono)}
  td.old{color:var(--steel)}
  td.new{font-weight:600;color:var(--accent)}
  td.delta{font:500 11.5px/1.3 var(--mono);color:var(--steel)}
  .hint{margin:8px 0 0;color:var(--steel);font-size:12px}
  details.more{margin-top:18px;border-top:1px dashed var(--rule);padding-top:12px}
  details.more summary{cursor:pointer;font-size:12.5px;color:var(--steel)}
  details.more table{margin-top:10px}
  .empty{background:var(--paper);border:1px solid var(--rule);border-radius:6px;padding:40px;text-align:center;color:var(--steel)}
  footer{color:var(--steel-2);font-size:12px;text-align:center;margin-top:10px}
  @media(max-width:720px){
    .stamp{margin-left:0;width:100%}
    .car img{width:70px;height:40px}
    th,td{padding:6px 8px}
  }
</style>
</head>
<body>
<header class="top">
  <a class="back" href="zh-hans.html">← 返回车辆索引</a>
  <h1>数据更新记录</h1>
  <span class="sp"></span>
  <button id="theme">切换明暗</button>
</header>
<main>
__ENTRIES__
<footer>记录随每次游戏数据更新自动生成 · 仅列出数据库层面的变化</footer>
</main>
<script>
  document.getElementById("theme").onclick = () => {
    const dark = document.documentElement.dataset.theme === "dark";
    if (dark) delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = "dark";
    try { localStorage.setItem("fh6-theme", dark ? "light" : "dark"); } catch (e) {}
  };
</script>
</body>
</html>
"""


def render(entries: list[dict[str, Any]] | None = None) -> str:
    if entries is None:
        try:
            entries = json.loads(UPDATES_JSON.read_text(encoding="utf-8"))
        except Exception:
            entries = []
    body = "".join(_entry_html(u, i == 0) for i, u in enumerate(entries))
    if not body:
        body = '<p class="empty">还没有更新记录。游戏数据更新后，这里会按时间倒序列出新增车辆与每一项数据变化。</p>'
    return TEMPLATE.replace("__ENTRIES__", body)
