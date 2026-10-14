# -*- coding: utf-8 -*-
r"""地形推断边界生成器：用 SRTM 高程 + 河流水系，按"最小成本路径"划分州郡。

【为什么不用 Voronoi】
config/郡界骨架.json 是"离哪个郡治近就归谁"的泰森多边形，边界全是直线段，与山川无关。
本工具改为给地形定价，让边界沿河谷与山脊走。

【数据来源（可追溯、许可清晰）】
  · DEM：SRTM 1 弧秒（AWS Open Data elevation-tiles-prod/skadi）—— NASA/NGA，公有领域，
    无需登录。已抽稀成 0.02° 网格（%TEMP%/srtm网格.bin；原始瓦片随下随删、不入库）。
  · 水系：优先 参考地图/HydroSHEDS/ 下的 HydroRIVERS；没有则退回 config/map.json 的「水系」
    （Natural Earth 10m，公有领域）。实际用了哪一个写在产物「来源」里。
  · 标记点：config/古今地名对照.json（郡治）+ config/郡属县.json（属县）。
  · 校验：参考地图/CHGIS/geojson/郡界.geojson（CHGIS V5，CC0）。

【算法：成本加权多源最短路（成本 Voronoi）】
  自然度 = max(山脊, 河谷)：山脊 = 0.5×归一化高程 + 0.5×归一化坡度；河谷 = exp(−离河/0.25°)
  成本 = 1 + 8×(1 − 自然度)       # 开阔平原最贵 → 边界不爱走那里
  从所有标记点同时 Dijkstra（8 邻域，代价＝入格成本×步长），每格归给到达代价最小的郡；
  两郡分界即两侧最小成本路径的相遇线。

【轮廓：有向边界边 → 环拼接（保证不自交）】
  不用"逐行取左右端拼环"（会得到自交的领结形）。做法：
    ① 每条"格子与外部相邻"的边记为**有向边**（区域在左）
    ② 顺首尾相接拼成闭环；一个区域可能有多个环（洞），取**面积最大**者
    ③ Douglas–Peucker 抽稀；并对结果做**自交检测**，把结果如实写进产物
"""
import argparse
import heapq
import io
import json
import math
import os
import struct
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
缓存目录 = os.environ.get("TEMP") or "/tmp"
网格路径 = os.path.join(缓存目录, "srtm网格_全窗口.bin")
网格元路径 = os.path.join(缓存目录, "srtm网格_全窗口.json")
if not os.path.isfile(网格路径):      # 退回到只盖核心区的旧网格
    网格路径 = os.path.join(缓存目录, "srtm网格.bin")
    网格元路径 = os.path.join(缓存目录, "srtm网格.json")
输出路径 = os.path.join(根目录, "config", "地形推断边界.json")

河谷尺度 = 0.25
成本惩罚 = 8.0
邻 = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


def 公里(经1, 纬1, 经2, 纬2):
    纬均 = math.radians((纬1 + 纬2) / 2)
    return math.hypot(math.radians(经2 - 经1) * 6371 * math.cos(纬均),
                      math.radians(纬2 - 纬1) * 6371)


def 读网格():
    if not os.path.isfile(网格路径):
        raise SystemExit(f"！！找不到 SRTM 网格：{网格路径}")
    with io.open(网格元路径, encoding="utf-8") as f:
        元 = json.load(f)
    with open(网格路径, "rb") as f:
        网格 = list(struct.unpack(f"<{元['宽'] * 元['高']}h", f.read()))
    return 元, 网格


def 取河网栅格():
    """优先读 HydroRIVERS 的河网栅格（去重后的 0.02° 点集）。返回 (点列表, 来源) 或 (None, 原因)。"""
    路径 = os.path.join(根目录, "参考地图", "HydroSHEDS", "HydroRIVERS_窗口_河网格.json")
    if not os.path.isfile(路径):
        return None, "没有 参考地图/HydroSHEDS/HydroRIVERS_窗口_河网格.json"
    with io.open(路径, encoding="utf-8") as f:
        数据 = json.load(f)
    点们 = [(float(a), float(b)) for a, b in 数据.get("点") or []]
    return 点们, (f"HydroRIVERS v10（hydroshEDS.org，CC0 / 开放式许可）"
                f"　河网栅格 {len(点们)} 格点，吸附到 {数据.get('分辨率_度')} 度")


