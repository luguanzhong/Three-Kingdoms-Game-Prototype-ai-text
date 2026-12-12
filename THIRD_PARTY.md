# 第三方素材与许可声明

> 本文件说明：**本项目代码**（`src/`、`ui/`、`tools/`、`tests/` 等）以 MIT 许可发布（见 [LICENSE](LICENSE)）；
> 但仓库中**引用的第三方素材不在 MIT 范围内**，各自遵循下表所列许可。

---

## 一、字体（在仓库内）

| 项 | 值 |
| :--- | :--- |
| 文件 | `assets/fonts/蜀汉过渡楷-子集.ttf` |
| 来源 | 霞鹜文楷 LXGW WenKai（https://github.com/lxgw/LxgwWenKai） |
| 原作者 | LXGW |
| 许可 | **SIL Open Font License 1.1**（全文见 `assets/fonts/LICENSE-霞鹜文楷-OFL.txt`） |
| 改动 | 子集化，并按 OFL 的 **Reserved Font Name** 条款**改了字体名**（不得沿用原保留名） |
| 状态 | 过渡（日后换成自写隶书字库） |

OFL 1.1 允许再分发与嵌入，本项目据此随附许可全文并改名，合规。

---

## 二、地图素材（**不在仓库内**）

### 1. 官方标准地图（自然资源部）

| 项 | 值 |
| :--- | :--- |
| 审图号 | **GS(2024)4399号** |
| 来源 | 自然资源部标准地图服务 http://bzdt.ch.mnr.gov.cn/ |
| 比例尺 | 1:400 万《中国全图》 |
| **是否入库** | **否**。见 `assets/manifest.json` 的 `img-001`（`入库: false`） |
| 为什么不入库 | 官方标准地图**修改后公开传播需重新送审**。本项目把州郡界叠在它上面属于"修改后的地图"，故**不把该图放进公开仓库**；文件只保存在本机被 `.gitignore` 忽略的 `参考地图/` 目录 |
| 仓库里保留什么 | 台账记录、使用说明（`assets/images/使用说明-标准地图.txt`）、配准数据（`config/底图配准.json`） |
| 影响 | 全新克隆取不到底图 → `ui/底图.py` **优雅降级**（开关置灰、不报错），其余图层照常显示 |
| 替换路径 | ① 送审取得审图号，或 ② 换用公有领域数据（Natural Earth）自绘底图 |

### 2. CHGIS 历史地理参考数据

| 项 | 值 |
| :--- | :--- |
| 来源 | CHGIS V5（哈佛大学地理分析中心 + 复旦大学历史地理研究中心）· doi:10.7910/DVN/M7WEFY |
| 许可 | **CC0 1.0**（公有领域） |
| **是否入库** | **否**（`参考地图/` 被 `.gitignore` 忽略） |
| 仓库里保留什么 | 由它校准出的**个别城池坐标**（`config/map.json` 等）。坐标是事实性数据，且来源本身为 CC0 |

> 注：CHGIS 数据包内另附 `原始文档/CHGIS_V5_EULA.pdf`（早期登记制时期的文件）。
> 数据集在 Dataverse 页面标注为 CC0 1.0，本项目以该声明为准；如需商用建议自行复核该 EULA。

### 3. 商用安全自然地理基座（用于衍生 `config/map_v2/208-09_core/` 运行包）

| 项 | Copernicus DEM GLO-30 | ESA WorldCover 2021 v200 |
| :--- | :--- | :--- |
| 来源 | European Space Agency (ESA) / Airbus via Copernicus Data Space (`https://doi.org/10.5270/ESA-c5d3d65`) | European Space Agency (ESA) WorldCover Consortium (`https://esa-worldcover.org/`, Zanaga et al., 2022) |
| 许可 | **Copernicus Open Licence（商业可用，需署名与改动声明）** | **CC BY 4.0（商业可用，需署名与改动声明）** |
| **是否入库** | 原始瓦片**不入库**（离线存放在本机 GIS 目录）；仓库仅保留脱敏衍生矢量包 `config/map_v2/208-09_core/` | 原始瓦片**不入库**；仓库仅保留脱敏衍生矢量包 `config/map_v2/208-09_core/` |
| 改动声明 | 已投影至中国等角圆锥坐标（LCC），降采样提取山体/坡度阻力并用于生成 16km 原子网格与 D8 水系 | 已用于陆海掩膜洪水填充（隔离大陆与海南/台湾岛）及水面烧蚀以辅助提取 208-09 十三州共边多边形 |

> `config/map_v2/208-09_core/` 运行包经过 `G1～G6` 自动化门禁校验：零 CHGIS 非商用数据、零 GSHHG/LGPL 污染、零 HydroSHEDS 非商用数据、零受控官方标准地图几何。

---

## 三、其它与已退役旧图层说明

- 第 1 方数据：`config/map_v2/208-09_core/` 为《九州经略》唯一运行期十三州共边地图（208-09 切面），县/郡/州三级严格共享物理弧段，按 A/B/C/D 分级披露考据与推演边界；配套 `terrain_features.json` 由 `Copernicus DEM GLO-30` 与 `ESA WorldCover 2021` 同源衍生。
- 第 1 方基础底板：`config/map.json` 保留 Natural Earth 1:1000 万公有领域中国轮廓/湖泊与 10 座游戏城池坐标；其手绘州域不再作为正式主疆域渲染。
- **已退役归档（M1-C）**：早期 `ui/考证边界.py`（CHGIS / 1820 府界）、`config/郡界骨架.json`（Voronoi 骨架）与 `config/地形推断边界.json`（SRTM + HydroRIVERS 非商用）已全部移出 `ui/` 与 `config/` 并归档至 `legacy/retired_map_layers/`，不再参与运行或打入 `dist/九州经略.exe`。
