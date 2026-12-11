# H49 本机水系补测工具

本工具延续 M0.1-R3 的水系交叉校准。输入包括原始 H49.zip、保护版 R1 JSON，以及生成 R1 使用的 Natural Earth 1:10m v5.0.0 湖泊和河流压缩包。使用原 R3 GIS 环境，另需该环境已安装的 pyogrio/OpenFileGDB 和 pyshp。输出独立的盘点 JSON、双向统计 JSON 和本机 HTML 预览。

## 数据记录

| 原始包 | 字节 | SHA-256 |
| --- | ---: | --- |
| H49.zip | 17,643,864 | 959a2f9d687f726e7c3d93b4f6db746ddab30b8daa474567dd57616845642acd |
| H49.gdb.zip | 17,666,021 | eba732937dae3df2d65a2395a2719e650d313ff71295fad1f14fe8ece9e3f30b |

2026-11-30 核验两层 CRC 均通过。源 CRS 为 CGCS2000 经纬度、GRS80 椭球，覆盖 108–114°E、28–32°N。FileGDB 识别 31 个图层，HYDA 1,941 面、HYDL 8,540 线、HYDP 295 点、AANP 8,384 点。原包位于正式工程的 地图/地图参考/H49.zip，受 Git 忽略规则保护。原件、解包数据、坐标样本与叠加图件仅用于本机对照。

## 在本机复算

PowerShell 中替换前两条路径。分析目录应使用空闲的新路径。

~~~powershell
$project = (git rev-parse --show-toplevel)  # 从正式工程中运行
$workspace = 'C:/Users/20874/Documents/Codex/2026-11-30/files-pasted-by-the-user-0'
$env:PYTHONPATH = "$project/tools/map_m01;$project/tools/map_m01/r12"
& "$workspace/work/m01/gis/Scripts/python.exe" "$project/tools/map_m01/r3/H49/h49_water.py" --archive "$project/地图/地图参考/H49.zip" --r1 "$workspace/outputs/M01-R12/candidate-r1.json" --rivers "$workspace/work/m01/raw/rivers.zip" --lakes "$workspace/work/m01/raw/lakes.zip" --private "$workspace/work/m01-r3-h49/restricted/recheck" --out "$workspace/work/m01-r3-h49/recheck"
~~~

本次报告和预览位于工作区 outputs/M01-R3/H49。打开 preview.html 查看同一比例尺下的官方与 R1 图件。报告给出量测口径、距离与覆盖率，也可通过逐样本输出复核。