def 取河流():
    """优先 HydroRIVERS（若已放到 参考地图/HydroSHEDS/），否则退回项目自带水系。"""
    目录 = os.path.join(根目录, "参考地图", "HydroSHEDS")
    文件 = None
    if os.path.isdir(目录):
        候选 = [n for n in os.listdir(目录) if n.lower().endswith(".geojson")]
        if 候选:
            文件 = os.path.join(目录, sorted(候选)[0])
    if 文件:
        with io.open(文件, encoding="utf-8") as f:
            数据 = json.load(f)
        点们 = []
        for 要 in 数据.get("features") or []:
            几何 = 要.get("geometry") or {}
            类, 坐标 = 几何.get("type"), 几何.get("coordinates") or []
            线们 = [坐标] if 类 == "LineString" else (坐标 if 类 == "MultiLineString" else [])
            for 线 in 线们:
                点们 += [(float(p[0]), float(p[1])) for p in 线]
        return 点们, f"HydroRIVERS（{os.path.basename(文件)}，CC0）"
    with io.open(os.path.join(根目录, "config", "map.json"), encoding="utf-8") as f:
        地图 = json.load(f)
    点们 = []
    for 条 in 地图.get("水系") or []:
        if 条.get("类型") == "河流":
            点们 += [(p[0], p[1]) for p in 条["点"]]
    备注 = ("config/map.json 的「水系」（Natural Earth 10m，公有领域）；"
          "未检测到 参考地图/HydroSHEDS/ 下的 HydroRIVERS")
    return 点们, 备注


def 建成本场(元, 网格, 河流点, 报告):
    经度0, 纬度0 = 元["窗口"][0], 元["窗口"][1]
    宽, 高, 分辨率 = 元["宽"], 元["高"], 元["分辨率_度"]
    有效 = [v for v in 网格 if v != -32768]
    最低, 最高 = min(有效), max(有效)
    跨度 = max(1.0, 最高 - 最低)
    坡度 = [0.0] * (宽 * 高)
    for j in range(高):
        for i in range(宽):
            格 = j * 宽 + i
            if 网格[格] == -32768:
                continue
            h = 网格[格]
            最 = 0.0
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ni, nj = i + di, j + dj
                if 0 <= ni < 宽 and 0 <= nj < 高:
                    邻格 = nj * 宽 + ni
                    if 网格[邻格] != -32768:
                        最 = max(最, abs(h - 网格[邻格]))
            坡度[格] = 最
    坡度最大 = max(1.0, max(坡度))
    河网, 河网来源 = 取河网栅格()
    if 河网 is not None:
        报告.append(f"离河距离：用距离变换（{河网来源}）")
        成本 = 建成本场_距离变换(元, 网格, 河网, 报告)
        return 成本
    河桶 = {}
    for 经, 纬 in 河流点:
        if not (元["窗口"][0] <= 经 <= 元["窗口"][2]
                and 元["窗口"][1] <= 纬 <= 元["窗口"][3]):
            continue
        键 = (int((经 - 经度0) / 分辨率), int((纬 - 纬度0) / 分辨率))
        河桶.setdefault(键, []).append((经, 纬))
    成本 = [0.0] * (宽 * 高)
    贴河 = 0
    for j in range(高):
        纬度 = 纬度0 + j * 分辨率
        for i in range(宽):
            格 = j * 宽 + i
            经度 = 经度0 + i * 分辨率
            山脊 = 0.5 * ((网格[格] - 最低) / 跨度) + 0.5 * (坡度[格] / 坡度最大)
            最近 = 999.0
            for di in range(-3, 4):
                for dj in range(-3, 4):
                    for 经, 纬 in 河桶.get((i + di, j + dj), ()):
                        最近 = min(最近, math.hypot(经 - 经度, 纬 - 纬度))
            河谷 = math.exp(-最近 / 河谷尺度) if 最近 < 999 else 0.0
            if 河谷 > 0.5:
                贴河 += 1
            成本[格] = 1.0 + 成本惩罚 * (1.0 - max(山脊, 河谷))
    报告.append(f"成本场 {min(成本):.2f}–{max(成本):.2f}，「贴河」格 {贴河} 个"
              f"（{贴河 / (宽 * 高):.1%}）；高程 {最低}–{最高} 米")
    return 成本


