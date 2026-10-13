# -*- coding: utf-8 -*-
"""重绘底图轮廓：用 Natural Earth（公有领域）生成中国轮廓、岛屿与主要水系，写回 config/map.json。

═══════════════════════════════════════════════════════════════════
【为什么换】
原来的 config/map.json 里 底图.中国轮廓 只有 **89 个手绘点**，平均点间距 0.69 度
（约 65 公里）—— 这个密度画不出山东半岛、辽东半岛，更不可能让人认出四川盆地或华北平原。
本工具用真实数据重建这一层。

【数据源】
- 中国国界与岛屿：Natural Earth `ne_10m_admin_0_countries`（1:1000万）
- 主要河流：`ne_10m_rivers_lake_centerlines`
- 主要湖泊：`ne_10m_lakes`
- 许可：**Natural Earth 为公有领域（public domain）**，可自由使用、修改、再分发，
  **不需要审图号**（区别于官方标准地图）。
- 下载地址：https://github.com/nvkelso/natural-earth-vector/tree/master/geojson
  （raw 直链：https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/<文件名>）
- 缓存：`%TEMP%/mapdata_<图层名>.json` —— 与 tools/地图精度预览.py 共用同一套缓存命名，
  只落本机、**不入仓库**（这类原始数据体积大且非本项目产物）。
  若 10m 取不到，会自动退回 50m，并把**实际用到的比例尺写进数据**（不冒充精度）。

【怎么用】
  python tools/底图轮廓生成.py --报告        # 只统计不写
  python tools/底图轮廓生成.py               # 写回 config/map.json
  python tools/底图轮廓生成.py --容差 0.06   # 调抽稀容差（度）

写完必须跑：
  python tools/郡界骨架生成.py --导出数据    # 骨架用陆地轮廓判定"点在不在陆地上"
  python tools/生成州域对照图.py             # 对照图共用同一份数据
  python run_tests.py --fast
"""
import argparse
import io
import json
import math
import os
import sys
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
缓存目录 = os.environ.get("TEMP") or "/tmp"

基址们 = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/",
        "https://github.com/nvkelso/natural-earth-vector/raw/master/geojson/")

# 中国窗口（留出余量，与旧轮廓范围一致：73.5–134.7E / 20–53.5N 附近）
窗口 = (70.0, 15.0, 140.0, 56.0)

# 面积门槛（度²，用外接框近似）：小于此值的碎岛不收录，否则几千个小岛会把文件撑爆
岛屿面积门槛 = 0.8            # ≈ 8000 平方公里
湖泊面积门槛 = 0.15           # ≈ 1500 平方公里
河流长度门槛 = 2.5            # 度（约 250 公里）—— 只留主要河流

# 【只收台湾岛与海南岛，其余现代小岛一律不画】
# 理由不是"省事"，而是**时代错误**：崇明岛是长江泥沙在唐宋以后才淤成的，舟山、
# 曹妃甸、长兴岛等今天的岸线也与三国时期完全不同。底图是"现代地理参照"，
# 但这些小岛会给人"208 年就有崇明岛"的错觉 —— 项目原本也只画了台湾与海南两岛。
# 故：只保留项目原有的两岛，其余岛屿（含崇明等）不收录，并在数据里写明原因。
保留岛屿 = ("海南岛", "台湾岛")

# 海岸线：单独取一条，用于**在州域填充之上描边**。
# 为什么不用国界轮廓描边：国界含陆地边界，会沿鸭绿江/图们江画一条线，
# 把幽州的乐浪郡（三国时期确属中国，在今朝鲜半岛）从视觉上割出去 —— 那是史实错误。
# 只用海岸线描边，海岸就准确，而乐浪仍与幽州连成一片。
海岸线离岸门槛 = 0.5          # 度：只留贴着中国轮廓/岛屿的海岸段，排除日韩越的海岸


