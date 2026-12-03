# FH6 车辆数据库 · 更新工具

一个本地桌面工具：游戏更新后，拿旧/新两份 `gamedbRC.decrypted.sqlite` 比一比，
把新增车辆、数据变化、缩略图一次性并进网站，并生成「数据更新记录」。

**不会自动发布线上版本**，只改本地 `output/` 并重建页面，确认满意后再自己提交/部署。

## 启动

双击 `tools/updater/启动更新工具.bat`，或：

```bash
py -3 tools\updater\app.py
```

启动脚本会自动探测带 `tkinter + Pillow` 的解释器（优先 `py -3`，再退回系统 Python 3.11），
找不到会给出提示；运行期异常写入 `tools/updater/启动错误.log`。界面进程只需要 `tkinter + Pillow`；
真正跑 `build_web.py` 的解释器会自动挑一个装了 `openpyxl / zhconv` 的，
也可以用环境变量 `FH6_BUILD_PYTHON` 指定。

## 使用流程

1. **旧数据库**：上一赛季的 `gamedbRC.decrypted.sqlite`
2. **新数据库**：游戏更新后的同文件
3. **缩略图目录**：放 `thumbnail_<车辆ID>_Big.dds` 的文件夹（也认 `.png/.webp`）
4. 填 **游戏版本号** 与 **数据库更新时间**（会写进网站页头与更新记录）
5. 点「① 扫描比对」→ 看三个标签页：
   - 新增车辆：ID / 年份 / 品牌 / 完整车名 / 等级 / PI
   - 已有车辆数据变动：字段中文名 + 旧值 → 新值（含枚举翻译，如 D 级）
   - 其他数据表：行数 / 新增 / 修改
   - 旧车数据变化：本次更新前已有的车，逐台、逐表、逐行、逐字段的新旧值（新增车不计入）
   - 获取方式 / 赛季：赛季取 `OnDiscContent.ReleaseOrder`，Car Pass 取
     `ContentOffers.ReleaseOrder`，奖励档位用官方信息补；双击任意一台可改
6. 点「② 执行更新并重建页面」，确认后依次执行：
   备份 → 换库（保留 `_中文字典/_字段字典/_枚举字典/_表目录` 与视图）
   → 写入新车中文名 → 导入缩略图（420px 卡片图 + 680px 详情大图）
   → 写 `data/acq_patch.json`（获取方式 / 赛季） → 写 `data/updates.json`
   → 写 `data/site.json` → 重建四份页面

完成后点「打开网站首页」即可本地验收。

## 地图点位

- 「地图数据目录」指向 `fh6_analysis/out`（含 `fh6_map.html`、`poi.json`、`fh6_map_summer_4096.jpg`）
- 执行更新时会自动同步：替换页面里的 `POI` 数组、底图转 WebP 放入 `output/map/`、
  写入 `data/map_poi.json` 快照并统计新增/删除/移动/改分类
- 「仅同步地图」按钮：游戏库没更新、只更新点位时用，同样会先备份再重建

## 手机端地图

- 地图页自动注入移动端补丁（`map_mobile.py`，幂等）：单指拖动、双指缩放、双击放大、
  竖屏底图铺满高度、286px 侧栏改成「筛选 / 图例」抽屉
- 源地图页 `fh6_analysis/out/fh6_map.html` 与站点 `output/map.html` 同步打补丁

## 备份与回滚

- 每次更新前自动备份，保留最近 **3 个版本**：`backups/site-*.zip`
- 备份内容：构建脚本 + `output/*.html` + 站点 SQLite + `data/*.json` + 清单
- 回滚会恢复上述文件、删除之后新增的车辆缩略图并重建页面
- 也可在「备份与回滚」页手动「立即备份」

## 产出与约定

| 文件 | 说明 |
|---|---|
| `output/FH6_车辆数据库_中文版.sqlite` | 站点库：新库全量 + 4 张字典表 + 视图 |
| `output/assets/car/<id>.webp` | 新车的 420px 透明底缩略图 |
| `data/updates.json` | 更新记录（按时间倒序，最多 30 条），网站「更新记录」读取 |
| `data/site.json` | 游戏版本号 / 数据库更新时间，页头展示 |
| `data/acq_patch.json` | 新车的获取方式与赛季（build_web 合并进页面数据） |
| `output/updates.html` | 独立更新记录页：逐车逐字段完整差异，主页不再背这份数据 |

新增车辆和老车完全同构：151 项字段、强度分级后台、收藏 / 评分 / 调校都按车辆 ID 生效，
只需在后台补分级标签即可。

## 备注

- 官方 Series History 奖励车（Cosmo 110S、Espada 400、Renault 4L Export）没有专门数据表，
  工具内置名单覆盖，避免被 `BarnfindCars` 误标成车房宝物。

- 车名来自本机最新安装的 `WindowsApps/Microsoft.ForteBaseGame_*/media/stripped/stringtables`
  （自动识别最新版本目录，也可用 `FH6_GAME_DIR` 指定）。
- 找不到某个新车的缩略图时不会中断，日志会列出缺少的 ID，可后补。
- 线上发布仍是手动步骤（`git push` 后由 Cloudflare 构建），工具不碰线上。