def 建成本场_距离变换(元, 网格, 河网, 报告):
    """用 Chamfer 两遍扫描算"每格到最近河网格的距离"，再合成成本场。

    比逐格做近邻搜索快几个数量级：246 万个河网点若逐格搜，5.8M 个网格算不完；
    距离变换只扫两遍网格。
    """
    经度0, 纬度0 = 元["窗口"][0], 元["窗口"][1]
    宽, 高, 分辨率 = 元["宽"], 元["高"], 元["分辨率_度"]
    有效 = [v for v in 网格 if v != -32768]
    最低, 最高 = min(有效), max(有效)
    跨度 = max(1.0, 最高 - 最低)
    坡度 = [0.0] * (宽 * 高)
    for j in range(高):
        for i in range(宽):
            格 = j * 宽 + i
            if 网格[格] == -32768:
                continue
            h = 网格[格]
            最 = 0.0
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ni, nj = i + di, j + dj
                if 0 <= ni < 宽 and 0 <= nj < 高:
                    邻格 = nj * 宽 + ni
                    if 网格[邻格] != -32768:
                        最 = max(最, abs(h - 网格[邻格]))
            坡度[格] = 最
    坡度最大 = max(1.0, max(坡度))
    大数 = 1 << 20
    距河 = [大数] * (宽 * 高)
    命中 = 0
    for 经, 纬 in 河网:
        i = int(round((经 - 经度0) / 分辨率))
        j = int(round((纬 - 纬度0) / 分辨率))
        if 0 <= i < 宽 and 0 <= j < 高:
            距河[j * 宽 + i] = 0
            命中 += 1
    报告.append(f"河网栅格落在网格内的点 {命中} / {len(河网)}")
    for j in range(高):
        基 = j * 宽
        for i in range(宽):
            格 = 基 + i
            if 距河[格] == 0:
                continue
            最 = 距河[格]
            if j > 0:
                最 = min(最, 距河[格 - 宽] + 5)
                if i > 0:
                    最 = min(最, 距河[格 - 宽 - 1] + 7)
                if i + 1 < 宽:
                    最 = min(最, 距河[格 - 宽 + 1] + 7)
            if i > 0:
                最 = min(最, 距河[格 - 1] + 5)
            距河[格] = 最
    for j in range(高 - 1, -1, -1):
        基 = j * 宽
        for i in range(宽 - 1, -1, -1):
            格 = 基 + i
            if 距河[格] == 0:
                continue
            最 = 距河[格]
            if j + 1 < 高:
                最 = min(最, 距河[格 + 宽] + 5)
                if i > 0:
                    最 = min(最, 距河[格 + 宽 - 1] + 7)
                if i + 1 < 宽:
                    最 = min(最, 距河[格 + 宽 + 1] + 7)
            if i + 1 < 宽:
                最 = min(最, 距河[格 + 1] + 5)
            距河[格] = 最
    成本 = [0.0] * (宽 * 高)
    贴河 = 0
    for 格 in range(宽 * 高):
        距离度 = 距河[格] / 5.0 * 分辨率
        河谷 = math.exp(-距离度 / 河谷尺度) if 距离度 < 3.0 else 0.0
        if 河谷 > 0.5:
            贴河 += 1
        山脊 = 0.5 * ((网格[格] - 最低) / 跨度) + 0.5 * (坡度[格] / 坡度最大)
        成本[格] = 1.0 + 成本惩罚 * (1.0 - max(山脊, 河谷))
    报告.append(f"成本场 {min(成本):.2f}–{max(成本):.2f}，「贴河」格 {贴河} 个"
              f"（{贴河 / (宽 * 高):.1%}）；高程 {最低}–{最高} 米")
    return 成本


