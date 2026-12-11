# QGIS 零基础操作 · 渤海试点

用 R1/R2 既有 `bohai-pilot.gpkg` 作候选几何参考。官方包 `bohai-official-local.gpkg` 只在本机受控目录作为参照。两项数据源可以同时打开，人工修订另存一个新包。

## 打开与导航

1. 在 QGIS 新建空项目。把候选 GeoPackage 从资源管理器拖到 QGIS，或打开「浏览器」面板，展开 GeoPackage 后双击需要的图层。如果拖入后出现图层选择窗口，初次选择 `land_fine`、`coast_A`、`coast_B`、`coast_C`、`pilot_window`。将项目保存为本机工作目录下的 `.qgz`。
2. 在「图层」面板右键 `pilot_window` →「缩放到图层」。滚轮按指针位置放大，按住中键拖动平移。查看经纬度时，点窗口右下角 CRS，必要时将**项目显示 CRS**选为 EPSG:4326。不要给源图层重定义 CRS。
3. 给海岸图层选择不同符号颜色。可用 `coast_A` 红色、`coast_B` 灰色、`coast_C` 蓝色，取消显示其他线再按同一比例尺轮流切换。把线放在陆面之上，陆面淡填充。官方参考包若同时打开，`official_coast` 选择另一种虚线；原始图层保持只读状态。
4. 找到异常时，显示官方参考包的 `maximum_difference` 或 `transect_controls`，右键图层打开属性表并选中编号，再使用「缩放到所选要素」。状态栏位置通常按 x、y 显示，地理坐标即经度、纬度。也可用「识别要素」选中后复制坐标或查看名称和来源。极值点是待查位置，地物是否相同需要看周围岛屿、水道及数据年代。
5. 本地 GPKG 的官方层已经放入 R2 的探索性 WGS84 对照坐标。做权威测量时需回读官方 FileGDB 原生 CGCS2000，并另记转换依据。

## 在独立文件里试编

1. 菜单「图层 → 创建图层 → 新建 GeoPackage 图层」。路径选新的 `bohai_edit_local.gpkg`。层名用 `boundary_draft`，试验线用 LineString，试验面用 Polygon。CRS 选 EPSG:4326，增加字段 `object_id`、`source_ref`、`edit_reason`、`certainty`、`edited_on`。
2. 确认选中**新层**再启用铅笔「切换编辑」。添加线或面，补属性。若希望共边，可在捕捉工具栏只为需要参考的独立层启用捕捉，放大确认真正吸附到了预期顶点。避免直接移动官方或候选原始图层顶点。
3. 点击「保存图层编辑」，退出铅笔模式。保存 `.qgz` 后关闭并重新打开新包，确认对象和属性存在。使用处理工具箱「检查有效性」查自交等错误，记录错误图层和结果。
4. 交接时在本机提供 `bohai_edit_local.gpkg` 的路径、编辑图层名、经纬度范围、旧数据版本、参考对象与理由、置信度、修改前后截图及已知疑点。若结果依赖官方图层，保持本机授权范围。Agent 验收将检查 ID、有效性、重叠、共边、来源和版本，结果仍要经人工确认。

本轮验证了两套原 GPKG 的文件和图层可读取性，未实际操作 QGIS 应用。本指南适用于小范围试用。 [QGIS 图层打开](https://docs.qgis.org/3.44/en/docs/user_manual/managing_data_source/opening_data.html) · [QGIS 新建图层](https://docs.qgis.org/3.44/en/docs/user_manual/managing_data_source/create_layers.html)
