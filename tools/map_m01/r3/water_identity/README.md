# R3 水系身份核对复算

使用已有 R3 GIS 环境与已通过 CRC 的本机 H49 解包副本。脚本验证 R1 和两份 Natural Earth 原包的 SHA-256，读取当前 R1 与初版水系对象，只产生区域诊断、矩阵、样本和独立图件。

相对于下面例子，可另选 work 中的新输出目录。保持正式工程和 R1 为只读输入。图件和坐标样本限制在本机，详见 R3 交付目录的综合验收报告。

~~~powershell
$project = (git rev-parse --show-toplevel)  # 从正式工程中运行
$workspace = 'C:/Users/20874/Documents/Codex/2026-11-30/files-pasted-by-the-user-0'
$base = "$project/tools/map_m01"
$env:PYTHONPATH = "$base;$base/r12;$base/r3/H49"
$env:PYTHONDONTWRITEBYTECODE = '1'
$python = "$workspace/work/m01/gis/Scripts/python.exe"
$h49 = "$workspace/work/m01-r3-h49"
& $python "$base/r3/water_identity/water_identity.py" --gdb "$h49/restricted/analysis/extract/H49.gdb" --r1 "$workspace/outputs/M01-R12/candidate-r1.json" --initial "$workspace/outputs/M01/candidate.json" --lakes "$workspace/work/m01/raw/lakes.zip" --rivers "$workspace/work/m01/raw/rivers.zip" --old-measurements "$workspace/outputs/M01-R3/H49/h49-water-metrics.json" --private "$h49/restricted/identity-recheck" --out "$h49/identity-recheck"
& $python "$base/r3/water_identity/verify_review.py" $project $workspace
~~~

正式验收材料位于工作区 outputs/M01-R3/水系与综合验收。最后一条命令复核该验收材料、已有保护文件、保留的原始控制断面、此次真实 Tk 性能日志和分块测试结果。