def 标记点们():
    点们 = []
    with io.open(os.path.join(根目录, "config", "古今地名对照.json"), encoding="utf-8") as f:
        对照 = json.load(f)
    for 条 in 对照["条目"]:
        坐标 = 条.get("治所坐标")
        if isinstance(坐标, list) and len(坐标) == 2:
            点们.append((条["郡"], 条["郡"] + "·治所", float(坐标[0]), float(坐标[1])))
    with io.open(os.path.join(根目录, "config", "郡属县.json"), encoding="utf-8") as f:
        属县 = json.load(f)
    for 郡, 县们 in (属县.get("郡属县") or {}).items():
        for 县 in 县们:
            坐标 = 县.get("坐标")
            if (isinstance(坐标, list) and len(坐标) == 2
                    and 县.get("置信度") != "存疑"):
                点们.append((郡, 县.get("县", "县") + "县",
                           float(坐标[0]), float(坐标[1])))
    return 点们


def 多源扩散(成本, 元, 点们, 报告):
    经度0, 纬度0 = 元["窗口"][0], 元["窗口"][1]
    宽, 高, 分辨率 = 元["宽"], 元["高"], 元["分辨率_度"]
    郡序, 郡名 = {}, []
    标签 = [-1] * (宽 * 高)
    代价 = [float("inf")] * (宽 * 高)
    堆 = []
    锚点 = {}
    进 = 0
    for 郡, 名, 经, 纬 in 点们:
        if not (元["窗口"][0] <= 经 <= 元["窗口"][2]
                and 元["窗口"][1] <= 纬 <= 元["窗口"][3]):
            continue
        i, j = int((经 - 经度0) / 分辨率), int((纬 - 纬度0) / 分辨率)
        if not (0 <= i < 宽 and 0 <= j < 高):
            continue
        if 郡 not in 郡序:
            郡序[郡] = len(郡名)
            郡名.append(郡)
        序 = 郡序[郡]
        锚点.setdefault(序, []).append(名)
        进 += 1
        格 = j * 宽 + i
        if 代价[格] > 0.0:
            代价[格] = 0.0
            标签[格] = 序
            heapq.heappush(堆, (0.0, 格))
    报告.append(f"标记点 {len(点们)} 个，{进} 个落在窗口内，涉及 {len(郡名)} 个郡")
    步长 = 分辨率 * 111.0
    斜步 = 步长 * math.sqrt(2)
    权重 = {(1, 0): 步长, (-1, 0): 步长, (0, 1): 步长, (0, -1): 步长,
          (1, 1): 斜步, (1, -1): 斜步, (-1, 1): 斜步, (-1, -1): 斜步}
    while 堆:
        当前, 格 = heapq.heappop(堆)
        if 当前 > 代价[格]:
            continue
        i, j = 格 % 宽, 格 // 宽
        for di, dj in 邻:
            ni, nj = i + di, j + dj
            if not (0 <= ni < 宽 and 0 <= nj < 高):
                continue
            邻格 = nj * 宽 + ni
            新 = 当前 + 成本[邻格] * 权重[(di, dj)]
            if 新 < 代价[邻格]:
                代价[邻格] = 新
                标签[邻格] = 标签[格]
                heapq.heappush(堆, (新, 邻格))
    覆盖 = sum(1 for t in 标签 if t >= 0)
    报告.append(f"Dijkstra 完成：覆盖 {覆盖} 格（{覆盖 / (宽 * 高):.1%}）")
    return 标签, 郡名, 锚点


def 剪毛刺(掩膜, 宽, 高, 轮数=2):
    """反复剪掉"细毛刺"：8 邻域里同掩膜格数 ≤ 2 的细胞。

    为什么必须剪：州郡区域里会有大量 1 格宽的细丝（地形成本造成的锯齿）。
    边界追踪会沿着细丝走出去再走回来，得到一个来回游走的退化环 ——
    实测河南尹因此出现 28 万个点、吴郡 1 万个点。剪掉细丝后环就干净了，
    而形状几乎不变（细丝本来只有 1 格宽，1:1000 万比例尺下肉眼看不见）。
    """
    for _ in range(轮数):
        去掉 = []
        for 格 in 掩膜:
            i, j = 格 % 宽, 格 // 宽
            同 = 0
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    if di == 0 and dj == 0:
                        continue
                    ni, nj = i + di, j + dj
                    if 0 <= ni < 宽 and 0 <= nj < 高 and (nj * 宽 + ni) in 掩膜:
                        同 += 1
            if 同 <= 2:
                去掉.append(格)
        if not 去掉:
            break
        掩膜.difference_update(去掉)
    return 掩膜