def 取图层(名):
    """读缓存或下载一个 Natural Earth 图层（10m 优先，失败退回 50m）。返回 (数据, 说明)。"""
    for 候选 in (名, 名.replace("_10m_", "_50m_")):
        路径 = os.path.join(缓存目录, "mapdata_" + 候选.replace(".geojson", "") + ".json")
        if os.path.isfile(路径) and os.path.getsize(路径) > 1000:
            try:
                with io.open(路径, encoding="utf-8") as f:
                    return json.load(f), f"缓存 {候选}"
            except (OSError, json.JSONDecodeError):
                pass
        for 基址 in 基址们:
            try:
                请求 = urllib.request.Request(基址 + 候选, headers={"User-Agent": "Mozilla/5.0"})
                块们 = []
                with urllib.request.urlopen(请求, timeout=60) as 响应:
                    while True:
                        块 = 响应.read(262144)
                        if not 块:
                            break
                        块们.append(块)
                原始 = b"".join(块们)
                if len(原始) < 1000:
                    continue
                with io.open(路径, "wb") as f:
                    f.write(原始)
                print(f"  已下载 {候选}（{len(原始) / 1024 / 1024:.2f} MB）")
                return json.loads(原始.decode("utf-8")), f"下载 {候选}"
            except Exception:                                     # noqa: BLE001
                continue
    raise SystemExit(f"！！图层取不到（10m 与 50m 都不行）：{名}")


def 抽稀(点列, 容差):
    """Douglas–Peucker 抽稀（确定性、纯标准库）。"""
    if len(点列) < 3 or 容差 <= 0:
        return 点列
    起, 止 = 点列[0], 点列[-1]
    dx, dy = 止[0] - 起[0], 止[1] - 起[1]
    分母 = math.hypot(dx, dy)
    最远, 位置 = 0.0, 0
    for i in range(1, len(点列) - 1):
        px, py = 点列[i]
        if 分母 < 1e-12:
            距离 = math.hypot(px - 起[0], py - 起[1])
        else:
            距离 = abs(dy * px - dx * py + 止[0] * 起[1] - 止[1] * 起[0]) / 分母
        if 距离 > 最远:
            最远, 位置 = 距离, i
    if 最远 <= 容差:
        return [起, 止]
    return 抽稀(点列[:位置 + 1], 容差)[:-1] + 抽稀(点列[位置:], 容差)


def 在窗口内(点, 余量=0.0):
    return (窗口[0] - 余量 <= 点[0] <= 窗口[2] + 余量
            and 窗口[1] - 余量 <= 点[1] <= 窗口[3] + 余量)


def 夹到窗口(线):
    """把一条线裁成若干"窗口内的连续段"（简单裁剪，海岸线/河流足够用）。"""
    段们, 当前 = [], []
    for 点 in 线:
        if 在窗口内(点):
            当前.append(点)
        elif 当前:
            if len(当前) >= 2:
                段们.append(当前)
            当前 = []
    if len(当前) >= 2:
        段们.append(当前)
    return 段们


def 点在多边形内(点, 多边形):
    """射线法：点是否在多边形内（与 ui/地图.py 的命中测试同法）。"""
    内 = False
    经度, 纬度 = 点
    数量 = len(多边形)
    for i in range(数量):
        x1, y1 = 多边形[i]
        x2, y2 = 多边形[(i + 1) % 数量]
        if (y1 > 纬度) != (y2 > 纬度):
            交 = x1 + (纬度 - y1) * (x2 - x1) / (y2 - y1)
            if 经度 < 交:
                内 = not 内
    return 内


def 离轮廓多近(点, 多边形):
    """点到轮廓的最短距离（度，粗略用顶点距离）—— 用于放行界河（如黑龙江）。"""
    经度, 纬度 = 点
    return min(math.hypot(经度 - x, 纬度 - y) for x, y in 多边形)


