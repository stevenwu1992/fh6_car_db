# 地图赛事与活动补充数据

地图使用 245 个来自 ForzaGarage 公开互动地图的比赛、特技及活动入口，点位以
`EVENT_` 为 ID 前缀。当前原始点位表共 875 条：630 条保留的原生记录和 245 条来源记录。

2026-12-22 的第二次校准将旧测速、漂移、拓荒者端点及泛称房产入口替换成独立且具名的点位。
不再用多个区间端点的平均值作为这些项目的地图图标位置。拓荒者 11 个起点和 11 个终点独立显示。

数据来源：`https://forzagarage.com/map/`。
公开数据文件：`https://forzagarage.com/map/pois.json`。

## 名称和图标

第三方地图只提供名称、分类和世界 X/Z 坐标。名称按英文严格匹配本机游戏
`media/stripped/stringtables/EN.zip`，再通过同一字符串键读取 CHS.zip 和 CHT.zip。
不使用机器翻译，也不自动接受模糊匹配。八处来源拼写差异在导入脚本中逐项列明。
终点名称去掉来源添加的 Finish / Finish Gate 后，与起点使用同一官方项目名称；类别说明起终点。

测速、漂移等名称来自单数形式的 SpeedTrap.str、SpeedZone.str、DriftZone.str、Trailblazer.str，
避免误用语言包内保留的其他世界/旧版本文本。玩家房产来自 PlayerHouse.str，嘉年华名称来自 Landmarks.str。

三条原有赛道地标的名称已纠正：`POI·mountain_circuit` 为 Soni Circuit，
`POI·seaside_circuit` 为 Hokubu Circuit，`POI·seaside_offroad_circuit` 为 Sekibe Circuit。

图标从项目内已有的 `Horizon_Map` DDS 转换为 PNG，保存在
`output/assets/map-icons/`，没有引用第三方地图的在线图片。

用户口中的“拉力”在这批常规比赛中对应官方分类“泥地竞速赛”，进一步按
官方名称分为“攀爬赛”和“径道赛”；没有将其标成另一套“地平线拉力赛”类别。

## 文件职责

- `data/map_events.json`：第三方点位快照、来源、官方字符串表和键、分类、覆盖旧记录规则及地标名称纠正。
- `data/map_poi.json`：原生与补充点位的合并结果。
- `data/map_names.json`：供地图使用的官方简体、繁体及英文名称。
- `data/map_icons.json`：单点专用图标，例如歌利亚与其他决赛。
- `tools/updater/map_template.html`：地图前端模板，修改界面请改这里。
- `tools/updater/map_events.py`：合并数据并渲染模板，自动加入移动端支持。
- `tools/import_map_events.py`：重新读取公开数据、匹配本机官方名称和生成页面。

正常更新工具的 `sync_map()` 会重新合并补充数据，不会因上游地图缺少赛事而删除它们，
也不会在重复同步时添加副本。被替换的 SPEEDCAM、SPEEDZONE、DRIFT、TRAIL、ESTATE
原生记录及三个重复嘉年华地标不会重新进入地图。它使用站内模板，上游的 fh6_map.html 不再覆盖界面。

旧“房产 37”是泛称的原始入口记录，现改为参考地图中有官方名称的 8 个玩家房产。
三个嘉年华相关地标并入独立的嘉年华场地分类，避免同名重复标记。

## 分类控制

44 个非空分类每行均有可见的独立开关，4 个分组均有“全部显示/全部隐藏”按钮。
所有控制共用一个 active 状态集合，不再由基础图层单独强制显示已关闭的类别。
基础地标/特技复选框会反映其成员的全选、部分选中或全未选状态。
手机端调整分类时保留筛选面板，点击搜索结果仍会关闭面板并定位。

## 更新

在线更新：

```powershell
python tools/import_map_events.py
```

使用已经保存的公开数据，仅检查名称匹配、分类和图标是否齐全：

```powershell
python tools/import_map_events.py --source-json work/fh6-map-sources/pois.json --check
```

不带 `--check` 会保存数据、图标并重建 output/map.html；原文件会备份到
`work/fh6-map-sources/before-时间戳/`。更换游戏版本时可以通过 `--game-media` 指定 media 路径。
只重建页面时可使用现有 data/map_events.json，不需要联网或访问游戏文件。

回归检查：

```powershell
python -m unittest discover -s tools/tests -v
```

## 坐标和覆盖范围

新增数据使用现有底图的世界 X/Z 坐标系。抽查的 50 个同名地标坐标与原有地图精确重合，
因此没有对补充坐标另作缩放、旋转或偏移。除明确的替换规则和三条赛道名称纠正外，其余原生数据保留。

来源没有提供 Y，高度存为 JSON null；详情会说明高度未知，复制时只输出 X/Z。
这些坐标未逐个进入游戏复核。245 个是当前采用的来源条目数，不代表所有版本、赛季
和动态世界活动均已收录。来源输入可以使用本次会话保存于 work/fh6-map-sources/pois.json 的公开数据快照。