def 只留大块(掩膜, 宽, 高, 最小格数=20):
    """只保留 4-连通、格数 ≥ 最小格数 的块。返回 (新掩膜, 丢弃格数, 丢弃块数)。

    为什么这么做：州郡区域里散布着成千上万个 1–4 格的碎块（地形噪声与海陆交界造成），
    它们让边界图出现大量「入度≠出度」的顶点，边界链走到那里就走不通、
    于是被静默吞掉（实测蜀郡 106 万条边只有 1% 进了环）。
    碎块本身在 1:1000 万比例尺下小到看不见，剔除它们不影响形状，却能让边界图恢复平衡。
    """
    见过 = set()
    大块 = set()
    丢格 = 0
    丢块 = 0
    for 起 in 掩膜:
        if 起 in 见过:
            continue
        栈 = [起]
        见过.add(起)
        块 = []
        while 栈:
            格 = 栈.pop()
            块.append(格)
            i, j = 格 % 宽, 格 // 宽
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ni, nj = i + di, j + dj
                if 0 <= ni < 宽 and 0 <= nj < 高:
                    邻 = nj * 宽 + ni
                    if 邻 in 掩膜 and 邻 not in 见过:
                        见过.add(邻)
                        栈.append(邻)
        if len(块) >= 最小格数:
            大块.update(块)
        else:
            丢格 += len(块)
            丢块 += 1
    return 大块, 丢格, 丢块


def 有向边集合(标签, 宽, 高, 序, 掩膜=None):
    """"区域与外部相邻"的每条边记成有向边（行进时区域在右手边），顶点为格点 (i, j)。

    掩膜 给出真正算作该郡的格子（用于排除海域格）；为 None 时退化为只看标签。
    """
    def 在区(i, j):
        if not (0 <= i < 宽 and 0 <= j < 高):
            return False
        if 掩膜 is None:
            return 标签[j * 宽 + i] == 序
        return (j * 宽 + i) in 掩膜
    边 = set()
    for j in range(高):
        for i in range(宽):
            if 标签[j * 宽 + i] != 序:
                continue
            # 格子四角：A=(i,j) 左上　B=(i+1,j) 右上　C=(i+1,j+1) 右下　D=(i,j+1) 左下
            # 每条有向边都按「行进时区域在右手边」定向，四边方向一致才能首尾拼成闭环
            if not 在区(i, j - 1):          # 上边在界外：A→B
                边.add(((i, j), (i + 1, j)))
            if not 在区(i, j + 1):          # 下边在界外：C→D
                边.add(((i + 1, j + 1), (i, j + 1)))
            if not 在区(i - 1, j):          # 左边在界外：D→A
                边.add(((i, j + 1), (i, j)))
            if not 在区(i + 1, j):          # 右边在界外：B→C
                边.add(((i + 1, j), (i + 1, j + 1)))
    return 边


