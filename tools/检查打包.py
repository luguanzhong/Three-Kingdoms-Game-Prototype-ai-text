# -*- coding: utf-8 -*-
"""检查 dist/九州经略.exe 是不是"过期快照"。

为什么需要它：exe 是 PyInstaller 把 config/、assets/、ui/、src/ 在**打包那一刻**烤进去的单文件。
之后改了其中任何一处而没重新打包，双击 exe 看到的仍是旧版本 —— 而且**没有任何报错**，
最难发现（本项目的作者就因此以为"改了没生效"）。

用法：
  python tools/检查打包.py          # 只检查并报告
  python tools/检查打包.py --打包    # 过期就直接重新打包
"""
import argparse
import os
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(根目录, "src"))
from project_info import 可执行文件名

exe路径 = os.path.join(根目录, "dist", 可执行文件名)
监视目录 = ("config", "assets", "ui", "src", "main.py")


def 最新改动时间():
    最新, 哪个 = 0.0, ""
    for 项 in 监视目录:
        路径 = os.path.join(根目录, 项)
        if os.path.isfile(路径):
            候选 = [(路径, os.path.getmtime(路径))]
        elif os.path.isdir(路径):
            候选 = []
            for 当前, _, 文件们 in os.walk(路径):
                if "__pycache__" in 当前:
                    continue
                for 名 in 文件们:
                    if 名.endswith((".pyc", ".pyo")):
                        continue
                    文件 = os.path.join(当前, 名)
                    候选.append((文件, os.path.getmtime(文件)))
        else:
            continue
        for 文件, 时间 in 候选:
            if 时间 > 最新:
                最新, 哪个 = 时间, os.path.relpath(文件, 根目录)
    return 最新, 哪个


def 主函数():
    解析 = argparse.ArgumentParser(description="检查 exe 是否为过期快照")
    解析.add_argument("--打包", action="store_true", help="过期时自动重新打包")
    命令 = 解析.parse_args()

    if not os.path.isfile(exe路径):
        print(f"没有 dist/{可执行文件名} —— 需要打包：python tools/打包exe.py")
        return 1
    exe时间 = os.path.getmtime(exe路径)
    源时间, 哪个文件 = 最新改动时间()
    格式 = lambda t: time.strftime("%m-%d %H:%M", time.localtime(t))   # noqa: E731
    过期小时 = (源时间 - exe时间) / 3600
    print(f"exe           {格式(exe时间)}（{os.path.getsize(exe路径) / 1048576:.1f} MB）")
    print(f"最新源码/配置  {格式(源时间)}　← {哪个文件}")
    if 源时间 <= exe时间:
        print(f"✓ exe 是最新的：双击 dist/{可执行文件名} 看到的就是当前版本")
        return 0
    print(f"✗ exe 已过期 {过期小时:.1f} 小时：双击它看到的是旧版本！")
    if 命令.打包:
        print("正在重新打包 …")
        结果 = subprocess.run([sys.executable, os.path.join(根目录, "tools", "打包exe.py")],
                            cwd=根目录)
        return 结果.returncode
    print("重新打包：python tools/打包exe.py")
    return 1


if __name__ == "__main__":
    raise SystemExit(主函数())
