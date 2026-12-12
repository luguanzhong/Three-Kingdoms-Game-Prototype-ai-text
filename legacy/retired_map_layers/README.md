# 已退役旧地图边界图层归档（M1-C）

依据 [16_游戏地图设计规范.md](../../docs/工程管理/16_游戏地图设计规范.md)（§2-4 与 §3-4）及 [18_下一阶段开发计划.md](../../docs/工程管理/18_下一阶段开发计划.md)（M1-C），以下旧期边界代码与产物已于 2026-12-12 正式退役并移出运行目录（`ui/` 与 `config/`），不再参与游戏运行、也不再打入 `dist/九州经略.exe`：

| 归档文件 | 原路径 | 退役原因 | 新替代方案 |
| :--- | :--- | :--- | :--- |
| `考证边界.py` | `ui/考证边界.py` | 读取 `参考地图/CHGIS`（CC BY-NC-SA 非商用）与 1820 清代府界推定，且仅覆盖孙吴局部、与州界不共边 | `ui/共边地图.py` + `config/map_v2/208-09_core/`（净室考据 + G1～G6 商用白名单门禁） |
| `郡界骨架.json` | `config/郡界骨架.json` | 早期 20 郡泰森多边形直线骨架，无地形约束、与州界不共边 | `config/map_v2/208-09_core/geometries_overview.json`（13 州 / 74 郡 / 195 县严格物理共边） |
| `地形推断边界.json` | `config/地形推断边界.json` | 依赖不可复现的 `%TEMP%` 网格与非商用 `HydroRIVERS`，且拼环丢边、与州界不共边 | `config/map_v2/208-09_core/terrain_features.json`（`Copernicus DEM GLO-30` + `ESA WorldCover 2021` 同源商用安全） |

保留在 `legacy/retired_map_layers/` 仅作历史研究与溯源留档，生产代码与构建打包流程禁止引用。