def 拼环(边):
    """按**最右转**规则把有向边缝成简单环。

    每个顶点可能有多条出边（区域有洞、有离岛、或有对角相接的掐点时就会这样）。
    若随便取一条，会把几个环缝成一个来回游走的退化环 —— 点会爆炸、环会自交。
    正确做法：在每个顶点，从"入边的反向"出发**顺时针找第一条可用出边**，
    这样会先把眼前这块区域的边界走完，洞与离岛各自成独立环。
    """
    出发 = {}
    for 起, 止 in 边:
        出发.setdefault(起, []).append(止)
    for 起 in 出发:
        出发[起].sort()                       # 稳定排序，保证结果确定
    已用 = set()
    环们 = []
    for 首边 in sorted(边):
        if 首边 in 已用:
            continue
        起点 = 首边[0]
        环 = [起点]
        当前 = 首边
        里程 = 0
        while True:
            已用.add(当前)
            环.append(当前[1])
            甲, 乙 = 当前
            if 乙 == 起点 and len(环) > 3:
                break
            里程 += 1
            if 里程 > len(边) + 4:           # 兜底：绝不允许无限绕
                break
            候选 = [e for e in ((乙, t) for t in 出发.get(乙, ())) if e not in 已用]
            if not 候选:
                break
            反 = (甲[0] - 乙[0], 甲[1] - 乙[1])          # 入边的反向（回到甲的方向）
            最好 = None
            for e in 候选:
                出 = (e[1][0] - 乙[0], e[1][1] - 乙[1])
                叉 = 反[0] * 出[1] - 反[1] * 出[0]
                点 = 反[0] * 出[0] + 反[1] * 出[1]
                角 = math.atan2(叉, 点)                   # (-π, π]，负 = 右转
                if 角 >= 0:
                    角 -= 2 * math.pi                     # 把右转排到更前（值更小）
                if 最好 is None or 角 < 最好[0]:
                    最好 = (角, e)
            当前 = 最好[1]
        if len(环) >= 4 and 环[0] == 环[-1]:
            环们.append(环)
    return 环们


def 环面积(环):
    和 = 0.0
    for k in range(len(环) - 1):
        x1, y1 = 环[k]
        x2, y2 = 环[k + 1]
        和 += x1 * y2 - x2 * y1
    return abs(和) / 2.0


抽稀统计 = {"调用": 0, "最大深度": 0}


def 抽稀(点列, 容差, _深=0):
    抽稀统计["调用"] += 1
    抽稀统计["最大深度"] = max(抽稀统计["最大深度"], _深)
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
    return 抽稀(点列[:位置 + 1], 容差, _深 + 1)[:-1] + 抽稀(点列[位置:], 容差, _深 + 1)


def 自交(环):
    def 叉(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])

    def 相交(a, b, c, d):
        d1, d2 = 叉(c, d, a), 叉(c, d, b)
        d3, d4 = 叉(a, b, c), 叉(a, b, d)
        return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))
    n = len(环) - 1
    对 = 0
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j >= n - 1:
                continue
            if 相交(环[i], 环[i + 1], 环[j], 环[j + 1]):
                对 += 1
    return 对


