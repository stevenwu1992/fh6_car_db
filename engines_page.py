"""引擎目录独立页：列出全部引擎，点击跳回车辆索引并按引擎筛选。"""

from __future__ import annotations

import html
from typing import Any


def _e(v: Any) -> str:
    return html.escape(str(v if v is not None else ""), quote=True)


def _num(v: Any) -> str:
    return f"{v:,}" if isinstance(v, int) else _e(v)


def render(engines: list[dict[str, Any]]) -> str:
    rows = []
    for e in engines:
        total = (e.get("stock") or 0) + (e.get("swap") or 0)
        rows.append(
            f'<tr data-q="{_e((e.get("name") or "").lower())} {_e(e.get("id"))}">'
            f'<td class="nm"><b>{_e(e.get("name") or "—")}</b><span>ID {_e(e.get("id"))}</span></td>'
            f'<td>{_num(e.get("stock"))}</td><td>{_num(e.get("swap"))}</td><td><b>{_num(total)}</b></td>'
            f'<td class="act"><a href="zh-hans.html?eng={_e(e.get("id"))}">查看车辆 →</a></td></tr>')
    body = ("".join(rows) if rows else
            '<tr><td colspan="5" class="empty">没有引擎数据</td></tr>')
    total_eng = len(engines)
    stock_only = sum(1 for e in engines if (e.get("stock") or 0) and not (e.get("swap") or 0))

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>引擎目录 · Forza Horizon 6 车辆索引</title>
<script>
try {{ if (localStorage.getItem("fh6-theme") === "dark") document.documentElement.dataset.theme = "dark"; }} catch (e) {{}}
</script>
<style>
  @font-face{{font-family:Selawik;src:url(assets/fonts/selawik-400.woff2) format("woff2");font-weight:400;font-display:swap}}
  @font-face{{font-family:Selawik;src:url(assets/fonts/selawik-600.woff2) format("woff2");font-weight:600;font-display:swap}}
  :root{{--paper:#fff;--paper-2:#f4f4f5;--ink:#111114;--ink-2:#33333a;--steel:#65656d;--steel-2:#8a8a93;
    --rule:#e3e3e6;--rule-soft:#eeeef0;--accent:#e8185f;--shadow:rgba(11,11,14,.08);
    --disp:Selawik,"Bahnschrift","Segoe UI","Microsoft YaHei UI","PingFang SC",sans-serif;
    --text:Selawik,"Segoe UI","Microsoft YaHei UI","PingFang SC",sans-serif;--mono:"Cascadia Mono",Consolas,monospace;
    color-scheme:light}}
  html[data-theme=dark]{{--paper:#0b0b0e;--paper-2:#141419;--ink:#f4f4f7;--ink-2:#d6d6dd;--steel:#a0a0aa;
    --steel-2:#7c7c86;--rule:#2a2a31;--rule-soft:#222228;--accent:#ff2d6f;--shadow:rgba(0,0,0,.4);color-scheme:dark}}
  *{{box-sizing:border-box}}
  body{{margin:0;background:var(--paper-2);color:var(--ink);font:400 14px/1.65 var(--text)}}
  header.top{{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:14px;flex-wrap:wrap;
    padding:14px 22px;background:var(--paper);border-bottom:1px solid var(--rule)}}
  header.top a.back{{color:var(--steel);text-decoration:none;font-size:13px}}
  header.top a.back:hover{{color:var(--ink)}}
  header.top h1{{margin:0;font:600 17px/1.2 var(--disp);letter-spacing:-.01em}}
  header.top .sp{{flex:1}}
  header.top input{{width:min(300px,42vw);padding:8px 12px;border:1px solid var(--rule);border-radius:99px;
    background:var(--paper);color:var(--ink);font:400 13px/1.2 var(--text);outline:none}}
  header.top input:focus{{border-color:var(--accent)}}
  header.top button{{padding:7px 12px;border:1px solid var(--rule);border-radius:99px;background:none;
    color:var(--ink-2);cursor:pointer;font:500 12.5px/1 var(--text)}}
  main{{max-width:1040px;margin:0 auto;padding:20px 22px 70px}}
  .stats{{display:flex;gap:22px;flex-wrap:wrap;padding:14px 18px;background:var(--paper);
    border:1px solid var(--rule);border-radius:6px;margin-bottom:14px;color:var(--steel);font-size:12.5px}}
  .stats b{{color:var(--ink);font:600 20px/1 var(--disp);margin-right:6px}}
  .tablewrap{{background:var(--paper);border:1px solid var(--rule);border-radius:6px;overflow:auto}}
  table{{width:100%;border-collapse:collapse;font-size:13px}}
  th,td{{padding:10px 14px;border-bottom:1px solid var(--rule-soft);text-align:left;vertical-align:middle}}
  th{{background:var(--paper-2);color:var(--steel);font-weight:600;white-space:nowrap;position:sticky;top:0}}
  tr:last-child td{{border-bottom:0}}
  td.nm b{{display:block;font-weight:600}}
  td.nm span{{color:var(--steel-2);font:400 11px/1.3 var(--mono)}}
  td.act a{{color:var(--accent);text-decoration:none;font-weight:600;white-space:nowrap}}
  td.act a:hover{{text-decoration:underline}}
  tr.hide{{display:none}}
  td.empty{{text-align:center;color:var(--steel);padding:40px}}
  .hint{{color:var(--steel);font-size:12px;margin:10px 2px 0}}
  @media(max-width:640px){{
    header.top input{{width:100%;order:5}}
    th,td{{padding:8px 10px}}
    th:nth-child(3),td:nth-child(3){{display:none}}
  }}
</style>
</head>
<body>
<header class="top">
  <a class="back" href="zh-hans.html">← 返回车辆索引</a>
  <h1>引擎目录</h1>
  <span class="sp"></span>
  <input id="q" type="search" placeholder="搜索引擎名 / 引擎 ID" aria-label="搜索引擎">
  <button id="theme">切换明暗</button>
</header>
<main>
  <div class="stats">
    <span><b>{total_eng}</b>个引擎</span>
    <span><b>{stock_only}</b>个仅原厂</span>
    <span>点击「查看车辆」跳回首页并按该引擎筛选</span>
  </div>
  <div class="tablewrap">
    <table><thead><tr><th>引擎</th><th>原厂安装</th><th>可改装</th><th>合计车辆</th><th></th></tr></thead>
    <tbody id="rows">{body}</tbody></table>
  </div>
  <p class="hint">「可改装」指该引擎可作为换装引擎装到其他车上；同一台车多个等级只计一次。</p>
</main>
<script>
  document.getElementById("q").oninput = e => {{
    const q = e.target.value.trim().toLowerCase();
    document.querySelectorAll("#rows tr").forEach(tr => {{
      tr.classList.toggle("hide", !!q && !(tr.dataset.q || "").includes(q));
    }});
  }};
  document.getElementById("theme").onclick = () => {{
    const dark = document.documentElement.dataset.theme === "dark";
    if (dark) delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = "dark";
    try {{ localStorage.setItem("fh6-theme", dark ? "light" : "dark"); }} catch (e) {{}}
  }};
</script>
</body>
</html>
"""