def 环们(几何):
    """返回 [(外环, 外环面积近似)]；只取外环（洞不参与底图绘制）。"""
    类 = (几何 or {}).get("type")
    坐标 = (几何 or {}).get("coordinates") or []
    多边形们 = [坐标] if 类 == "Polygon" else (坐标 if 类 == "MultiPolygon" else [])
    结果 = []
    for 多边形 in 多边形们:
        if not 多边形 or len(多边形[0]) < 4:
            continue
        外环 = [(float(p[0]), float(p[1])) for p in 多边形[0]]
        经度们 = [p[0] for p in 外环]
        纬度们 = [p[1] for p in 外环]
        结果.append((外环, (max(经度们) - min(经度们)) * (max(纬度们) - min(纬度们))))
    return 结果


def 找国家(数据, 名):
    for 要素 in 数据.get("features") or []:
        属性 = 要素.get("properties") or {}
        国名 = str(属性.get("ADMIN") or 属性.get("NAME") or "").strip()
        if 国名 == 名:
            return 要素
    return None


def 主函数():
    解析 = argparse.ArgumentParser(description="用 Natural Earth 重绘底图轮廓与主要水系")
    解析.add_argument("--容差", type=float, default=0.04, help="抽稀容差（度），默认 0.04（约 4 公里）")
    解析.add_argument("--报告", action="store_true", help="只统计不写回")
    解析.add_argument("--地图", default=os.path.join(根目录, "config", "map.json"))
    命令 = 解析.parse_args()

    行 = []
    行.append(f"抽稀容差 = {命令.容差} 度（约 {命令.容差 * 95:.1f} 公里）")
    来源 = {}

    国家数据, 来源["国界"] = 取图层("ne_10m_admin_0_countries.geojson")
    河流数据, 来源["河流"] = 取图层("ne_10m_rivers_lake_centerlines.geojson")
    湖泊数据, 来源["湖泊"] = 取图层("ne_10m_lakes.geojson")
    for 键, 值 in 来源.items():
        行.append(f"  {键}来源：{值}")

    # ── 中国本土 + 岛屿 ──
    中国 = 找国家(国家数据, "China")
    if 中国 is None:
        raise SystemExit("！！在 ne_10m_admin_0_countries 里找不到 China")
    环表 = 环们(中国.get("geometry"))
    环表.sort(key=lambda t: -t[1])
    大陆 = 抽稀(环表[0][0], 命令.容差)
    岛屿 = {}
    碎岛数 = 0
    for 外环, 面积 in 环表[1:]:
        if 面积 < 岛屿面积门槛:
            碎岛数 += 1
            continue
        简化 = 抽稀(外环, 命令.容差)
        if len(简化) < 4:
            continue
        经度均 = sum(p[0] for p in 简化) / len(简化)
        纬度均 = sum(p[1] for p in 简化) / len(简化)
        名 = "海南岛" if (108.0 <= 经度均 <= 112.0 and 17.5 <= 纬度均 <= 21.0) else "其他岛"
        if 名 in 保留岛屿:
            岛屿[名] = 简化
        else:
            碎岛数 += 1                      # 现代小岛：不收录（见上方 保留岛屿 的说明）
    台湾 = 找国家(国家数据, "Taiwan")
    if 台湾 is not None:
        台环 = 环们(台湾.get("geometry"))
        if 台环:
            台环.sort(key=lambda t: -t[1])
            岛屿["台湾岛"] = 抽稀(台环[0][0], 命令.容差)

    行.append("")
    行.append(f"中国轮廓：{len(大陆)} 点（原始 {len(环表[0][0])} 点）")
    行.append(f"岛屿：{len(岛屿)} 个 → {list(岛屿)}（另有 {碎岛数} 个碎岛低于面积门槛未收录）")
    for 名, 点列 in 岛屿.items():
        经度们 = [p[0] for p in 点列]
        纬度们 = [p[1] for p in 点列]
        行.append(f"    {名}：{len(点列)} 点　{min(经度们):.2f}-{max(经度们):.2f}E "
                 f"{min(纬度们):.2f}-{max(纬度们):.2f}N")

    # ── 河流 ──
    水系 = []
    河名 = []
    境外河 = 0
    for 要素 in 河流数据.get("features") or []:
        属性 = 要素.get("properties") or {}
        几何 = 要素.get("geometry") or {}
        类 = 几何.get("type")
        坐标 = 几何.get("coordinates") or []
        线们 = [坐标] if 类 == "LineString" else (坐标 if 类 == "MultiLineString" else [])
        名 = str(属性.get("name") or 属性.get("NAME") or "").strip()
        for 线 in 线们:
            整线 = [(float(p[0]), float(p[1])) for p in 线]
            段们 = 夹到窗口(整线)
            for 段 in 段们:
                长度 = sum(math.hypot(段[i + 1][0] - 段[i][0], 段[i + 1][1] - 段[i][1])
                          for i in range(len(段) - 1))
                if 长度 < 河流长度门槛:
                    continue
                # 只留中国境内的河（含界河）：取段中点与两端判断
                中点 = 段[len(段) // 2]
                在中国 = (点在多边形内(中点, 大陆)
                       or 离轮廓多近(中点, 大陆) <= 0.35
                       or any(点在多边形内(p, 大陆) for p in (段[0], 段[-1])))
                if not 在中国:
                    境外河 += 1
                    continue
                简化 = 抽稀(段, 命令.容差)
                if len(简化) < 2:
                    continue
                水系.append({"名": 名 or "无名河", "类型": "河流", "点": 简化})
                if 名:
                    河名.append(名)
    行.append("")
    行.append(f"河流：{len(水系)} 段，合计 {sum(len(t['点']) for t in 水系)} 点"
             f"（长度门槛 {河流长度门槛} 度）")
    行.append(f"    名称（去重）：{sorted(set(河名))}")
    行.append(f"    已剔除境外河流段 {境外河} 段（按「段中点是否在中国境内」判定）")

    # ── 湖泊 ──
    湖数 = 0
    境外湖 = 0
    for 要素 in 湖泊数据.get("features") or []:
        属性 = 要素.get("properties") or {}
        名 = str(属性.get("name") or 属性.get("NAME") or "").strip()
        for 外环, 面积 in 环们(要素.get("geometry")):
            if 面积 < 湖泊面积门槛:
                continue
            经度们 = [p[0] for p in 外环]
            纬度们 = [p[1] for p in 外环]
            if not (在窗口内((min(经度们), min(纬度们))) and 在窗口内((max(经度们), max(纬度们)))):
                continue
            中心 = (sum(经度们) / len(经度们), sum(纬度们) / len(纬度们))
            if not 点在多边形内(中心, 大陆):
                境外湖 += 1
                continue
            简化 = 抽稀(外环, 命令.容差)
            if len(简化) < 4:
                continue
            水系.append({"名": 名 or "无名湖", "类型": "湖泊", "点": 简化})
            湖数 += 1
    行.append(f"湖泊：{湖数} 个，合计 {sum(len(t['点']) for t in 水系 if t['类型'] == '湖泊')} 点"
             f"（面积门槛 {湖泊面积门槛} 度²；已剔除境外湖泊 {境外湖} 个）")

    # ── 海岸线（只取中国自己的海岸）──
    海岸段们 = []
    海岸数据, 来源["海岸线"] = 取图层("ne_10m_coastline.geojson")
    可归属 = [大陆] + list(岛屿.values())
    for 要素 in 海岸数据.get("features") or []:
        几何 = 要素.get("geometry") or {}
        类, 坐标 = 几何.get("type"), 几何.get("coordinates") or []
        线们 = [坐标] if 类 == "LineString" else (坐标 if 类 == "MultiLineString" else [])
        for 线 in 线们:
            整线 = [(float(p[0]), float(p[1])) for p in 线]
            for 段 in 夹到窗口(整线):
                中点 = 段[len(段) // 2]
                贴着 = any(点在多边形内(中点, 环) or 离轮廓多近(中点, 环) <= 海岸线离岸门槛
                         for 环 in 可归属)
                if not 贴着:
                    continue
                简化 = 抽稀(段, 命令.容差)
                if len(简化) >= 2:
                    海岸段们.append(简化)
    行.append(f"海岸线：{len(海岸段们)} 段，合计 {sum(len(t) for t in 海岸段们)} 点"
             f"（只留贴中国轮廓/岛屿 {海岸线离岸门槛} 度以内的段）")

    # ── 写回 ──
    总点 = len(大陆) + sum(len(v) for v in 岛屿.values()) + sum(len(t["点"]) for t in 水系)
    行.append("")
    行.append(f"合计写入 {总点} 个点（原底图 89 点）")

    if 命令.报告:
        行.append("（--报告 模式：未写回文件）")
    else:
        路径 = 命令.地图
        with io.open(路径, encoding="utf-8") as f:
            地图 = json.load(f)
        地图["底图"]["中国轮廓"] = [[round(经, 4), round(纬, 4)] for 经, 纬 in 大陆]
        地图["底图"]["岛屿"] = {名: [[round(经, 4), round(纬, 4)] for 经, 纬 in 点列]
                             for 名, 点列 in 岛屿.items()}
        地图["底图"]["海岸线"] = [[[round(经, 4), round(纬, 4)] for 经, 纬 in 段]
                              for 段 in 海岸段们]
        地图["水系"] = [{"名": t["名"], "类型": t["类型"],
                       "点": [[round(经, 4), round(纬, 4)] for 经, 纬 in t["点"]]}
                      for t in 水系]
        地图["底图"]["来源说明"] = {
            "数据集": "Natural Earth（ne_10m_admin_0_countries / ne_10m_rivers_lake_centerlines / ne_10m_lakes）",
            "实际比例尺": "1:1000万" if "10m" in 来源["国界"] else "1:5000万（10m 未取到，已自动退回）",
            "许可": "公有领域（public domain），可自由使用、修改、再分发，**不需要审图号**",
            "下载地址": "https://github.com/nvkelso/natural-earth-vector/tree/master/geojson",
            "生成工具": "tools/底图轮廓生成.py",
            "抽稀容差_度": 命令.容差,
            "统计": {"中国轮廓点": len(大陆), "岛屿数": len(岛屿),
                    "海岸线段数": len(海岸段们),
                    "海岸线点": sum(len(t) for t in 海岸段们),
                    "水系段数": len(水系), "总点数": 总点},
            "说明": ("由公有领域数据生成的中国轮廓、海岸线、主要水系与湖泊。"
                   "**海岸线单独一层**，用于在州域填充之上描边：国界轮廓若拿来描边，"
                   "会沿鸭绿江/图们江割断幽州的乐浪郡（三国时确属中国）。经纬度为 WGS84，"
                   "投影由渲染器（ui/地图.py，兰勃特等角圆锥）统一施加，与本数据无关。"
                   "内陆的四川盆地/长江中下游/华北平原/关中平原靠**河流**辨认，"
                   "沿海的山东半岛/辽东半岛靠**轮廓**辨认。"),
        }
        with io.open(路径, "w", encoding="utf-8", newline="\n") as f:
            json.dump(地图, f, ensure_ascii=False, indent=1)
            f.write("\n")
        行.append(f"已写回 {os.path.relpath(路径, 根目录)}"
                 f"（{os.path.getsize(路径) / 1024:.0f} KB）")

    输出 = os.path.join(缓存目录, "底图重绘报告.txt")
    with io.open(输出, "w", encoding="utf-8", newline="\n") as f:
        f.write("底图轮廓重绘报告\n" + "=" * 88 + "\n" + "\n".join(行) + "\n")
    print("ok →", 输出)
    return 0


if __name__ == "__main__":
    raise SystemExit(主函数())
