# `tools/map_v2/` —— M0.5 商用地图与分层数据契约工具集

> 遵循 [16_游戏地图设计规范.md](../../docs/工程管理/16_游戏地图设计规范.md) 与
> [17_商用自然地理基座与分层数据契约.md](../../docs/工程管理/17_商用自然地理基座与分层数据契约.md)。
>
> **边界约束**：本目录为离线构建与校验工具，不修改已冻结玩法（v0.3.0）及正式运行期配置；M0.5-A 全部脚本仅使用 Python 标准库、完全确定性、零随机。

## 模块清单（M0.5-A / M0.5-B / M0.5-C）

| 文件 | 职责 |
| :--- | :--- |
| `schema.py` | Layer 1 `history_core.sqlite`（9 张核心表 + 2 张辅助表）建库 DDL、许可白名单与禁用词典、确定性哈希工具 |
| `migrate_p6r1.py` | 只读迁移 `M04-P6-R1/历史资料增量研究.sqlite`（50 张阶段表）→ 标准 11 表 `history_core.sqlite`，输出净室合规体检报告（JSON + Markdown） |
| `gates.py` | G1～G6 六道强制自动门禁引擎（严格拓扑与嵌套、防越界、单连通、人工覆写保护、确定性与溯源、许可白名单防火墙） |
| `hydro_extract.py` | M0.5-B 确定性同源水文提取（Priority-Flood + D8 + Strahler 分级，零 HydroSHEDS）与宏观自然阻隔带判定（规范 1-3） |
| `build_phys_pilot.py` | M0.5-B 汉中 + 荆楚商用自然地理双窗新基座构建器（仅直读 GLO-30 与 WorldCover 2021 合法原件，输出 `catalog.json`/`basemap.gpkg`/`atoms.gpkg`/验收图） |
| `build_core_basemap.py` | M0.5-C2 全国汉末十三州核心郡县带商用自然地理基座构建器（AWS COG 并发断点续传缓存 + 统一中国 LCC 投影 + 海洋泛洪分离 + 水面 2m 微烧录河网 + 三带分区与跨海隔离） |
| `arc_export.py` | M0.5-C 纯标准库共享弧段拓扑引擎（整数定量化差分弧段 + 简单环剥离防角碰自交 + 县/郡/州严格共边） |
| `solve_layer2.py` | M0.5-C / C2 纯标准库 Layer 2 确定性三段推演器（Multi-source Top-2 Dijkstra）、208-09 切面零依赖运行包导出与 G1～G6 双跑校验 |
| `scenario_overrides/` | `208-09_pilot.json`（双窗）与 `208-09_core.json`（全国十三州 184 县核心带）剧本覆写与显式参数 |
| `tk_preview.py` | M0.5-D 零第三方依赖 Tkinter 共享弧段地图预览原型（三档 LOD 州→郡→县、古典沙盘/考据视图切换、原生增量平移缩放、射线法 0.02 ms 命中与 `--benchmark` 基准） |
| `test_m05a.py` / `test_m05b.py` / `test_m05c.py` / `test_m05d_preview.py` | M0.5-A / B / C / D 自动化验收测试套件 |

## 常用命令

```powershell
# 运行 M0.5-A / C / D 纯标准库专项测试（共 18 项）
E:\Python\python.exe -m unittest tools.map_v2.test_m05a tools.map_v2.test_m05c tools.map_v2.test_m05d_preview -v

# 启动零依赖 Tkinter 全国十三州共享弧段地图交互预览窗口
E:\Python\python.exe tools\map_v2\tk_preview.py

# 运行 Tkinter 帧率与命中自动化性能基准
E:\Python\python.exe tools\map_v2\tk_preview.py --benchmark

# 执行 P6-R1 -> Layer 1 净室迁移与合规体检（只读源库，输出到指定目录）
E:\Python\python.exe tools\map_v2\migrate_p6r1.py --source "<R1_SQLITE>" --out-dir "<OUT_DIR>"

# 构建 M0.5-B 商用自然地理双窗试点并运行验收测试（使用本机 GIS Python）
& "<GIS_PYTHON>" tools\map_v2\build_phys_pilot.py
& "<GIS_PYTHON>" -m unittest tools.map_v2.test_m05b -v

# 运行 M0.5-C Layer 2 推演与导出（纯标准库加 --no-qgis；带 QGIS/PNG 用 GIS Python）
& "<GIS_PYTHON>" tools\map_v2\solve_layer2.py

# 对 Layer 2 运行包执行独立 CLI G1~G6 门禁校验
E:\Python\python.exe tools\map_v2\gates.py --bundle-dir "<BUNDLE_DIR>" --layer1-db "<L1_DB>"
```
