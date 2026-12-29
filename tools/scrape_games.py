#!/usr/bin/env python3
"""抓取 Fandom FH6 车辆页的 {{game|...}} 模板，生成 data/car_games.json（详情页「登场系列」）。

一次性脚本：需要能访问 forza.fandom.com（本机代理 127.0.0.1:7890）。
用法（在任意目录）：python tools/scrape_games.py
"""
import os, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
os.chdir(ROOT)
import json,re,unicodedata,difflib,urllib.request,urllib.parse,time,html
PROXY="http://127.0.0.1:7890"
opener=urllib.request.build_opener(urllib.request.ProxyHandler({"http":PROXY,"https":PROXY}))
def get(url):
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
    for i in range(4):
        try:
            with opener.open(req,timeout=60) as r: return r.read().decode("utf-8")
        except Exception as e:
            time.sleep(2+i*2)
    raise RuntimeError("fail "+url)

# 1 list page rows
h=json.loads(get("https://forza.fandom.com/api.php?action=parse&page=Forza_Horizon_6/Cars&prop=text&format=json&formatversion=2"))["parse"]["text"]
rows=re.findall(r'<tr>\s*<td style="text-align: left; padding-left: 2px">.*?<a href="/wiki/([^"]+)"[^>]*>([^<]+)</a>\s*(\d{4})', h, re.S)
def norm(s):
    s=unicodedata.normalize("NFKD",s).encode("ascii","ignore").decode().lower()
    return re.sub(r'[^a-z0-9]+',' ',s).strip()
# 2 our cars from site payload
s=pathlib.Path("output/zh-hans.html").read_text(encoding="utf-8"); m=re.search(r"const DATA\s*=\s*",s); d,_=json.JSONDecoder().raw_decode(s[m.end():])
ci={k:i for i,k in enumerate(d["cols"])}
cars=[(r[ci["id"]],str(r[ci["year"]]),r[ci["name_en"]]) for r in d["rows"]]
# year lookup from raw list
raw={}
for slug,name,yr in rows:
    raw.setdefault(yr,[]).append((slug,html.unescape(name),norm(html.unescape(name))))
matched={}
for cid,yr,name in cars:
    n=norm(name); cand=raw.get(yr,[])
    hit=next((c for c in cand if c[2]==n),None)
    if not hit and cand:
        best=max(cand,key=lambda c:difflib.SequenceMatcher(None,n,c[2]).ratio())
        if difflib.SequenceMatcher(None,n,best[2]).ratio()>=0.80: hit=best
    if not hit:
        # 去掉 Forza Edition / Traffic 再匹配
        base=re.sub(r'\s+(Forza Edition|Traffic|Welcome Pack)$','',name,flags=re.I)
        nb=norm(base)
        cand2=raw.get(yr,[])
        hit=next((c for c in cand2 if c[2]==nb),None)
        if not hit and cand2:
            best=max(cand2,key=lambda c:difflib.SequenceMatcher(None,nb,c[2]).ratio())
            if difflib.SequenceMatcher(None,nb,best[2]).ratio()>=0.80: hit=best
    if hit: matched[cid]=hit[0]
print("matched",len(matched),"of",len(cars))
# 3 batch wikitext
titles=list(dict.fromkeys(urllib.parse.unquote(v) for v in matched.values()))
games={}
for i in range(0,len(titles),50):
    chunk=titles[i:i+50]
    q=urllib.parse.quote("|".join(chunk))
    url=f"https://forza.fandom.com/api.php?action=query&prop=revisions&rvprop=content&rvslots=main&format=json&formatversion=2&redirects=1&titles={q}"
    js=json.loads(get(url))
    norm_map={}
    for p in js.get("query",{}).get("pages",[]):
        if p.get("missing"): continue
        t=p.get("title","")
        try: txt=p["revisions"][0]["slots"]["main"]["content"]
        except Exception: continue
        mm=re.search(r"\{\{\s*game\s*\|([^}]*)\}\}", txt, re.I)
        flags=[]
        if mm:
            for part in mm.group(1).split("|"):
                kv=part.split("=")
                if len(kv)==2 and kv[1].strip().lower() in ("y","yes","1","true"):
                    flags.append(kv[0].strip().lower())
        norm_map[t.replace(" ","_")]=flags
        norm_map[t]=flags
    for cid,slug in matched.items():
        key=urllib.parse.unquote(slug).replace("_"," ")
        if key in norm_map: games[cid]=norm_map[key]
        else:
            for k,v in norm_map.items():
                if k.replace("_"," ").lower()==key.lower(): games[cid]=v; break
    print("batch",i,"done",len(games))
# fallback: unmatched / no flags => fh6 only
for cid,yr,name in cars:
    if cid not in games or not games[cid]: games[cid]=["fh6"]
allflags=sorted({f for v in games.values() for f in v})
print("flags",allflags)
json.dump({str(k):v for k,v in games.items()},open("data/car_games.json","w",encoding="utf-8"),ensure_ascii=False,indent=0)
print("saved",len(games))
