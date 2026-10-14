# -*- coding: utf-8 -*-
r"""把 HydroRIVERS 的 Shapefile 转成窗口内的 GeoJSON（纯标准库，不引第三方）。

HydroRIVERS 亚洲包有上百万个折点，全转成 GeoJSON 会非常大。
本工具只取落在窗口（默认与中国底图一致）内的河流，并用 Douglas-Peucker 抽稀
（河心线是画边界的"低成本通道"，2 公里容差足够），输出几十 KB 的 GeoJSON。

用法：
  python tools/水系数值化.py                # 读 参考地图/HydroSHEDS/*.zip
  python tools/水系数值化.py --容差 0.02
"""
import argparse
import io
import json
import math
import os
import struct
import sys
import zipfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
源目录 = os.path.join(根目录, "参考地图", "HydroSHEDS")
窗口 = (70.0, 15.0, 140.0, 56.0)          # 比底图窗口略宽，留余量


def 抽稀(点列, 容差):
    if len(点列) < 3 or 容差 <= 0:
        return 点列
    起, 止 = 点列[0], 点列[-1]
    dx, dy = 止[0] - 起[0], 止[1] - 起[1]
    分母 = math.hypot(dx, dy)
    最远, 位置 = 0.0, 0
    for k in range(1, len(点列) - 1):
        px, py = 点列[k]
        距离 = (math.hypot(px - 起[0], py - 起[1]) if 分母 < 1e-12
              else abs(dy * px - dx * py + 止[0] * 起[1] - 止[1] * 起[0]) / 分母)
        if 距离 > 最远:
            最远, 位置 = 距离, k
    if 最远 <= 容差:
        return [起, 止]
    return 抽稀(点列[:位置 + 1], 容差)[:-1] + 抽稀(点列[位置:], 容差)


def 过滤长河(格集, 最小格数=400):
    """8-连通分块，只保留格数 ≥ 最小格数的块（长河）。"""
    见过 = set()
    保留 = set()
    总块 = 0
    for 起 in 格集:
        if 起 in 见过:
            continue
        栈 = [起]
        见过.add(起)
        块 = []
        while 栈:
            点 = 栈.pop()
            块.append(点)
            x, y = 点
            for dx in (-0.02, 0.0, 0.02):
                for dy in (-0.02, 0.0, 0.02):
                    if dx == 0 and dy == 0:
                        continue
                    邻 = (round(x + dx, 3), round(y + dy, 3))
                    if 邻 in 格集 and 邻 not in 见过:
                        见过.add(邻)
                        栈.append(邻)
        总块 += 1
        if len(块) >= 最小格数:
            保留.update(块)
    print(f"  连通块 {总块} 个，保留长河块（≥{最小格数} 格）共 {len(保留)} 格")
    return 保留


def 读shp(文件对象, 容差):
    """流式读 Shapefile，只留窗口内的折线。返回 (线列表, 统计)。"""
    头 = 文件对象.read(100)
    if len(头) < 100:
        raise ValueError("SHP 头不完整")
    形状类型, = struct.unpack_from("<i", 头, 32)
    线们, 读到, 保留, 原始点 = [], 0, 0, 0
    while True:
        记录头 = 文件对象.read(8)
        if len(记录头) < 8:
            break
        _, 内容长 = struct.unpack(">ii", 记录头)
        内容 = 文件对象.read(内容长 * 2)
        if len(内容) < 内容长 * 2:
            break
        读到 += 1
        类, = struct.unpack_from("<i", 内容, 0)
        if 类 not in (3, 13, 23):                      # 只处理折线类
            continue
        部分数, 点数 = struct.unpack_from("<ii", 内容, 36)
        偏移 = 44
        分界 = list(struct.unpack_from(f"<{部分数}i", 内容, 偏移))
        偏移 += 4 * 部分数
        坐标 = struct.unpack_from(f"<{点数 * 2}d", 内容, 偏移)
        分界.append(点数)
        for k in range(部分数):
            起, 止 = 分界[k], 分界[k + 1]
            段 = [(坐标[2 * t], 坐标[2 * t + 1]) for t in range(起, 止)]
            原始点 += len(段)
            if not 段:
                continue
            # 只要沾到窗口的段
            经度们 = [p[0] for p in 段]
            纬度们 = [p[1] for p in 段]
            if (max(经度们) < 窗口[0] or min(经度们) > 窗口[2]
                    or max(纬度们) < 窗口[1] or min(纬度们) > 窗口[3]):
                continue
            简化 = 抽稀(段, 容差)
            if len(简化) >= 2:
                线们.append([[round(经, 4), round(纬, 4)] for 经, 纬 in 简化])
                保留 += 1
    return 线们, {"记录": 读到, "保留线段": 保留, "原始点": 原始点,
                "抽稀后点": sum(len(t) for t in 线们)}