def 主函数():
    解析 = argparse.ArgumentParser(description="用 SRTM 高程 + 水系生成地形推断边界")
    解析.add_argument("--容差", type=float, default=0.1)
    解析.add_argument("--偏差阈值", type=float, default=1.5)
    解析.add_argument("--报告", action="store_true")
    命令 = 解析.parse_args()

    报告 = []
    元, 网格 = 读网格()
    报告.append(f"SRTM 网格 {元['宽']}×{元['高']} @ {元['分辨率_度']} 度"
              f"（窗口 {元['窗口']}，覆盖 {元['有数据格'] / (元['宽'] * 元['高']):.1%}）")
    河流点, 河流来源 = 取河流()
    报告.append(f"河流点 {len(河流点)} 个　来源：{河流来源}")
    河网, 河网来源 = 取河网栅格()   # 供下面的「来源」字段用（成本场内部也会取一次）
    成本 = 建成本场(元, 网格, 河流点, 报告)
    # 海域格（高程 < 0）不参与划分：给它们极高的成本，并在描边时排除，
    # 否则 Dijkstra 会把郡的领地一直铺到海上、画出一条条海上分界线。
    海域数 = 0
    for k, v in enumerate(网格):
        if v < 0:
            成本[k] = 1e6
            海域数 += 1
    报告.append(f"海域格 {海域数} 个已排除（不予划分、不描边）")
    标签, 郡名, 锚点 = 多源扩散(成本, 元, 标记点们(), 报告)

    宽, 高, 分辨率 = 元["宽"], 元["高"], 元["分辨率_度"]
    经度0, 纬度0 = 元["窗口"][0], 元["窗口"][1]
    格数 = {}
    for t in 标签:
        if t >= 0:
            格数[t] = 格数.get(t, 0) + 1

    郡们 = []
    碎片记录 = []
    for 序, 名 in enumerate(郡名):
        掩膜 = set()
        for k, t in enumerate(标签):
            if t == 序 and 网格[k] >= 0:
                掩膜.add(k)
        掩膜, 丢格, 丢块 = 只留大块(掩膜, 宽, 高, 20)
        if 丢块:
            碎片记录.append(f"{名}：剔除 {丢块} 个碎块共 {丢格} 格"
                          f"（剩余 {len(掩膜)} 格）")
        边集合 = 有向边集合(标签, 宽, 高, 序, 掩膜)
        环们 = 拼环(边集合)
        用掉的边 = sum(len(r) - 1 for r in 环们)
        if 用掉的边 < len(边集合) * 0.95:
            报告.append(f"  ⚠ {名}：边界边 {len(边集合)} 条，只有 {用掉的边} 条进了环"
                      f"（{用掉的边 / len(边集合):.0%}）—— 未闭合的链被吞掉了")
        if not 环们:
            continue
        环们.sort(key=环面积, reverse=True)
        经纬 = [(round(经度0 + i * 分辨率, 4), round(纬度0 + j * 分辨率, 4))
              for i, j in 环们[0]]
        关注 = 名 in ("河南尹", "豫章郡", "吴郡", "会稽郡")
        if 关注:
            抽稀统计["调用"] = 0
            抽稀统计["最大深度"] = 0
            原始主环长 = len(环们[0]) - 1
            送入抽稀 = len(经纬)
        经纬 = 抽稀(经纬, 命令.容差)
        if 关注:
            报告.append(f"【量测·{名}】掩膜 {len(掩膜)} 格　边界边 {len(边集合)} 条　"
                      f"环 {len(环们)} 个　①原始主环 {原始主环长} 边　"
                      f"②送入抽稀 {送入抽稀} 点　③抽稀后 {len(经纬)} 点　"
                      f"④抽稀调用 {抽稀统计['调用']} 次、最大深度 {抽稀统计['最大深度']}")
        if 经纬[0] != 经纬[-1]:
            经纬.append(经纬[0])
        锚 = sorted(set(锚点.get(序, [])))
        郡们.append({"郡": 名, "锚点": 锚, "锚点数": len(锚),
                   "证据强度": "高（有属县点位）" if len(锚) > 1 else "低（仅治所单点）",
                   "格数": 格数.get(序, 0), "洞数": max(0, len(环们) - 1),
                   "自交对数": 自交(经纬), "环": 经纬, "点数": len(经纬)})

    chgis = os.path.join(根目录, "参考地图", "CHGIS", "geojson", "郡界.geojson")
    校验 = {"权威数据": "参考地图/CHGIS/geojson/郡界.geojson（CHGIS V5，CC0）",
          "可比对郡数": 0, "待考据郡": [], "明细": []}
    if os.path.isfile(chgis):
        with io.open(chgis, encoding="utf-8") as f:
            参考 = json.load(f)
        参考表 = {}
        for 要 in 参考.get("features") or []:
            名 = str((要.get("properties") or {}).get("名称") or "").strip()
            几何 = 要.get("geometry") or {}
            if 几何.get("type") == "Polygon" and 名:
                参考表.setdefault(名, []).extend(
                    [(float(p[0]), float(p[1])) for p in (几何.get("coordinates") or [[]])[0]])
        for 条 in 郡们:
            参 = 参考表.get(条["郡"])
            if not 参:
                continue
            校验["可比对郡数"] += 1
            平均 = sum(min(公里(经, 纬, p[0], p[1]) for p in 条["环"]) for 经, 纬 in 参) / len(参)
            条["与CHGIS平均偏差_公里"] = round(平均, 1)
            if 平均 > 命令.偏差阈值 * 111.0:
                条["待考据"] = True
                校验["待考据郡"].append(条["郡"])
            校验["明细"].append({"郡": 条["郡"], "平均偏差_公里": round(平均, 1)})
    else:
        校验["说明"] = "本机没有 CHGIS 郡界数据，全部标「待考据」"
    for 条 in 郡们:
        if 条["证据强度"].startswith("低") and 条["郡"] not in 校验["待考据郡"]:
            条["待考据"] = True
            校验["待考据郡"].append(条["郡"])

    结果 = {
        "说明": ("用 SRTM 高程与河流水系、按「最小成本路径」划分的州郡边界。"
               "**这是地形推断，不是考证边界**：边界沿河谷与山脊走，走向由地形决定、无史料依据。"),
        "方法": ("成本加权多源 Dijkstra（成本 Voronoi）：成本 = 1 + 8×(1−自然度)，"
               "自然度 = max(山脊, 河谷)；山脊 = 0.5×归一化高程 + 0.5×归一化坡度，"
               "河谷 = exp(−离河距离/0.25°)。两郡分界即两侧最小成本路径的相遇线。"
               "轮廓由「有向边界边 → 环拼接」得到，取面积最大环，再 Douglas-Peucker 抽稀，"
               "因此是简单多边形（产物附自交检测结果）。"),
        "参数": {"窗口": 元["窗口"], "分辨率_度": 分辨率, "抽稀容差_度": 命令.容差,
               "偏差阈值_度": 命令.偏差阈值, "河谷尺度_度": 河谷尺度, "成本惩罚": 成本惩罚},
        "来源": {"DEM": "SRTM 1 弧秒（AWS Open Data elevation-tiles-prod/skadi）—— "
                     "NASA/NGA，公有领域，无需登录",
               "DEM处理": "下载后立即抽稀到 0.02° 网格并删除原始瓦片；原始数据不入库",
               "水系": (河网来源 if 河网 is not None else 河流来源),
               "标记点": "config/古今地名对照.json（郡治）+ config/郡属县.json（属县）"},
        "警告": ("**这是地形推断边界，不是考据边界**。另有：只有 6 个郡有属县点位（共 71 个），"
               "其余郡仅一个治所点 —— **低锚点密度区域，边界为地形推断、非考证，仅供参照**。"
               "逐郡见各条「证据强度」与「待考据」字段。"),
        "校验": 校验,
        "统计": {"郡数": len(郡们), "网格": [宽, 高], "分辨率_度": 分辨率,
               "总点数": sum(条["点数"] for 条 in 郡们),
               "自交总数": sum(条["自交对数"] for 条 in 郡们),
               "待考据郡数": len(校验["待考据郡"])},
        "郡": 郡们,
    }

    报告.append(f"碎块剔除：{len(碎片记录)} 个郡有碎块被剔除")
    报告.extend("  " + t for t in 碎片记录[:6])
    行 = list(报告)
    行.append("")
    行.append(f"{'郡':<10}{'锚点':>5}{'证据强度':<22}{'格数':>8}{'环点':>7}"
             f"{'洞':>4}{'自交':>5}{'CHGISkm':>10}{'待考据':>7}")
    for 条 in 郡们:
        行.append(f"{条['郡']:<10}{条['锚点数']:>5}{条['证据强度']:<22}{条['格数']:>8}"
                 f"{条['点数']:>7}{条['洞数']:>4}{条['自交对数']:>5}"
                 f"{str(条.get('与CHGIS平均偏差_公里', '—')):>10}"
                 f"{('是' if 条.get('待考据') else '否'):>7}")
    行.append("")
    行.append(f"合计 {len(郡们)} 郡、{结果['统计']['总点数']} 点、"
             f"自交 {结果['统计']['自交总数']} 处、待考据 {结果['统计']['待考据郡数']} 郡")

    if 命令.报告:
        行.append("（--报告 模式：未写文件）")
    else:
        with io.open(输出路径, "w", encoding="utf-8", newline="\n") as f:
            json.dump(结果, f, ensure_ascii=False, indent=1)
            f.write("\n")
        行.append(f"已写出 {os.path.relpath(输出路径, 根目录)}"
                 f"（{os.path.getsize(输出路径) / 1024:.0f} KB）")

    with io.open(os.path.join(缓存目录, "地形边界报告.txt"), "w", encoding="utf-8",
                 newline="\n") as f:
        f.write("地形推断边界生成报告\n" + "=" * 100 + "\n" + "\n".join(行) + "\n")
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(主函数())