def 主函数():
    解析 = argparse.ArgumentParser(description="HydroRIVERS Shapefile → 窗口内 GeoJSON")
    解析.add_argument("--容差", type=float, default=0.02)
    命令 = 解析.parse_args()
    if not os.path.isdir(源目录):
        raise SystemExit(f"！！没有目录：{源目录}")
    压缩包 = [n for n in sorted(os.listdir(源目录)) if n.lower().endswith(".zip")]
    if not 压缩包:
        raise SystemExit("！！HydroSHEDS 目录下没有 .zip")
    包路径 = os.path.join(源目录, 压缩包[0])
    with zipfile.ZipFile(包路径) as z:
        shp们 = [n for n in z.namelist() if n.lower().endswith(".shp")]
        if not shp们:
            raise SystemExit("！！压缩包里没有 .shp")
        shp名 = sorted(shp们, key=lambda n: -z.getinfo(n).file_size)[0]
        行 = [f"包 {压缩包[0]}　用 {shp名}"
             f"（{z.getinfo(shp名).file_size / 1048576:.0f} MB）"]
        with z.open(shp名) as f:
            线们, 统计 = 读shp(f, 命令.容差)
    行.append(f"读到记录 {统计['记录']} 条，保留窗口内线段 {统计['保留线段']} 条；"
             f"顶点 {统计['原始点']} → {统计['抽稀后点']}")
    输出 = os.path.join(源目录, "HydroRIVERS_窗口.geojson")
    数据 = {"type": "FeatureCollection",
          "说明": ("由 tools/水系数值化.py 从 HydroRIVERS Shapefile 转出，"
                 "只保留中国窗口内的河段并抽稀。"),
          "来源": "HydroRIVERS v10（hydroshEDS.org，CC0 / 开放式许可，以官网为准）",
          "窗口": list(窗口), "抽稀容差_度": 命令.容差, "统计": 统计,
          "features": [{"type": "Feature", "properties": {},
                      "geometry": {"type": "LineString", "coordinates": 线}}
                     for 线 in 线们]}
    with io.open(输出, "w", encoding="utf-8", newline="\n") as f:
        json.dump(数据, f, ensure_ascii=False)
    行.append(f"已写出 {os.path.relpath(输出, 根目录)}"
             f"（{os.path.getsize(输出) / 1024:.0f} KB）")

    # 河网栅格：把上百万个折点吸附到 0.02° 网格并去重。
    # 为什么要有这一份：成本场只需要"离河多远"，逐格做近邻搜索在 246 万点上慢到不可用；
    # 吸附去重后得到一张稀疏点集，再在网格上做一次距离变换即可（见 地形边界生成.py）。
    原始格 = set()
    for 线 in 线们:
        for 经, 纬 in 线:
            原始格.add((round(round(经 / 0.02) * 0.02, 3), round(round(纬 / 0.02) * 0.02, 3)))
    # 只留"长河"：把河网按 8-连通分块，丢掉格数少于门槛的块。
    # 为什么必须过滤：HydroRIVERS 含 140 万段溪流，吸附后有 103 万格点（占全图 18%），
    # 那会让成本场的「贴近河流」项在地图大面积上取 1，边界就不再沿河走了 —— 与本方法的目的相反。
    # "长"是干流最可靠的特征（不依赖 DBF 属性，我也没读属性表）。
    格 = 过滤长河(原始格, 最小格数=400)
    网格输出 = os.path.join(源目录, "HydroRIVERS_窗口_河网格.json")
    with io.open(网格输出, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"说明": "河网吸附到 0.02° 网格并去重，供成本场的距离变换使用",
                   "来源": "HydroRIVERS v10（hydroshEDS.org，CC0 / 开放式许可，以官网为准）",
                   "分辨率_度": 0.02, "点数": len(格),
                   "点": [[a, b] for a, b in sorted(格)]}, f, ensure_ascii=False)
    行.append(f"河网栅格：{len(格)} 个格点 → {os.path.relpath(网格输出, 根目录)}"
             f"（{os.path.getsize(网格输出) / 1024:.0f} KB）")
    with io.open(os.path.join(os.environ["TEMP"], "水系转换报告.txt"), "w",
                 encoding="utf-8", newline="\n") as f:
        f.write("\n".join(行) + "\n")
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(主函数())
