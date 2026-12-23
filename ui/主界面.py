# -*- coding: utf-8 -*-
"""《九州经略》图形界面（tkinter，Python 标准库，零第三方依赖）。

启动：
    python ui/主界面.py            # 直接运行
    python main.py --gui           # 从根入口进入

设计要点
--------
1. **界面不含任何游戏规则**。所有判定、结算、菜单流程都由引擎（src/蜀汉突围.py）完成，
   界面只做两件事：把状态画出来、把玩家意图送回去（见 src/游戏接口.py 的说明）。
2. **菜单即按钮**：引擎本来是用 print 打印菜单、用 input 读答案；本界面把引擎打印出来的
   「1. xxx / A. xxx」解析成可点击的按钮——因此**新增任何引擎菜单都不需要改界面代码**。
3. 存档为三个固定槽位（slot1~slot3），可存可读，槽位摘要直接读存档文件。
4. 打包：`python tools/打包exe.py` 生成单文件 exe（见该脚本说明）。
"""
import os
import re
import sys
import tkinter as tk
from tkinter import messagebox, ttk

# 生产模块位于 src/：无论从哪个目录启动都能找到
# 打包成 exe 后，模块由 PyInstaller 释放到 sys._MEIPASS，此时 sys.path 已包含该目录，
# 因此这里只在源码运行时按目录关系补路径（打包时不会用到）。
def _定位目录():
    if getattr(sys, "frozen", False):
        根 = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
        return 根, os.path.join(根, "src")
    return (os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))


仓库根目录, 源码目录 = _定位目录()
自己目录 = os.path.dirname(os.path.abspath(__file__))
for 目录 in (源码目录, 仓库根目录, 自己目录):
    if os.path.isdir(目录) and 目录 not in sys.path:
        sys.path.insert(0, 目录)

from project_info import 自检报告文件名, 项目名称  # noqa: E402
import 游戏接口  # noqa: E402  （本地模块）
import 资产  # noqa: E402  （本地模块：配色与字体一律经它读取）
import 地图  # noqa: E402  （本地模块：游戏内图形地图）

# 从引擎打印的菜单里认出「可点击选项」：1. xxx ／ A. xxx ／ 1、xxx ／ 1) xxx
选项模式 = re.compile(r"^\s*([0-9]{1,2}|[A-Za-z])[.、)]\s*(\S.*)$")

# 配色一律来自 assets/theme.json（经 ui/资产.py 读取），本文件不得写死颜色。
配色 = {
    "底": 资产.颜色("窗口底"), "面": 资产.颜色("面板底"), "边": 资产.颜色("边框"),
    "主字": 资产.颜色("主字"), "次字": 资产.颜色("次字"),
    "蜀": 资产.颜色("蜀汉"), "魏": 资产.颜色("曹魏"), "吴": 资产.颜色("东吴"),
}


class 选项对话框(tk.Toplevel):
    """把引擎打印的菜单变成可点选项的模态对话框。

    返回约定与引擎一致：**取消 → "0"**（引擎中 0 普遍表示"返回/放弃"）。
    """

    def __init__(self, 父窗口, 提示, 最近输出):
        super().__init__(父窗口)
        self.结果 = "0"
        self.title("请选择")
        self.configure(bg=配色["底"])
        self.resizable(False, False)
        self.transient(父窗口)

        提示 = (提示 or "").strip() or "请输入："
        # 选项可能出现在"提示文本"里（例如 请选择：1. 接受结盟  2. 婉拒：），也可能在刚打印的菜单里
        选项 = self._解析(提示) or self._解析("\n".join(最近输出[-30:]))

        外框 = ttk.Frame(self, padding=14)
        外框.pack(fill="both", expand=True)

        ttk.Label(外框, text=提示, style="提示.TLabel",
                  wraplength=430, justify="left").pack(anchor="w", pady=(0, 4))

        if 选项:
            ttk.Label(外框, text="可选项（点击即确认）：", style="次.TLabel").pack(anchor="w")
            钮框 = ttk.Frame(外框)
            钮框.pack(fill="x", pady=(4, 8))
            for 值, 文本 in 选项:
                ttk.Button(钮框, text=f"{值}. {文本}"[:58], width=52,
                           command=lambda 值=值: self._选定(值)).pack(fill="x", pady=2)

        手框 = ttk.Frame(外框)
        手框.pack(fill="x", pady=(8, 0))
        ttk.Label(手框, text="或手动输入：", style="次.TLabel").pack(side="left")
        self.输入框 = ttk.Entry(手框, width=14)
        self.输入框.pack(side="left", padx=6)
        self.输入框.bind("<Return>", lambda 事件: self._选定(self.输入框.get().strip()))
        ttk.Button(手框, text="确定", command=lambda: self._选定(self.输入框.get().strip())).pack(side="left")
        ttk.Button(手框, text="取消(返回)", command=self._取消).pack(side="left", padx=6)

        if not 选项:
            self.输入框.focus_set()

        self._居中(父窗口)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._取消)
        self.wait_window(self)

    @staticmethod
    def _解析(文本):
        """按出现顺序抽取选项；遇到空行/非选项行则重置（只保留最后一段连续菜单）。"""
        结果 = []
        for 行 in 文本.splitlines():
            if not 行.strip():
                continue
            匹配 = 选项模式.match(行)
            if 匹配:
                结果.append((匹配.group(1), 匹配.group(2).strip()))
            else:
                结果 = []      # 不在菜单块里 → 清空，确保只取最后一段
        return 结果

    def _选定(self, 值):
        值 = (值 or "").strip()
        if 值 == "":
            值 = "0"
        self.结果 = 值
        self.destroy()

    def _取消(self):
        self.结果 = "0"
        self.destroy()

    def _居中(self, 父窗口):
        self.update_idletasks()
        宽, 高 = self.winfo_width(), self.winfo_height()
        x = 父窗口.winfo_rootx() + (父窗口.winfo_width() - 宽) // 2
        y = 父窗口.winfo_rooty() + (父窗口.winfo_height() - 高) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")


class 主窗口(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(项目名称)
        self.configure(bg=配色["底"])
        self.geometry("1280x900")
        self.minsize(1080, 740)
        self.会话 = 游戏接口.会话()
        self.可用剧本们 = self.会话.可用剧本()
        self.当前剧本标识 = "shuhan_208_09"
        self.自动演示中 = False
        self.地图数据, self.地图错误 = 地图.载入地图数据()
        # 商用安全、严格物理共边的十三州唯一主疆域运行包（旧四套冲突边界层已于 M1-C 退役归档）
        self.共边数据, self.共边问题 = 地图.载入共边地图()
        self.当前选中县 = None
        self.邻县行映射 = {}
        self.图谱 = None
        self._建样式()
        self._建菜单()
        self._建布局()
        self.新开局(问确认=False)

    # ── 样式 ──
    def _建样式(self):
        样式 = ttk.Style(self)
        try:
            样式.theme_use("clam")
        except tk.TclError:
            pass
        # 字号一律经 资产.字号() 取，不再写死数字 ——
        # 否则 theme.json 的「字号」段声明了却不起作用（换皮又得回来改代码）。
        样式.configure(".", background=配色["底"], foreground=配色["主字"],
                    font=资产.字体("正文", 资产.字号("正文", 10)))
        样式.configure("TFrame", background=配色["底"])
        样式.configure("TLabel", background=配色["底"], foreground=配色["主字"])
        样式.configure("提示.TLabel", font=资产.字体("标题", 资产.字号("提示", 11), True),
                    foreground=资产.颜色("深字"))
        样式.configure("次.TLabel", foreground=配色["次字"],
                    font=资产.字体("正文", 资产.字号("小字", 9)))
        样式.configure("标题.TLabel", font=资产.字体("标题", 资产.字号("窗口标题", 11), True),
                    foreground=资产.颜色("标题字"))
        样式.configure("数值.TLabel", font=资产.字体("等宽", 资产.字号("数值", 11), True),
                    foreground=资产.颜色("深字"))
        样式.configure("TLabelframe", background=配色["底"], bordercolor=配色["边"])
        样式.configure("TLabelframe.Label", background=配色["底"], foreground=资产.颜色("小标题字"),
                    font=资产.字体("标题", 资产.字号("面板小标题", 10), True))
        样式.configure("TButton", padding=(6, 5))
        样式.configure("行动.TButton", font=资产.字体("标题", 资产.字号("正文", 10), True),
                    padding=(6, 8))
        # 主操作（结束回合）必须一眼看出是主操作：用主题里的强调色，而不是与次操作同款。
        样式.configure("回合.TButton", font=资产.字体("标题", 资产.字号("回合按钮", 11), True),
                    padding=(6, 12), background=资产.颜色("强调按钮底"),
                    foreground=资产.颜色("强调按钮字"), borderwidth=0)
        样式.map("回合.TButton",
                 background=[("pressed", 资产.颜色("强调按钮悬停")),
                             ("active", 资产.颜色("强调按钮悬停"))],
                 foreground=[("disabled", 配色["次字"])])
        # 行高跟着表格字号走：字号调大时行不会被裁掉
        样式.configure("Treeview", rowheight=资产.字号("表格", 9) + 14,
                    fieldbackground=配色["面"], background=配色["面"],
                    foreground=配色["主字"])
        样式.configure("Treeview.Heading", font=资产.字体("标题", 资产.字号("表格", 9), True),
                    background=资产.颜色("标题字"), foreground=资产.颜色("强调按钮字"),
                    relief="flat", padding=(2, 4))
        样式.map("Treeview.Heading", background=[("active", 配色["边"])])
        样式.map("Treeview", background=[("selected", 资产.颜色("强调"))],
                 foreground=[("selected", 资产.颜色("强调按钮字"))])

    # ── 菜单栏 ──
    def _建菜单(self):
        条 = tk.Menu(self)
        游戏 = tk.Menu(条, tearoff=0)
        游戏.add_command(label="新开局（当前阵营）", accelerator="Ctrl+N", command=lambda: self.新开局())
        切换剧本 = tk.Menu(游戏, tearoff=0)
        for 剧本项 in self.可用剧本们:
            标识 = 剧本项["剧本标识"]
            标签 = f"{剧本项['玩家称谓']} · {剧本项['剧本名称']}"
            切换剧本.add_command(label=标签, command=lambda 标识=标识: self.新开局(问确认=True, 剧本标识=标识))
        游戏.add_cascade(label="切换阵营剧本", menu=切换剧本)
        游戏.add_separator()
        读取 = tk.Menu(游戏, tearoff=0)
        保存 = tk.Menu(游戏, tearoff=0)
        for 槽位 in 游戏接口.槽位们:
            名 = 游戏接口.槽位显示名[槽位]
            读取.add_command(label=名, command=lambda 槽位=槽位: self.读档(槽位))
            保存.add_command(label=名, command=lambda 槽位=槽位: self.存档(槽位))
        游戏.add_cascade(label="读取存档", menu=读取)
        游戏.add_cascade(label="保存到槽位", menu=保存)
        游戏.add_separator()
        游戏.add_command(label="退出", accelerator="Alt+F4", command=self.退出)
        条.add_cascade(label="游戏", menu=游戏)

        视图 = tk.Menu(条, tearoff=0)
        视图.add_command(label="刷新局面", command=self.刷新)
        视图.add_command(label="清空战报", command=lambda: self._写战报("（战报已清空）", 清空=True))
        条.add_cascade(label="视图", menu=视图)

        帮助 = tk.Menu(条, tearoff=0)
        帮助.add_command(label="玩法速览", command=self._玩法速览)
        帮助.add_command(label="关于", command=self._关于)
        条.add_cascade(label="帮助", menu=帮助)
        self.config(menu=条)
        self.bind("<Control-n>", lambda 事件: self.新开局())

    # ── 布局 ──
    def _建布局(self):
        self.columnconfigure(0, weight=0)
        self.columnconfigure(1, weight=1)
        self.columnconfigure(2, weight=0)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(2, weight=0)

        # 顶部信息条（含 M4-C 阵营剧本一键切换下拉）
        顶 = ttk.Frame(self, padding=(12, 8, 12, 4))
        顶.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.顶部标签 = ttk.Label(顶, text="", style="标题.TLabel")
        self.顶部标签.pack(side="left")

        self.大事标签 = ttk.Label(顶, text="", style="次.TLabel")
        self.大事标签.pack(side="right")

        阵营栏 = ttk.Frame(顶)
        阵营栏.pack(side="right", padx=(0, 14))
        ttk.Label(阵营栏, text="阵营剧本：", style="次.TLabel").pack(side="left", padx=(0, 4))
        self._剧本选项映射 = {
            f"{项['历史切面']} · {项['玩家称谓']}·{项['剧本名称'].split('·')[-1].strip()}": 项["剧本标识"]
            for 项 in self.可用剧本们
        }
        self._剧本反向映射 = {v: k for k, v in self._剧本选项映射.items()}
        默认剧本显名 = self._剧本反向映射.get(self.当前剧本标识, next(iter(self._剧本选项映射.keys()), "208-09 · 蜀汉·蜀汉突围"))
        self.剧本选择变量 = tk.StringVar(value=默认剧本显名)
        self.剧本选择控件 = ttk.Combobox(
            阵营栏, textvariable=self.剧本选择变量,
            values=list(self._剧本选项映射.keys()),
            state="readonly", width=22,
        )
        self.剧本选择控件.pack(side="left")
        self.剧本选择控件.bind("<<ComboboxSelected>>", self._选择阵营剧本)

        # 左：局势
        左 = ttk.Frame(self, padding=(12, 0, 6, 8))
        左.grid(row=1, column=0, sticky="nsw")
        self._建局势面板(左)

        # 中：图形地图（主区） + 工具栏 + 数据表标签页（下移）
        中 = ttk.Frame(self, padding=(6, 0, 6, 8))
        中.grid(row=1, column=1, sticky="nsew")
        中.columnconfigure(0, weight=1)
        中.rowconfigure(1, weight=1)

        工具 = ttk.Frame(中)
        工具.grid(row=0, column=0, sticky="ew", pady=(0, 4))

        ttk.Label(工具, text="战区地图", style="标题.TLabel").pack(side="left")
        self.地图提示 = ttk.Label(工具, text="", style="次.TLabel")
        self.地图提示.pack(side="left", padx=(10, 0))

        # 单行清爽工具栏（依据 16 号规范 2-4 & M2-A：三切视图 + 关隘古道 + 可选官方底图 + 视图动作）
        主右 = ttk.Frame(工具)
        主右.pack(side="right")
        ttk.Label(主右, text="视图：", style="次.TLabel").pack(side="left", padx=(0, 2))
        self.视图模式变量 = tk.StringVar(value="行政州郡")
        self.视图模式控件 = ttk.Combobox(
            主右, textvariable=self.视图模式变量,
            values=("行政州郡", "势力控制", "考据视图"),
            state="readonly", width=9,
        )
        self.视图模式控件.pack(side="left", padx=(0, 8))
        self.视图模式控件.bind("<<ComboboxSelected>>", self._切换视图模式)
        self.关隘古道开关 = tk.BooleanVar(value=True)
        self.关隘古道控件 = ttk.Checkbutton(主右, text="关隘古道", variable=self.关隘古道开关,
                                        command=self._切换关隘古道)
        self.关隘古道控件.pack(side="left", padx=(0, 6))
        self.前沿战线开关 = tk.BooleanVar(value=True)
        self.前沿战线控件 = ttk.Checkbutton(主右, text="前沿战线", variable=self.前沿战线开关,
                                        command=self._切换前沿战线)
        self.前沿战线控件.pack(side="left", padx=(0, 6))
        self.地貌叠加开关 = tk.BooleanVar(value=True)
        self.地貌叠加控件 = ttk.Checkbutton(主右, text="山川地貌", variable=self.地貌叠加开关,
                                        command=self._切换山川地貌)
        self.地貌叠加控件.pack(side="left", padx=(0, 6))
        if self.共边数据 is None:
            self.视图模式控件.state(["disabled"])
            self.关隘古道控件.state(["disabled"])
            self.前沿战线控件.state(["disabled"])
            self.地貌叠加控件.state(["disabled"])
        elif not self.共边数据.含地貌叠加():
            self.地貌叠加开关.set(False)
            self.地貌叠加控件.state(["disabled"])
        self.底图开关 = tk.BooleanVar(value=False)
        ttk.Checkbutton(主右, text="官方底图", variable=self.底图开关,
                       command=self._切换底图).pack(side="left", padx=(0, 10))
        # 地图动作按「先粗后细、先 − 后 ＋」的自然顺序排列
        for 文字, 命令 in (("居中战场", lambda: self._地图动作("居中战场")),
                        ("适应全图", lambda: self._地图动作("适应全图")),
                        ("缩小 －", lambda: self._地图缩放(1 / 1.3)),
                        ("放大 ＋", lambda: self._地图缩放(1.3))):
            ttk.Button(主右, text=文字, width=9, command=命令).pack(side="left", padx=2)

        if self.地图数据 is None:
            框 = ttk.LabelFrame(中, text=" 战区地图 ", padding=10)
            框.grid(row=1, column=0, sticky="nsew")
            ttk.Label(框, text="地图不可用：\n" + "\n".join(self.地图错误)
                     + "\n\n（游戏其余功能不受影响；config/map.json 修复后重启即可）",
                     style="次.TLabel", justify="left").pack(anchor="w")
        else:
            self.图谱 = 地图.地图画布(中, self.地图数据, 城池回调=self.城池被点击,
                                共边数据=self.共边数据, 县域回调=self.县域被点击)
            self.图谱.grid(row=1, column=0, sticky="nsew")
            提示 = (self.图谱.共边状态()
                  if self.共边数据 is not None
                  else "十三州共边地图未载入：" + (self.共边问题[0] if self.共边问题 else "运行包缺失"))
            self.地图提示.configure(text=提示)

        self.书 = ttk.Notebook(中, height=176)
        self.书.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.将领表 = self._建表格(self.书, "将领", ("姓名", "位置", "任务", "子任务", "指令", "状态"),
                              (58, 58, 84, 54, 74, 54))
        self.书.add(self.将领表.master, text="  将领  ")
        self.魏城表 = self._建表格(self.书, "城池", ("城池", "归属", "守军", "粮草", "守将", "补给"),
                             (64, 52, 66, 54, 58, 76))
        self.书.add(self.魏城表.master, text="  曹魏城池  ")
        self.蜀城表 = self._建表格(self.书, "城池", ("城池", "兵力", "驻将"),
                             (72, 78, 180))
        self.书.add(self.蜀城表.master, text="  蜀汉城池  ")
        态势框 = ttk.Frame(self.书)
        态势框.rowconfigure(0, weight=1)
        态势框.columnconfigure(0, weight=1)
        self.态势文本 = tk.Text(态势框, wrap="none", font=资产.字体("等宽", 9),
                           bg=资产.颜色("日志底"), fg=资产.颜色("日志字"), insertbackground=资产.颜色("日志字"),
                           relief="flat", padx=10, pady=6, height=9)
        self.态势文本.grid(row=0, column=0, sticky="nsew")
        滚 = ttk.Scrollbar(态势框, orient="vertical", command=self.态势文本.yview)
        滚.grid(row=0, column=1, sticky="ns")
        self.态势文本.configure(yscrollcommand=滚.set, state="disabled")
        self.书.add(态势框, text="  战区态势图（文字版·调试用）  ")
        self._建地名志页()
        self._建行军补给页()
        self._建民生页()
        self._建经济页()
        self._建事件页()
        self._建政治页()
        self._建走势页()

        # 右：行动 + 存档位
        右 = ttk.Frame(self, padding=(6, 0, 12, 8))
        右.grid(row=1, column=2, sticky="nse")
        self._建行动面板(右)
        self._建存档面板(右)

        # 底：战报
        底 = ttk.LabelFrame(self, text=" 战报 ", padding=(8, 4, 8, 8))
        底.grid(row=2, column=0, columnspan=3, sticky="nsew", padx=12, pady=(0, 6))
        底.columnconfigure(0, weight=1)
        self.战报 = tk.Text(底, height=11, wrap="word", font=资产.字体("正文", 10),
                         bg=资产.颜色("面板底"), fg=资产.颜色("标签字"), relief="flat", padx=8, pady=6)
        self.战报.grid(row=0, column=0, sticky="nsew")
        战滚 = ttk.Scrollbar(底, orient="vertical", command=self.战报.yview)
        战滚.grid(row=0, column=1, sticky="ns")
        self.战报.configure(yscrollcommand=战滚.set, state="disabled")

        # 状态栏
        self.状态 = ttk.Label(self, text="就绪", style="次.TLabel", padding=(14, 0, 12, 8))
        self.状态.grid(row=3, column=0, columnspan=3, sticky="ew")

    def _建地名志页(self):
        """M1-B 县域完整地名志标签页：左侧展示沿革/地望/阻隔/史料，右侧展示相邻县并支持双击跳转。"""
        self.地名志页 = ttk.Frame(self.书, padding=(6, 4, 6, 4))
        self.地名志页.columnconfigure(0, weight=5)
        self.地名志页.columnconfigure(1, weight=4)
        self.地名志页.rowconfigure(1, weight=1)

        顶条 = ttk.Frame(self.地名志页)
        顶条.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self.地名志标题 = ttk.Label(顶条, text="点击地图上任意县域，查看完整地名志、相邻县与史料注记", style="提示.TLabel")
        self.地名志标题.pack(side="left")
        右侧钮 = ttk.Frame(顶条)
        右侧钮.pack(side="right")
        self.地名志攻略钮 = ttk.Button(右侧钮, text="偏师攻略此县", width=12,
                                 command=self._地名志攻略当前县, state="disabled")
        self.地名志攻略钮.pack(side="left", padx=(0, 4))
        self.地名志设起钮 = ttk.Button(右侧钮, text="设为行军起点", width=12,
                                 command=lambda: self._地名志设行军端点("起"), state="disabled")
        self.地名志设起钮.pack(side="left", padx=(0, 4))
        self.地名志设终钮 = ttk.Button(右侧钮, text="设为行军终点", width=12,
                                 command=lambda: self._地名志设行军端点("终"), state="disabled")
        self.地名志设终钮.pack(side="left", padx=(0, 4))
        self.地名志居中钮 = ttk.Button(右侧钮, text="地图居中该县", width=12,
                                 command=self._地名志居中当前县, state="disabled")
        self.地名志居中钮.pack(side="left", padx=(0, 4))
        self.地名志清除钮 = ttk.Button(右侧钮, text="清除选中", width=9,
                                 command=self._地名志清除选中, state="disabled")
        self.地名志清除钮.pack(side="left")

        左框 = ttk.Frame(self.地名志页)
        左框.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        左框.rowconfigure(0, weight=1)
        左框.columnconfigure(0, weight=1)
        self.地名志文本 = tk.Text(
            左框, wrap="word", font=资产.字体("正文", 资产.字号("小字", 9)),
            bg=资产.颜色("面板底"), fg=资产.颜色("主字"),
            relief="flat", padx=8, pady=4, height=7,
        )
        self.地名志文本.grid(row=0, column=0, sticky="nsew")
        左滚 = ttk.Scrollbar(左框, orient="vertical", command=self.地名志文本.yview)
        左滚.grid(row=0, column=1, sticky="ns")
        self.地名志文本.configure(yscrollcommand=左滚.set, state="disabled")

        右框 = ttk.Frame(self.地名志页)
        右框.grid(row=1, column=1, sticky="nsew")
        右框.rowconfigure(0, weight=1)
        右框.columnconfigure(0, weight=1)
        列 = ("邻县", "归属", "共边", "通行", "边质")
        宽 = (66, 86, 54, 72, 54)
        self.邻县表 = ttk.Treeview(右框, columns=列, show="headings", height=6)
        for 名, w in zip(列, 宽):
            self.邻县表.heading(名, text=名)
            self.邻县表.column(名, width=w, anchor="center")
        self.邻县表.tag_configure("偶", background=资产.颜色("行底斑马"))
        self.邻县表.grid(row=0, column=0, sticky="nsew")
        右滚 = ttk.Scrollbar(右框, orient="vertical", command=self.邻县表.yview)
        右滚.grid(row=0, column=1, sticky="ns")
        self.邻县表.configure(yscrollcommand=右滚.set)
        self.邻县表.bind("<Double-1>", self._邻县双击跳转)

        self.书.add(self.地名志页, text="  县域地名志  ")
        self._刷新地名志显示(None)

    def _刷新地名志显示(self, 详情):
        self.当前选中县 = 详情
        self.邻县行映射 = {}
        for 项 in self.邻县表.get_children():
            self.邻县表.delete(项)
        self.地名志文本.configure(state="normal")
        self.地名志文本.delete("1.0", "end")

        if not 详情:
            self.地名志标题.configure(text="点击地图上任意县域，查看完整地名志、相邻县与史料注记")
            self.地名志攻略钮.configure(state="disabled")
            self.地名志设起钮.configure(state="disabled")
            self.地名志设终钮.configure(state="disabled")
            self.地名志居中钮.configure(state="disabled")
            self.地名志清除钮.configure(state="disabled")
            self.地名志文本.insert(
                "end",
                "尚未选中县域。\n\n"
                "· 在战区地图上左键点击任意非城池县域，即可高亮该县并展开此处完整地名志；\n"
                "· 右侧邻县表列出全部共享边邻县（含共边长度、坡度与河谷走廊标记），双击任意邻县可直接跳转定位。",
            )
            self.地名志文本.configure(state="disabled")
            return

        繁体 = f"（繁：{详情['繁体']}）" if 详情.get("繁体") and 详情["繁体"] != 详情["县"] else ""
        标题 = f"{详情['县']}{繁体}　｜　{详情.get('郡', '—')} · {详情.get('州', '—')}　[{详情.get('切面', '208-09')} 切面]"
        self.地名志标题.configure(text=标题)
        当前局 = self.会话.局面() if getattr(self, "会话", None) is not None and self.会话.游戏 is not None else {}
        前沿ids = {项["entity_id"] for 项 in (当前局.get("前沿县列表") or [])}
        可攻此县 = (
            详情["entity_id"] in 前沿ids
            and not 当前局.get("本回合已攻前沿县")
            and not 当前局.get("结局")
            and not self.自动演示中
        )
        self.地名志攻略钮.configure(state=("normal" if 可攻此县 else "disabled"))
        self.地名志设起钮.configure(state="normal")
        self.地名志设终钮.configure(state="normal")
        self.地名志居中钮.configure(state="normal")
        self.地名志清除钮.configure(state="normal")

        坐标文 = (f"{详情['经度']:.2f}°E, {详情['纬度']:.2f}°N"
               if 详情.get("经度") is not None and 详情.get("纬度") is not None
               else "无独立治所锚点（山区推演走廊）")
        阻隔文 = ("、".join(详情["周边阻隔"]) + "（不可设县，须走古道关隘）"
               if 详情.get("周边阻隔") else "无紧邻宏观深山阻隔带")
        关隘文 = "、".join(详情["周边关隘"]) if 详情.get("周边关隘") else "无紧邻登记关隘/渡口"
        势力文 = 详情.get("势力") or "—"

        行们 = [
            f"【行政归属】{详情.get('县', '')}{繁体} · {详情.get('郡', '—')} · {详情.get('州', '—')}（{详情.get('切面', '208-09')} 切面）　｜　【当前控制】{势力文}",
            f"【证据等级】{详情.get('等级说明', 详情.get('等级', '?'))}",
            f"【古今地望】今地：{详情.get('今地', '—')}　｜　治所坐标：{坐标文}",
            f"【辖区规模】16km 核心原子 {详情.get('原子数', 0)} 个（估算面积约 {详情.get('约面积km2', 0):,} km²）",
            f"【自然阻隔】{阻隔文}",
            f"【关隘渡口】{关隘文}",
            "",
            "【史料与沿革注记】",
        ]
        史料 = 详情.get("史料") or []
        if 史料:
            主题译 = {"admin": "建置沿革", "location": "地望考证", "boundary": "疆界考据", "dissent": "异说留档"}
            等级译 = {
                "direct": "直接实证",
                "needs_date_check": "需复核当月沿革（连续性推定）",
                "inferred": "地理/文献推断",
            }
            for 序, 条 in enumerate(史料, 1):
                题 = 主题译.get(条.get("topic"), 条.get("topic") or "考据")
                级 = 等级译.get(条.get("grade"), 条.get("grade") or "")
                文 = (条.get("summary") or "").strip()
                行们.append(f"  {序}. [{题}" + (f" · {级}" if 级 else "") + f"] {文}")
        elif 详情.get("等级") == "D":
            行们.append("  · 本区块为深山合围产生的 D 级游戏占位走廊，暂无独立古县治锚点，待后续考据专题补强。")
        else:
            行们.append("  · 暂无逐条细目注记（遵循 208-09 连续性推定基线）。")

        self.地名志文本.insert("end", "\n".join(行们))
        self.地名志文本.configure(state="disabled")

        for 序, 邻 in enumerate(详情.get("邻县") or []):
            归属 = f"{邻['郡']}" if not 邻["跨州"] else f"{邻['州']}·{邻['郡']}"
            if not 邻["跨郡"]:
                归属 = f"同郡（{邻['郡']}）"
            通路 = f"{'河谷 ' if 邻['河谷走廊'] else ''}坡{邻['平均坡度']:.1f}°"
            边质 = "竞争推演" if 邻["竞争推演边"] else "共边"
            行号 = self.邻县表.insert(
                "", "end",
                values=(邻["县"], 归属, f"{邻['共边km']:.0f}km", 通路, 边质),
                tags=("偶",) if 序 % 2 == 1 else (),
            )
            self.邻县行映射[行号] = 邻["entity_id"]

    def 县域被点击(self, 详情, 切页=True):
        """用户在共边地图上点击某县时刷新地名志标签页并自动切过去（不弹阻塞弹窗）。"""
        self._刷新地名志显示(详情)
        if 详情 is not None:
            if 切页:
                self.书.select(self.地名志页)
            self._设状态(
                f"地名志：{详情['县']}（{详情.get('郡', '')}·{详情.get('州', '')}）"
                f" · 等级 {详情.get('等级', '?')} · 邻县 {len(详情.get('邻县') or [])} 个"
                f"（双击右侧邻县表可跳转）"
            )
        else:
            self._设状态("已清除县域选中")

    def _地名志居中当前县(self):
        if self.图谱 is not None and self.当前选中县:
            self.图谱.聚焦县(self.当前选中县["entity_id"])

    def _地名志清除选中(self):
        if self.图谱 is not None:
            self.图谱.设选中县(None)
        self.县域被点击(None, 切页=False)

    def _地名志攻略当前县(self):
        """M4-A1：从「县域地名志」直接对当前选中的曹魏前沿县发起偏师攻略（完全经引擎结算）。"""
        if not self.当前选中县 or self.自动演示中:
            return
        cid = self.当前选中县["entity_id"]
        预览 = self.会话.预览前沿县攻略(cid)
        if 预览 is None:
            self._设状态("该县当前并非可攻略的曹魏前沿县")
            return
        目标 = 预览["目标"]
        城注 = f"\n· 攻克后同时削弱「{目标['关联大城']}」守军与粮草！" if 目标.get("关联大城") else ""
        if not 预览["可克"]:
            messagebox.showinfo("偏师兵力不足", 预览["说明"])
            return
        确认 = messagebox.askyesno(
            f"偏师攻略「{目标['县名']}」",
            f"{预览['说明']}{城注}\n\n"
            f"· 每回合限实施 1 次偏师攻略（不占大事名额），攻克后实时拓展版图与补给线。\n"
            f"是否立即派 {预览['领将名']} 出征？",
        )
        if not 确认:
            return
        成功, 战报 = self.会话.执行前沿县攻略(cid, 预览["领将名"])
        self.刷新()
        self._设状态(战报 if 成功 else f"攻略未成：{战报}")

    def _邻县双击跳转(self, 事件=None):
        选中 = self.邻县表.selection()
        if not 选中 or self.图谱 is None:
            return
        目标id = self.邻县行映射.get(选中[0])
        if not 目标id:
            return
        详情 = self.图谱.聚焦县(目标id)
        if 详情 is not None:
            self.县域被点击(详情, 切页=True)

    def _建行军补给页(self):
        """M2-B 确定性行军路径、地形/季节耗时与己方补给线预览标签页。"""
        self.行军页 = ttk.Frame(self.书, padding=(6, 4, 6, 4))
        self.行军页.columnconfigure(0, weight=5)
        self.行军页.columnconfigure(1, weight=5)
        self.行军页.rowconfigure(1, weight=1)

        self._行军选项映射 = {}
        self.行军段行映射 = {}
        城市顺序 = ("汉中", "成都", "江陵", "阆中", "永安", "上庸", "襄阳", "樊城", "宛城", "洛阳")
        锚点表 = self.图谱.城市锚点 if self.图谱 is not None else {}
        选项名 = []
        for 城名 in 城市顺序:
            if 城名 in 锚点表:
                self._行军选项映射[城名] = 锚点表[城名]
                选项名.append(城名)

        顶条 = ttk.Frame(self.行军页)
        顶条.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        ttk.Label(顶条, text="起点：", style="次.TLabel").pack(side="left")
        self.行军起点变量 = tk.StringVar(value=选项名[0] if 选项名 else "")
        self.行军起点控件 = ttk.Combobox(
            顶条, textvariable=self.行军起点变量, values=选项名, state="readonly", width=11,
        )
        self.行军起点控件.pack(side="left", padx=(0, 8))
        ttk.Label(顶条, text="终点：", style="次.TLabel").pack(side="left")
        默认终 = "洛阳" if "洛阳" in 选项名 else (选项名[-1] if 选项名 else "")
        self.行军终点变量 = tk.StringVar(value=默认终)
        self.行军终点控件 = ttk.Combobox(
            顶条, textvariable=self.行军终点变量, values=选项名, state="readonly", width=11,
        )
        self.行军终点控件.pack(side="left", padx=(0, 8))
        self.行军推演钮 = ttk.Button(顶条, text="推演路线", width=10, command=lambda: self._执行行军推演(聚焦=True))
        self.行军推演钮.pack(side="left", padx=(0, 4))
        self.行军清除钮 = ttk.Button(顶条, text="清除路线", width=9, command=self._清除行军推演)
        self.行军清除钮.pack(side="left", padx=(0, 10))
        self.行军简报 = ttk.Label(顶条, text="可在下拉选城，或在「县域地名志」任选两县推演", style="次.TLabel")
        self.行军简报.pack(side="left")
        if self.共边数据 is None or not 选项名:
            self.行军起点控件.state(["disabled"])
            self.行军终点控件.state(["disabled"])
            self.行军推演钮.state(["disabled"])
            self.行军清除钮.state(["disabled"])

        左框 = ttk.Frame(self.行军页)
        左框.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        左框.rowconfigure(0, weight=1)
        左框.columnconfigure(0, weight=1)
        self.行军摘要文本 = tk.Text(
            左框, wrap="word", font=资产.字体("正文", 资产.字号("小字", 9)),
            bg=资产.颜色("面板底"), fg=资产.颜色("主字"),
            relief="flat", padx=8, pady=4, height=7,
        )
        self.行军摘要文本.grid(row=0, column=0, sticky="nsew")
        左滚 = ttk.Scrollbar(左框, orient="vertical", command=self.行军摘要文本.yview)
        左滚.grid(row=0, column=1, sticky="ns")
        self.行军摘要文本.configure(yscrollcommand=左滚.set, state="disabled")

        右框 = ttk.Frame(self.行军页)
        右框.grid(row=1, column=1, sticky="nsew")
        右框.rowconfigure(0, weight=1)
        右框.columnconfigure(0, weight=1)
        列 = ("段", "路段", "里程", "地形", "天数", "归属")
        宽 = (32, 102, 52, 68, 44, 52)
        self.行军段表 = ttk.Treeview(右框, columns=列, show="headings", height=6)
        for 名, w in zip(列, 宽):
            self.行军段表.heading(名, text=名)
            self.行军段表.column(名, width=w, anchor="center")
        self.行军段表.tag_configure("偶", background=资产.颜色("行底斑马"))
        self.行军段表.grid(row=0, column=0, sticky="nsew")
        右滚 = ttk.Scrollbar(右框, orient="vertical", command=self.行军段表.yview)
        右滚.grid(row=0, column=1, sticky="ns")
        self.行军段表.configure(yscrollcommand=右滚.set)
        self.行军段表.bind("<Double-1>", self._行军段双击定位)

        self.书.add(self.行军页, text="  行军与补给  ")
        self._刷新行军显示(None)

    def _建民生页(self):
        """M4-B 治国与民生标签页：展示各治区人口/农桑/归顺度/太守/税粮，支持任命太守与颁布政令。"""
        self.民生页 = ttk.Frame(self.书, padding=(6, 4, 6, 4))
        self.民生页.columnconfigure(0, weight=1)
        self.民生页.rowconfigure(1, weight=1)

        顶条 = ttk.Frame(self.民生页)
        顶条.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.民生概览标签 = ttk.Label(顶条, text="治国与民生：就绪", style="次.TLabel")
        self.民生概览标签.pack(side="left")

        操作区 = ttk.Frame(顶条)
        操作区.pack(side="right")
        ttk.Label(操作区, text="太守：", style="次.TLabel").pack(side="left")
        self.太守人选变量 = tk.StringVar(value="")
        self.太守人选控件 = ttk.Combobox(
            操作区, textvariable=self.太守人选变量, values=(), state="readonly", width=9,
        )
        self.太守人选控件.pack(side="left", padx=(0, 4))
        self.任命太守钮 = ttk.Button(操作区, text="任命太守", width=9, command=self._点击任命太守)
        self.任命太守钮.pack(side="left", padx=(0, 8))
        self.兴农钮 = ttk.Button(操作区, text="兴修农桑", width=9, command=lambda: self._点击颁布政令("兴修农桑"))
        self.兴农钮.pack(side="left", padx=(0, 4))
        self.安抚钮 = ttk.Button(操作区, text="安抚归顺", width=9, command=lambda: self._点击颁布政令("安抚归顺"))
        self.安抚钮.pack(side="left", padx=(0, 4))
        self.减税钮 = ttk.Button(操作区, text="轻徭薄赋", width=9, command=lambda: self._点击颁布政令("轻徭薄赋"))
        self.减税钮.pack(side="left")

        表框 = ttk.Frame(self.民生页)
        表框.grid(row=1, column=0, sticky="nsew")
        表框.rowconfigure(0, weight=1)
        表框.columnconfigure(0, weight=1)
        列 = ("治区", "类型", "人口", "农桑", "归顺度", "太守", "每回合税粮")
        宽 = (76, 68, 76, 52, 58, 66, 78)
        self.民生表 = ttk.Treeview(表框, columns=列, show="headings", height=6)
        for 名, w in zip(列, 宽):
            self.民生表.heading(名, text=名)
            self.民生表.column(名, width=w, anchor="center")
        self.民生表.tag_configure("偶", background=资产.颜色("行底斑马"))
        self.民生表.grid(row=0, column=0, sticky="nsew")
        滚 = ttk.Scrollbar(表框, orient="vertical", command=self.民生表.yview)
        滚.grid(row=0, column=1, sticky="ns")
        self.民生表.configure(yscrollcommand=滚.set)

        self.书.add(self.民生页, text="  治国与民生  ")

    def _当前选中治区名(self):
        选中 = self.民生表.selection()
        if 选中:
            值 = self.民生表.item(选中[0], "values")
            if 值:
                return str(值[0])
        全部 = self.民生表.get_children()
        if 全部:
            值 = self.民生表.item(全部[0], "values")
            if 值:
                return str(值[0])
        return None

    def _点击任命太守(self):
        if self.自动演示中:
            return
        治区名 = self._当前选中治区名()
        if not 治区名:
            self._设状态("请先在治国与民生表中选择一处治区")
            return
        人选 = self.太守人选变量.get()
        将领名 = None if (not 人选 or 人选 == "（免任）") else 人选
        成功, 说明 = self.会话.任命太守(治区名, 将领名)
        self.刷新()
        self._设状态(说明)

    def _点击颁布政令(self, 政令名):
        if self.自动演示中:
            return
        治区名 = self._当前选中治区名() if 政令名 != "轻徭薄赋" else None
        成功, 说明 = self.会话.颁布政令(政令名, 治区名)
        self.刷新()
        self._设状态(说明 if 成功 else f"施政未成：{说明}")

    def _刷新民生页(self, 局面):
        民生 = 局面.get("民生") or {}
        列表 = 民生.get("治区列表") or []
        原选 = self._当前选中治区名()
        for 项 in self.民生表.get_children():
            self.民生表.delete(项)
        新选行 = None
        for 序, 条 in enumerate(列表):
            行号 = self.民生表.insert(
                "", "end",
                values=(
                    条["名称"], 条["类型"], f"{条['人口']:,}",
                    str(条["农桑"]), f"{条['归顺度']}%", 条["太守"],
                    (f"+{条['每回合税粮']} 粮" if 条["每回合税粮"] > 0 else "—"),
                ),
                tags=("偶",) if 序 % 2 == 1 else (),
            )
            if 条["名称"] == 原选:
                新选行 = 行号
        if 新选行 is not None:
            self.民生表.selection_set(新选行)
        elif self.民生表.get_children():
            self.民生表.selection_set(self.民生表.get_children()[0])

        已施政 = bool(民生.get("本回合已施政"))
        self.民生概览标签.configure(
            text=(
                f"治区 {len(列表)} 处 · 总人口 {民生.get('总人口', 0):,} · "
                f"均农桑 {民生.get('平均农桑', 0):.1f} · 均归顺 {民生.get('平均归顺', 0):.1f}% · "
                f"施政：{'已颁布' if 已施政 else '可用'}"
            )
        )
        可用将 = [将["姓名"] for 将 in (局面.get("将领们") or []) if 将.get("状态") == "正常"]
        候选 = 可用将 + ["（免任）"]
        self.太守人选控件.configure(values=候选)
        if self.太守人选变量.get() not in 候选 and 候选:
            self.太守人选变量.set(候选[0])

        可操作 = (not 局面.get("结局")) and (not self.自动演示中)
        self.任命太守钮.configure(state=("normal" if 可操作 and bool(列表) else "disabled"))
        政令态 = "normal" if (可操作 and not 已施政 and bool(列表)) else "disabled"
        for 钮 in (self.兴农钮, self.安抚钮, self.减税钮):
            钮.configure(state=政令态)

    def _建经济页(self):
        """M6-B 府库钱帛、商贸军工与三国特色兵种标签页（零写死配色/字号，规则全交引擎）。"""
        self.经济页 = ttk.Frame(self.书, padding=(6, 4, 6, 4))
        self.经济页.columnconfigure(0, weight=1)
        self.经济页.rowconfigure(2, weight=1)

        顶条 = ttk.Frame(self.经济页)
        顶条.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.经济概览签 = ttk.Label(顶条, text="府库与兵种：就绪", style="次.TLabel")
        self.经济概览签.pack(side="left")

        操作区 = ttk.Frame(顶条)
        操作区.pack(side="right")
        self.籴粮钮 = ttk.Button(操作区, text="籴粮济军", width=10, command=self._点击籴粮)
        self.籴粮钮.pack(side="left", padx=(0, 4))
        self.粜粮钮 = ttk.Button(操作区, text="粜粮充库", width=10, command=self._点击粜粮)
        self.粜粮钮.pack(side="left", padx=(0, 4))
        self.铸甲钮 = ttk.Button(操作区, text="铸造甲械", width=10, command=self._点击铸甲)
        self.铸甲钮.pack(side="left", padx=(0, 4))
        self.编军钮 = ttk.Button(操作区, text="编练特军", width=10, command=self._点击编练特军)
        self.编军钮.pack(side="left")

        档案签框 = ttk.Frame(self.经济页)
        档案签框.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        self.特军档案签 = ttk.Label(档案签框, text="阵营特色兵种：—", style="提示.TLabel")
        self.特军档案签.pack(side="left")

        表框 = ttk.Frame(self.经济页)
        表框.grid(row=2, column=0, sticky="nsew")
        表框.rowconfigure(0, weight=1)
        表框.columnconfigure(0, weight=1)
        列 = ("敌方大城", "归属", "地形", "特军克制", "战力倍率", "强攻减损", "生效军工明细")
        宽 = (74, 54, 76, 68, 66, 64, 180)
        self.经济克制表 = ttk.Treeview(表框, columns=列, show="headings", height=5)
        for 名, w in zip(列, 宽):
            self.经济克制表.heading(名, text=名)
            self.经济克制表.column(名, width=w, anchor=("w" if 名 == "生效军工明细" else "center"),
                               stretch=(名 == "生效军工明细"))
        self.经济克制表.tag_configure("偶", background=资产.颜色("行底斑马"))
        self.经济克制表.grid(row=0, column=0, sticky="nsew")
        滚 = ttk.Scrollbar(表框, orient="vertical", command=self.经济克制表.yview)
        滚.grid(row=0, column=1, sticky="ns")
        self.经济克制表.configure(yscrollcommand=滚.set)

        self.书.add(self.经济页, text="  府库与兵种  ")

    def _点击籴粮(self):
        if self.自动演示中:
            return
        成功, 说明 = self.会话.执行籴粮()
        self.刷新()
        self._设状态(说明 if 成功 else f"籴粮未成：{说明}")

    def _点击粜粮(self):
        if self.自动演示中:
            return
        成功, 说明 = self.会话.执行粜粮()
        self.刷新()
        self._设状态(说明 if 成功 else f"粜粮未成：{说明}")

    def _点击铸甲(self):
        if self.自动演示中:
            return
        成功, 说明 = self.会话.铸造甲械()
        self.刷新()
        self._设状态(说明 if 成功 else f"铸甲未成：{说明}")

    def _点击编练特军(self):
        if self.自动演示中:
            return
        成功, 说明 = self.会话.编练特军()
        self.刷新()
        self._设状态(说明 if 成功 else f"编练未成：{说明}")

    def _刷新经济页(self, 局面):
        经 = 局面.get("经济") or {}
        已行 = bool(经.get("本回合已行商"))
        钱 = int(经.get("钱帛", 0))
        上税 = int(经.get("上回商税", 0))
        甲级 = int(经.get("甲械等级", 0))
        甲名 = 经.get("甲械名称", "常规武备")
        甲增 = int(经.get("甲械加成百分比", 0))
        特名 = 经.get("特军名称", "—")
        特营 = int(经.get("特军营数", 0))
        特限 = int(经.get("特军上限营数", 3))

        self.经济概览签.configure(
            text=(
                f"府库 {钱:,} 贯（上回商税 +{上税}） · 甲械 Lv.{甲级} {甲名}(+{甲增}%) · "
                f"{特名} {特营}/{特限}营 · 商贸军务：{'已行' if 已行 else '可用'}"
            )
        )
        下甲 = 经.get("下级甲械名称", "已满级")
        下费 = int(经.get("下级甲械费用", 0))
        甲提示 = f"下级「{下甲}」需 {下费} 贯" if 下费 > 0 else "甲械已满级"
        self.特军档案签.configure(
            text=(
                f"【{特名}】{经.get('特军定位', '')}（专克{经.get('特军优势地形', '')}；"
                f"编练需 {经.get('编练特军费用', 120)} 贯 + {经.get('编练特军耗粮', 10)} 粮）｜ {甲提示}"
            )
        )
        self.籴粮钮.configure(text=f"籴粮(+{经.get('籴粮得粮', 25)}粮)")
        self.粜粮钮.configure(text=f"粜粮(+{经.get('粜粮得钱', 70)}贯)")
        self.铸甲钮.configure(text=(f"铸甲({下费}贯)" if 下费 > 0 else "甲械满级"))
        self.编军钮.configure(text=(f"编{特名}" if 特营 < 特限 else f"{特名}满编"))

        for 项 in self.经济克制表.get_children():
            self.经济克制表.delete(项)
        for 序, 条 in enumerate(经.get("大城克制表") or []):
            self.经济克制表.insert(
                "", "end",
                values=(
                    条["城池"], 条["归属"], 条["地形"], 条["特军克制"],
                    f"×{条['战力倍率']:.2f}",
                    (f"-{条['强攻减损']}%" if 条["强攻减损"] > 0 else "—"),
                    条["说明"],
                ),
                tags=("偶",) if 序 % 2 == 1 else (),
            )

        可操作 = (not 局面.get("结局")) and (not self.自动演示中) and (not 已行)
        self.籴粮钮.configure(state=("normal" if 可操作 else "disabled"))
        self.粜粮钮.configure(state=("normal" if 可操作 else "disabled"))
        self.铸甲钮.configure(state=("normal" if (可操作 and 下费 > 0) else "disabled"))
        self.编军钮.configure(state=("normal" if (可操作 and 特营 < 特限) else "disabled"))

    def _建事件页(self):
        """M5-A：历史事件链、民生抉择与《本局编年史》标签页。"""
        self.事件页 = ttk.Frame(self.书, padding=(6, 4, 6, 4))
        self.事件页.columnconfigure(0, weight=5)
        self.事件页.columnconfigure(1, weight=5)
        self.事件页.rowconfigure(1, weight=1)

        左顶 = ttk.Frame(self.事件页)
        左顶.grid(row=0, column=0, sticky="ew", padx=(0, 6), pady=(0, 3))
        self.奏议标题签 = ttk.Label(左顶, text="待决奏议：当前无待决事项", style="提示.TLabel")
        self.奏议标题签.pack(side="left")
        self.奏议选择变量 = tk.StringVar(value="")
        self._待决事件映射 = {}
        self.奏议选择控件 = ttk.Combobox(
            左顶, textvariable=self.奏议选择变量, values=[], state="readonly", width=18,
        )
        self.奏议选择控件.pack(side="right")
        self.奏议选择控件.bind("<<ComboboxSelected>>", self._切换当前奏议)

        左身 = ttk.Frame(self.事件页)
        左身.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        左身.columnconfigure(0, weight=1)
        左身.rowconfigure(0, weight=1)
        self.奏议正文 = tk.Text(
            左身, wrap="word", font=资产.字体("正文", 资产.字号("小字", 9)),
            bg=资产.颜色("面板底"), fg=资产.颜色("主字"),
            relief="flat", padx=8, pady=4, height=4,
        )
        self.奏议正文.grid(row=0, column=0, sticky="nsew")
        self.奏议正文.configure(state="disabled")
        self.奏议选项框 = ttk.Frame(左身)
        self.奏议选项框.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        右顶 = ttk.Frame(self.事件页)
        右顶.grid(row=0, column=1, sticky="ew", pady=(0, 3))
        ttk.Label(右顶, text="《本局编年史》", style="提示.TLabel").pack(side="left")
        self.编年计数签 = ttk.Label(右顶, text="共 0 记", style="次.TLabel")
        self.编年计数签.pack(side="right")

        右身 = ttk.Frame(self.事件页)
        右身.grid(row=1, column=1, sticky="nsew")
        右身.columnconfigure(0, weight=1)
        右身.rowconfigure(0, weight=1)
        列 = ("日期", "类别", "纪事")
        宽 = (88, 62, 260)
        self.编年表 = ttk.Treeview(右身, columns=列, show="headings", height=6)
        for 名, w in zip(列, 宽):
            self.编年表.heading(名, text=名)
            self.编年表.column(名, width=w, anchor=("w" if 名 == "纪事" else "center"), stretch=(名 == "纪事"))
        self.编年表.tag_configure("偶", background=资产.颜色("行底斑马"))
        self.编年表.grid(row=0, column=0, sticky="nsew")
        滚 = ttk.Scrollbar(右身, orient="vertical", command=self.编年表.yview)
        滚.grid(row=0, column=1, sticky="ns")
        self.编年表.configure(yscrollcommand=滚.set)

        self.书.add(self.事件页, text="  编年与奏议  ")

    def _切换当前奏议(self, 事件=None):
        局面 = self.会话.局面()
        if 局面:
            self._渲染当前奏议(局面)

    def _点击裁决奏议(self, 事件id, 选项键):
        if self.自动演示中:
            return
        成功, 说明 = self.会话.裁决事件(事件id, 选项键)
        self.刷新()
        self._设状态(说明 if 成功 else f"裁决未成：{说明}")

    def _渲染当前奏议(self, 局面):
        for 子 in self.奏议选项框.winfo_children():
            子.destroy()
        显名 = self.奏议选择变量.get()
        当前 = self._待决事件映射.get(显名)
        self.奏议正文.configure(state="normal")
        self.奏议正文.delete("1.0", "end")
        if 当前 is None:
            self.奏议标题签.configure(text="待决奏议：当前无待决事项")
            self.奏议正文.insert("end", "当前暂无待决奏议。推进回合、季节更替或攻克新附郡县时，将自动呈报新的历史节点与民生奏议。")
            self.奏议正文.configure(state="disabled")
            return
        self.奏议标题签.configure(text=f"【{当前.get('类别', '奏议')}】{当前['标题']}")
        self.奏议正文.insert("end", 当前.get("正文", ""))
        self.奏议正文.configure(state="disabled")
        可操作 = (not 局面.get("结局")) and (not self.自动演示中)
        for 项 in 当前.get("选项") or []:
            键 = 项["键"]
            按钮文 = f"{键}. {项['标题']}  [{项.get('说明', '')}]"
            钮 = ttk.Button(
                self.奏议选项框,
                text=按钮文,
                command=lambda eid=当前["事件id"], k=键: self._点击裁决奏议(eid, k),
                state=("normal" if 可操作 else "disabled"),
            )
            钮.pack(fill="x", pady=1)

    def _刷新事件页(self, 局面):
        事件包 = 局面.get("事件") or {}
        待决表 = 事件包.get("待决列表") or []
        编年史 = 事件包.get("编年史") or []
        待决数 = len(待决表)
        self.书.tab(self.事件页, text=(f"  编年与奏议({待决数})  " if 待决数 > 0 else "  编年与奏议  "))

        原选 = self.奏议选择变量.get()
        self._待决事件映射 = {f"[{e.get('类别', '奏议')}] {e['标题']}": e for e in 待决表}
        名列表 = list(self._待决事件映射.keys())
        self.奏议选择控件.configure(values=名列表)
        if 原选 in self._待决事件映射:
            self.奏议选择变量.set(原选)
        elif 名列表:
            self.奏议选择变量.set(名列表[0])
        else:
            self.奏议选择变量.set("")
        self._渲染当前奏议(局面)

        for 项 in self.编年表.get_children():
            self.编年表.delete(项)
        for 序, 条 in enumerate(reversed(编年史)):
            文本 = f"{条.get('标题', '')}：{条.get('内容', '')}"
            self.编年表.insert(
                "", "end",
                values=(条.get("日期", ""), 条.get("类别", ""), 文本),
                tags=("偶",) if 序 % 2 == 1 else (),
            )
        self.编年计数签.configure(text=f"共 {len(编年史)} 记 · 待决 {待决数}")

    def _建政治页(self):
        """M5-C：人物功勋成长、论功晋爵与三派政治集团朝议标签页。"""
        self.政治页 = ttk.Frame(self.书, padding=(6, 4, 6, 4))
        self.政治页.columnconfigure(0, weight=1)
        self.政治页.rowconfigure(1, weight=1)

        顶条 = ttk.Frame(self.政治页)
        顶条.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.政治概览签 = ttk.Label(顶条, text="朝议态势：—", style="次.TLabel")
        self.政治概览签.pack(side="left")

        右栏 = ttk.Frame(顶条)
        右栏.pack(side="right")
        self.晋统钮 = ttk.Button(右栏, text="晋爵·统御+1(-6粮)", width=15, command=lambda: self._点击晋爵("统御"))
        self.晋统钮.pack(side="left", padx=(0, 4))
        self.晋内钮 = ttk.Button(右栏, text="晋爵·内政+1(-6粮)", width=15, command=lambda: self._点击晋爵("内政"))
        self.晋内钮.pack(side="left", padx=(0, 8))
        self.朝议钮 = ttk.Button(右栏, text="朝议调和(-8粮)", width=13, command=self._点击朝议调和)
        self.朝议钮.pack(side="left")

        表框 = ttk.Frame(self.政治页)
        表框.grid(row=1, column=0, sticky="nsew")
        表框.rowconfigure(0, weight=1)
        表框.columnconfigure(0, weight=1)
        列 = ("将领", "派系", "品阶", "累计功勋", "可用功勋", "统御", "内政", "状态")
        宽 = (66, 78, 72, 64, 72, 46, 46, 56)
        self.政治表 = ttk.Treeview(表框, columns=列, show="headings", height=6)
        for 名, w in zip(列, 宽):
            self.政治表.heading(名, text=名)
            self.政治表.column(名, width=w, anchor="center")
        self.政治表.tag_configure("偶", background=资产.颜色("行底斑马"))
        self.政治表.grid(row=0, column=0, sticky="nsew")
        滚 = ttk.Scrollbar(表框, orient="vertical", command=self.政治表.yview)
        滚.grid(row=0, column=1, sticky="ns")
        self.政治表.configure(yscrollcommand=滚.set)

        self.书.add(self.政治页, text="  朝议与人物  ")

    def _当前选中人物名(self):
        选中 = self.政治表.selection()
        if 选中:
            值 = self.政治表.item(选中[0], "values")
            if 值:
                return str(值[0])
        全部 = self.政治表.get_children()
        if 全部:
            值 = self.政治表.item(全部[0], "values")
            if 值:
                return str(值[0])
        return None

    def _点击晋爵(self, 属性名):
        if self.自动演示中:
            return
        姓名 = self._当前选中人物名()
        if not 姓名:
            self._设状态("请先在朝议与人物表中选择一位将领")
            return
        成功, 说明 = self.会话.晋爵将领(姓名, 属性名)
        self.刷新()
        self._设状态(说明 if 成功 else f"晋爵未成：{说明}")

    def _点击朝议调和(self):
        if self.自动演示中:
            return
        成功, 说明 = self.会话.朝议调和()
        self.刷新()
        self._设状态(说明 if 成功 else f"朝议未成：{说明}")

    def _刷新政治页(self, 局面):
        政治 = 局面.get("政治") or {}
        向心 = 政治.get("派系向心") or {}
        派系串 = " ｜ ".join(f"{k}:{v}" for k, v in 向心.items())
        态势 = 政治.get("朝议态势", "—")
        已议 = bool(政治.get("本回合已朝议"))
        self.政治概览签.configure(
            text=f"朝议【{态势}】 {派系串} · 调和：{'已行' if 已议 else '可用'}"
        )

        原选 = self._当前选中人物名()
        for 项 in self.政治表.get_children():
            self.政治表.delete(项)
        新选行 = None
        人物们 = 政治.get("人物列表") or []
        for 序, 条 in enumerate(人物们):
            余功文 = f"{条['可用功勋']}{'(可晋)' if 条['可晋爵'] else ''}"
            行号 = self.政治表.insert(
                "", "end",
                values=(
                    条["姓名"], 条["派系"], 条["品阶"], str(条["功勋"]),
                    余功文, str(条["统御"]), str(条["内政"]), 条["状态"],
                ),
                tags=("偶",) if 序 % 2 == 1 else (),
            )
            if 条["姓名"] == 原选:
                新选行 = 行号
        if 新选行 is not None:
            self.政治表.selection_set(新选行)
        elif self.政治表.get_children():
            self.政治表.selection_set(self.政治表.get_children()[0])

        可操作 = (not 局面.get("结局")) and (not self.自动演示中)
        self.朝议钮.configure(state=("normal" if (可操作 and not 已议) else "disabled"))
        有可晋 = any(x.get("可晋爵") for x in 人物们)
        晋态 = "normal" if (可操作 and 有可晋) else "disabled"
        self.晋统钮.configure(state=晋态)
        self.晋内钮.configure(state=晋态)

    def _建走势页(self):
        """M5-B：纯 Tk Canvas 国势走势折线图标签页（零第三方依赖、零写死配色）。"""
        self.走势页 = ttk.Frame(self.书, padding=(6, 4, 6, 4))
        self.走势页.columnconfigure(0, weight=1)
        self.走势页.rowconfigure(1, weight=1)

        顶条 = ttk.Frame(self.走势页)
        顶条.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.走势概览签 = ttk.Label(顶条, text="国势走势：—", style="次.TLabel")
        self.走势概览签.pack(side="left")

        右切 = ttk.Frame(顶条)
        右切.pack(side="right")
        ttk.Label(右切, text="指标：", style="次.TLabel").pack(side="left", padx=(0, 4))
        self.走势模式变量 = tk.StringVar(value="军力与粮草")
        self.走势模式控件 = ttk.Combobox(
            右切, textvariable=self.走势模式变量,
            values=("军力与粮草", "人口与控县", "民心与城池"),
            state="readonly", width=11,
        )
        self.走势模式控件.pack(side="left")
        self.走势模式控件.bind("<<ComboboxSelected>>", lambda e: self._重绘走势图())

        self.走势画布 = tk.Canvas(
            self.走势页, height=120, background=配色["面"], highlightthickness=1,
            highlightbackground=配色["边"],
        )
        self.走势画布.grid(row=1, column=0, sticky="nsew")
        self._最新走势序列 = []
        self.走势画布.bind("<Configure>", lambda e: self._重绘走势图())
        self.书.add(self.走势页, text="  国势走势  ")

    def _刷新走势页(self, 局面):
        序列 = 局面.get("国势历史") or []
        self._最新走势序列 = list(序列)
        if 序列:
            末 = 序列[-1]
            self.走势概览签.configure(
                text=(
                    f"第 {末['回合']} 回合（{末['日期']}） · 兵力 {末['兵力']:,} · "
                    f"粮草 {末['粮草']:,} · 人口 {末['总人口']:,} · 控县 {末['控制县数']} / 控城 {末['控制城池']}"
                )
            )
        else:
            self.走势概览签.configure(text="国势走势：尚无记录")
        self._重绘走势图()

    def _重绘走势图(self):
        画 = getattr(self, "走势画布", None)
        if 画 is None:
            return
        画.delete("all")
        宽 = max(画.winfo_width(), 360)
        高 = max(画.winfo_height(), 110)
        序列 = self._最新走势序列 or []
        if not 序列:
            画.create_text(宽 / 2, 高 / 2, text="尚无国势记录", fill=配色["次字"], font=资产.字体("正文", 9))
            return

        模式 = self.走势模式变量.get()
        模式配置 = {
            "军力与粮草": (("兵力", "兵力", 资产.颜色("蜀汉")), ("粮草", "粮草", 资产.地图颜色("行军线"))),
            "人口与控县": (("总人口", "总人口", 资产.颜色("东吴")), ("控制县数", "控制县数", 资产.颜色("强调"))),
            "民心与城池": (("民心", "民心", 资产.颜色("成功")), ("控制城池", "控制城池", 资产.颜色("曹魏"))),
        }
        系列组 = 模式配置.get(模式, 模式配置["军力与粮草"])

        左, 右, 上, 下 = 46, 22, 22, 24
        图宽 = max(40, 宽 - 左 - 右)
        图高 = max(40, 高 - 上 - 下)

        # 网格与边框
        for i in range(4):
            y = 上 + 图高 * i / 3.0
            画.create_line(左, y, 左 + 图宽, y, fill=配色["边"], dash=(2, 4), tags="走势网格")
        画.create_line(左, 上, 左, 上 + 图高, fill=配色["次字"], width=1, tags="走势轴")
        画.create_line(左, 上 + 图高, 左 + 图宽, 上 + 图高, fill=配色["次字"], width=1, tags="走势轴")

        n = len(序列)
        xs = [左 + (图宽 * 0.5 if n == 1 else 图宽 * i / max(1, n - 1)) for i in range(n)]
        for i, 条 in enumerate(序列):
            if n <= 8 or i in (0, n - 1) or i % max(1, n // 6) == 0:
                画.create_text(xs[i], 上 + 图高 + 11, text=f"T{条['回合']}",
                              fill=配色["次字"], font=资产.字体("正文", 8), tags="走势轴")

        图例x = 左 + 6
        for 序, (字段, 名称, 颜色) in enumerate(系列组):
            值们 = [float(条.get(字段, 0)) for 条 in 序列]
            vmin = min(值们)
            vmax = max(值们)
            跨度 = vmax - vmin
            if 跨度 <= 1e-9:
                ys = [上 + 图高 * (0.38 if 序 == 0 else 0.62) for _ in 值们]
            else:
                ys = [上 + 图高 * (0.90 - 0.80 * (v - vmin) / 跨度) for v in 值们]

            坐标平 = []
            for x, y in zip(xs, ys):
                坐标平.extend([x, y])
            if len(坐标平) >= 4:
                画.create_line(*坐标平, fill=颜色, width=2.0, tags=("走势折线", f"走势_{字段}"))
            for x, y in zip(xs, ys):
                画.create_oval(x - 3, y - 3, x + 3, y + 3, fill=颜色, outline=配色["面"], width=1,
                              tags=("走势点", f"走势_{字段}"))

            末值 = int(round(值们[-1]))
            画.create_rectangle(图例x, 5, 图例x + 10, 13, fill=颜色, outline="", tags="走势图例")
            图例文 = f"{名称}: {末值:,}（{int(round(vmin)):,}~{int(round(vmax)):,}）"
            画.create_text(图例x + 14, 9, text=图例文, anchor="w", fill=配色["主字"],
                          font=资产.字体("正文", 8), tags="走势图例")
            图例x += 14 + len(图例文) * 7 + 16

    def _登记行军县选项(self, 详情):
        标签 = f"{详情['县']}（{详情.get('郡', '')}）"
        self._行军选项映射[标签] = 详情["entity_id"]
        现值 = list(self.行军起点控件["values"])
        if 标签 not in 现值:
            现值.append(标签)
            self.行军起点控件.configure(values=现值)
            self.行军终点控件.configure(values=现值)
        return 标签

    def _地名志设行军端点(self, 端):
        if not self.当前选中县 or self.图谱 is None:
            return
        标签 = self._登记行军县选项(self.当前选中县)
        if 端 == "起":
            self.行军起点变量.set(标签)
        else:
            self.行军终点变量.set(标签)
        self.书.select(self.行军页)
        self._执行行军推演(聚焦=True)

    def _执行行军推演(self, 聚焦=True):
        if self.图谱 is None or self.共边数据 is None:
            return
        起名 = self.行军起点变量.get()
        终名 = self.行军终点变量.get()
        起id = self._行军选项映射.get(起名)
        终id = self._行军选项映射.get(终名)
        if not 起id or not 终id:
            self._设状态("请先选择有效的行军起点与终点")
            return
        规划 = self.图谱.设行军规划(起id, 终id, 起点名=起名, 终点名=终名, 聚焦=聚焦)
        self._刷新行军显示(规划)
        if 规划 and 规划.get("可达"):
            补 = 规划.get("补给状态") or {}
            self._设状态(
                f"行军推演：{起名} → {终名} · {规划['总里程km']:.0f} km / 约 {规划['预计天数']:.1f} 天"
                f"（{规划['季节']}） · 补给线：{补.get('状态', '—')}"
            )
        elif 规划:
            self._设状态(规划.get("原因", "目标不可达"))

    def _清除行军推演(self):
        if self.图谱 is not None:
            self.图谱.清除行军规划()
        self._刷新行军显示(None)
        self._设状态("已清除地图行军与补给线预览")

    def _行军段双击定位(self, 事件=None):
        选中 = self.行军段表.selection()
        if not 选中 or self.图谱 is None:
            return
        目标id = self.行军段行映射.get(选中[0])
        if not 目标id:
            return
        详 = self.图谱.聚焦县(目标id)
        if 详 is not None:
            self._刷新地名志显示(详)

    def _刷新行军显示(self, 规划):
        self.行军段行映射 = {}
        for 项 in self.行军段表.get_children():
            self.行军段表.delete(项)
        self.行军摘要文本.configure(state="normal")
        self.行军摘要文本.delete("1.0", "end")

        if not 规划:
            self.行军简报.configure(text="可在下拉选城，或在「县域地名志」任选两县推演")
            self.行军摘要文本.insert(
                "end",
                "尚未开启行军路线推演。\n\n"
                "· 选择任意两城（或在地图点选县域后点「设为行军起点/终点」），再点「推演路线」；\n"
                "· 基于 graph_logistics.json 纯标准库确定性 Dijkstra，综合地形坡度、河谷走廊与当前季节估算耗时，\n"
                "  并按实时战局判定己方后方补给线是否畅通（攻城推进或季节更替时自动刷新）。",
            )
            self.行军摘要文本.configure(state="disabled")
            return

        if not 规划.get("可达"):
            self.行军简报.configure(text=f"不可达：{规划.get('起点名', '')} → {规划.get('终点名', '')}")
            self.行军摘要文本.insert("end", f"【不可达】{规划.get('原因', '路径受阻')}\n")
            self.行军摘要文本.configure(state="disabled")
            return

        补 = 规划.get("补给状态") or {}
        关隘文 = "、".join(x["label"] for x in (规划.get("途经关隘") or [])) or "无重要关隘/渡口"
        古道文 = "、".join(规划.get("途经古道") or []) or "普通郡县道"
        敌控们 = 规划.get("敌控阻拦县") or []
        敌控文 = f"{len(敌控们)} 县（" + "、".join(敌控们[:6]) + ("…" if len(敌控们) > 6 else "") + "）" if 敌控们 else "全程友军控制（无敌控阻拦）"
        self.行军简报.configure(
            text=f"{规划['起点名']} → {规划['终点名']}：{规划['总里程km']:.0f} km · 约 {规划['预计天数']:.1f} 天（{规划['约合回合']:.1f} 回合） · 补给「{补.get('状态', '—')}」"
        )
        行们 = [
            f"【推演路径】{' → '.join(规划.get('路径县名') or [])}",
            f"【里程耗时】总计 {规划['总里程km']:.1f} km · 约 {规划['预计天数']:.1f} 天（约 {规划['约合回合']:.1f} 回合）",
            f"【地形季节】当前{规划['季节']}（系数 ×{规划['季节系数']:.2f}） · 平均坡度 {规划['平均坡度']:.1f}° · 河谷段 {规划['河谷段数']} 处",
            f"【途经险要】关隘/渡口：{关隘文}",
            f"【历史通道】{古道文}",
            f"【敌控阻拦】{敌控文}",
            f"【补给评估】{补.get('状态', '—')}（损耗估算 {补.get('损耗率', 0.0):.1f}%）—— {补.get('说明', '')}",
            "（注：本页基于共边交通图进行确定性战略推演，不改变已冻结的 v0.3.0 引擎战斗结算）",
        ]
        self.行军摘要文本.insert("end", "\n".join(行们))
        self.行军摘要文本.configure(state="disabled")

        for 序, 段 in enumerate(规划.get("分段详情") or [], 1):
            地形 = f"{'河谷 ' if 段['河谷走廊'] else ''}坡{段['平均坡度']:.1f}°"
            归属 = f"{段['归属']}{'·敌' if 段['敌控'] else ''}"
            行号 = self.行军段表.insert(
                "", "end",
                values=(str(序), f"{段['起点县']}→{段['终点县']}", f"{段['距离km']:.0f}km", 地形, f"{段['天数']:.1f}天", 归属),
                tags=("偶",) if 序 % 2 == 0 else (),
            )
            self.行军段行映射[行号] = 段["to_id"]

    def _建局势面板(self, 父):
        框 = ttk.LabelFrame(父, text=" 局势 ", padding=(10, 6, 10, 8))
        框.pack(fill="x")
        self.局势标签 = {}
        self.局势名标签 = {}
        行定义 = [
            ("回合", "回合"), ("日期", "日期"), ("季节", "季节"),
            ("蜀汉兵力", "蜀汉兵力"), ("有效兵力", "有效兵力"), ("精锐比例", "精锐比例"),
            ("粮草", "粮草"), ("民心", "民心"), ("魏国压力", "魏国压力"),
            ("东吴好感", "东吴好感"), ("东吴观望", "东吴观望"), ("外交倾向", "外交倾向"),
            ("控制城池", "控制城池"), ("势力值比", "势力值比"),
        ]
        for 序号, (键, 标签) in enumerate(行定义):
            名签 = ttk.Label(框, text=标签, style="次.TLabel")
            名签.grid(row=序号, column=0, sticky="w", pady=1)
            值 = ttk.Label(框, text="—", style="数值.TLabel")
            值.grid(row=序号, column=1, sticky="e", padx=(10, 0), pady=1)
            self.局势名标签[键] = 名签
            self.局势标签[键] = 值
        框.columnconfigure(0, weight=1)

        情报框 = ttk.LabelFrame(父, text=" 情报 ", padding=(10, 6, 10, 8))
        情报框.pack(fill="x", pady=(8, 0))
        self.情报标签 = ttk.Label(情报框, text="—", style="次.TLabel", justify="left")
        self.情报标签.pack(anchor="w")

        盟框 = ttk.LabelFrame(父, text=" 外交状态 ", padding=(10, 6, 10, 8))
        盟框.pack(fill="x", pady=(8, 0))
        self.盟约标签 = ttk.Label(盟框, text="—", style="次.TLabel", justify="left")
        self.盟约标签.pack(anchor="w")

    def _建表格(self, 父, 名称, 列, 宽度):
        框 = ttk.Frame(父)
        框.rowconfigure(0, weight=1)
        框.columnconfigure(0, weight=1)
        表 = ttk.Treeview(框, columns=列, show="headings", height=8)
        for 名, 宽 in zip(列, 宽度):
            表.heading(名, text=名)
            表.column(名, width=宽, anchor="center", stretch=(名 in ("驻将",)))
        表.grid(row=0, column=0, sticky="nsew")
        滚 = ttk.Scrollbar(框, orient="vertical", command=表.yview)
        滚.grid(row=0, column=1, sticky="ns")
        表.configure(yscrollcommand=滚.set)
        表.tag_configure("殁", foreground=资产.颜色("已殁灰"))
        表.tag_configure("俘", foreground=资产.颜色("危险"))
        表.tag_configure("伤", foreground=资产.颜色("重伤橙"))
        # 斑马纹只改背景，与上面三个只改前景的状态色互不冲突（Tk 会应用全部匹配的 tag）
        表.tag_configure("斑马", background=资产.颜色("行底斑马"))
        return 表

    def _建行动面板(self, 父):
        框 = ttk.LabelFrame(父, text=" 决策 ", padding=(10, 8, 10, 10))
        框.pack(fill="x")
        self.行动按钮 = {}
        for 行动 in 游戏接口.行动表:
            钮 = ttk.Button(框, text=行动["标题"], style="行动.TButton", width=20,
                          command=lambda 键=行动["键"]: self.执行行动(键))
            钮.pack(fill="x", pady=2)
            self.行动按钮[行动["键"]] = 钮
            ttk.Label(框, text=行动["说明"], style="次.TLabel",
                     wraplength=176, justify="left").pack(anchor="w", pady=(0, 4))
        ttk.Separator(框).pack(fill="x", pady=(2, 8))
        self.结束按钮 = ttk.Button(框, text="结束本回合，推进结算  ▶", style="回合.TButton",
                              command=self.结束回合)
        self.结束按钮.pack(fill="x")
        self.自动按钮 = ttk.Button(框, text="自动演示本局（到结局）", command=self.自动演示)
        self.自动按钮.pack(fill="x", pady=(6, 0))

    def _建存档面板(self, 父):
        框 = ttk.LabelFrame(父, text=" 存档位 ", padding=(10, 8, 10, 10))
        框.pack(fill="x", pady=(8, 0))
        self.槽位标签 = {}
        for 序号, 槽位 in enumerate(游戏接口.槽位们):
            行 = ttk.Frame(框)
            行.pack(fill="x", pady=3)
            说明 = ttk.Label(行, text="—", style="次.TLabel", wraplength=176, justify="left")
            说明.pack(anchor="w")
            钮行 = ttk.Frame(行)
            钮行.pack(anchor="w", pady=(2, 0))
            ttk.Button(钮行, text=f"存入{序号 + 1}", width=8,
                       command=lambda 槽位=槽位: self.存档(槽位)).pack(side="left")
            ttk.Button(钮行, text=f"读取{序号 + 1}", width=8,
                       command=lambda 槽位=槽位: self.读档(槽位)).pack(side="left", padx=4)
            self.槽位标签[槽位] = 说明
        读取 = ttk.Button(框, text="刷新存档列表", command=self.刷新槽位)
        读取.pack(fill="x", pady=(6, 0))

    # ── 会话驱动 ──
    def _选择阵营剧本(self, 事件=None):
        显名 = self.剧本选择变量.get()
        目标标识 = self._剧本选项映射.get(显名)
        if not 目标标识 or 目标标识 == self.当前剧本标识:
            return
        原显名 = self._剧本反向映射.get(self.当前剧本标识, "")
        if not messagebox.askyesno("切换阵营剧本", f"切换到「{显名}」并重新开局？当前未存档进度将丢失。"):
            if 原显名:
                self.剧本选择变量.set(原显名)
            return
        self.新开局(问确认=False, 剧本标识=目标标识)

    def 新开局(self, 问确认=True, 剧本标识=None):
        目标标识 = 剧本标识 or self.当前剧本标识
        if 问确认 and not messagebox.askyesno(
                "新开局", "将放弃当前进度（未存档的部分会丢失），确定开始新的一局？"):
            return
        self.自动演示中 = False
        self._写战报("", 清空=True)          # 先清空，再让引擎把开局画面写进来
        try:
            self.会话.新开局(输出回调=self._写战报, 询问回调=self._询问, 剧本标识=目标标识)
        except Exception as 异常:      # 引擎自身出错也要给出可读提示，而不是让界面崩掉
            messagebox.showerror("开局失败", f"引擎启动失败：{异常!r}")
            return
        self.当前剧本标识 = self.会话.游戏.当前剧本.get("剧本标识", 目标标识)
        if self.当前剧本标识 in self._剧本反向映射:
            self.剧本选择变量.set(self._剧本反向映射[self.当前剧本标识])
        self.刷新槽位()
        self.刷新()
        剧本名 = self.会话.游戏.当前剧本.get("剧本名称", "新开局")
        self._设状态(f"已开启「{剧本名}」：每回合限一件大事，可部署将领、攻略前沿县、任命太守与颁布政令。")

    def 执行行动(self, 行动键):
        if self.自动演示中:
            messagebox.showinfo("自动演示中", "请先等自动演示结束（或关掉程序重开）。")
            return
        成功, 提示 = self.会话.执行行动(行动键)
        self.刷新()

    def 结束回合(self):
        if self.自动演示中:
            return
        有结局, 结局 = self.会话.结束回合()
        self.刷新()
        self.刷新槽位()
        if 有结局:
            self._报告结局(结局)

    def 存档(self, 槽位):
        名 = 游戏接口.槽位显示名[槽位]
        if self.会话.游戏 is None:
            return
        成功, 提示 = self.会话.保存到槽位(槽位)
        self._写战报(提示)
        self.刷新槽位()
        self._设状态(提示)
        if 成功:
            messagebox.showinfo("存档", 提示)

    def 读档(self, 槽位):
        名 = 游戏接口.槽位显示名[槽位]
        概览 = {项["槽位"]: 项 for 项 in self.会话.槽位概览()}
        if not 概览[槽位]["有档"]:
            messagebox.showwarning("读档", f"{名}是空档位，没有可读取的存档。")
            return
        if not messagebox.askyesno("读档", f"从{名}继续？当前未存档的进度会丢失。\n"
                                          f"存档内容：{概览[槽位]['摘要']}"):
            return
        成功, 提示 = self.会话.读档开局(槽位, 输出回调=self._写战报, 询问回调=self._询问)
        self._写战报(提示)
        self.刷新()
        self.刷新槽位()
        self._设状态(提示)
        if not 成功:
            messagebox.showerror("读档失败", 提示)

    def 自动演示(self):
        if self.自动演示中:
            return
        if self.会话.游戏 is None:
            return
        self.自动演示中 = True
        self._写战报("—— 自动演示开始（按引擎默认策略推演至结局）——")
        self._演示一步()

    def _演示一步(self):
        if not self.自动演示中:
            return
        有结局, 结局 = self.会话.自动演示一回合()
        self.刷新()
        if 有结局:
            self.自动演示中 = False
            self._报告结局(结局)
            return
        if self.会话.游戏.回合计数 > self.会话.游戏.总回合数:
            self.自动演示中 = False
            return
        self.after(60, self._演示一步)      # 让出事件循环，界面保持响应

    def 退出(self):
        if messagebox.askyesno("退出", f"确定退出《{项目名称}》？"):
            self.destroy()

    # ── 与引擎交互 ──
    def _询问(self, 提示):
        """引擎调用 input() 时走这里：弹出选项对话框。"""
        self.update_idletasks()
        对话框 = 选项对话框(self, 提示, self._最近战报行())
        return 对话框.结果

    def _写战报(self, 文本, 清空=False):
        self.战报.configure(state="normal")
        if 清空:
            self.战报.delete("1.0", "end")
        else:
            self.战报.insert("end", 文本 + "\n")
        self.战报.see("end")
        self.战报.configure(state="disabled")

    def _最近战报行(self):
        return self.战报.get("1.0", "end").splitlines()

    # ── 刷新显示 ──
    def 刷新(self):
        局面 = self.会话.局面()
        if not 局面:
            return
        蜀 = 局面["蜀汉"]
        吴 = 局面["东吴"]
        玩家势力 = 局面.get("玩家势力", "蜀汉")
        玩家称谓 = 局面.get("玩家称谓", "蜀汉")
        主敌势力 = 局面.get("主敌势力", "曹魏")
        第三方势力 = 局面.get("第三方势力", "东吴")
        剧本短名 = 局面.get("剧本名称", "蜀汉突围").split("·")[-1].strip()
        当前标识 = 局面.get("剧本标识", "shuhan_208_09")
        self.当前剧本标识 = 当前标识
        if 当前标识 in self._剧本反向映射 and self.剧本选择变量.get() != self._剧本反向映射[当前标识]:
            self.剧本选择变量.set(self._剧本反向映射[当前标识])

        势力比 = 局面["蜀汉势力值"] / max(局面["曹魏势力值"], 1)
        self.顶部标签.configure(
            text=f"【{剧本短名}】第 {局面['回合']} / {局面['总回合']} 回合　·　{局面['日期']}　·　{局面['季节']}　"
                 f"·　{局面['控制城池']} 城在握")
        self.大事标签.configure(
            text=("本回合大事：已执行（请结束本回合）" if 局面["大事已用"] else "本回合大事：可用"),
            foreground=(资产.颜色("强调") if 局面["大事已用"] else 资产.颜色("成功")))

        动态名 = {
            "蜀汉兵力": f"{玩家称谓}兵力",
            "魏国压力": f"{'魏国' if 主敌势力 == '曹魏' else 主敌势力}压力",
            "东吴好感": f"{第三方势力}好感",
            "东吴观望": f"{第三方势力}观望",
        }
        for 键, 新名 in 动态名.items():
            if 键 in self.局势名标签:
                self.局势名标签[键].configure(text=新名)

        值 = {
            "回合": f"{局面['回合']} / {局面['总回合']}",
            "日期": 局面["日期"],
            "季节": 局面["季节"],
            "蜀汉兵力": f"{蜀['兵力']:,}",
            "有效兵力": f"{局面['有效兵力']:,}",
            "精锐比例": f"{蜀.get('精锐比例', 0)}%",
            "粮草": f"{蜀['粮草']:,}",
            "民心": f"{蜀.get('民心', '—')}",
            "魏国压力": f"{蜀['魏国压力']}",
            "东吴好感": f"{蜀['东吴好感']}",
            "东吴观望": f"{吴['观望态度']}",
            "外交倾向": f"{局面['全局'].get('东吴外交倾向', '—')}"
                    + ("（已结盟）" if 局面["已结盟"] else ""),
            "控制城池": f"{局面['控制城池']}",
            "势力值比": f"{势力比:.2f}",
        }
        for 键, 显示 in 值.items():
            if 键 in self.局势标签:
                self.局势标签[键].configure(text=str(显示))
        情报 = 局面["情报"]
        情报行 = [f"{名}：{'已有' if 有 else '无'}" for 名, 有 in 情报.items()]
        self.情报标签.configure(text="\n".join(情报行) if 情报行 else "—")
        盟 = []
        盟.append(f"与{第三方势力}：已结盟" if 局面["已结盟"] else f"与{第三方势力}：未结盟")
        围攻 = 局面["围攻"]
        盟.append(f"围攻中：{围攻['目标']}（还需 {围攻['剩余']} 回合）" if 围攻 else "围攻中：无")
        雄关们 = 局面.get("核心雄关") or []
        if 雄关们:
            己关 = [g["名称"].split("·")[0] for g in 雄关们 if g["归属"] == 玩家势力]
            敌关 = [g["名称"].split("·")[0] for g in 雄关们 if g["归属"] != 玩家势力]
            盟.append(f"己控雄关：{'/'.join(己关) if 己关 else '无'}")
            盟.append(f"敌控雄关：{'/'.join(敌关) if 敌关 else '无'}")
        self.盟约标签.configure(text="\n".join(盟))

        self.书.tab(self.魏城表.master, text=f"  {主敌势力}城池  ")
        self.书.tab(self.蜀城表.master, text=f"  {玩家称谓}城池  ")

        self._填表(self.将领表, [
            (将["姓名"], 将["位置"], 将["任务"], 将["子任务"], 将["指令"], 将["状态"],
             "殁" if 将["状态"] == "已殁" else ("俘" if 将["状态"] == "被俘"
                                        else ("伤" if 将["状态"] == "重伤" else "")))
            for 将 in 局面["将领们"]])
        self._填表(self.魏城表, [
            (城["城池"], 城["归属"], f"{城['守军']:,}", f"{城['粮草']:,}", 城["守将"],
             (f"断粮{城['断粮剩余']}回·{城.get('补给状态', '—')}" if 城.get("断粮剩余", 0) > 0 else 城.get("补给状态", "—")),
             "俘" if 城["归属"] == 玩家势力 else "")
            for 城 in 局面["敌方城池"]])
        self._填表(self.蜀城表, [(城["城池"], f"{城['兵力']:,}", 城["将领"], "")
                              for 城 in 局面["蜀汉城池"]])
        self._刷新民生页(局面)
        self._刷新经济页(局面)
        self._刷新事件页(局面)
        self._刷新政治页(局面)
        self._刷新走势页(局面)

        self.态势文本.configure(state="normal")
        self.态势文本.delete("1.0", "end")
        self.态势文本.insert("end", self.会话.态势图())
        self.态势文本.configure(state="disabled")

        for 键, 钮 in self.行动按钮.items():
            可用 = next(项["可用"] for 项 in 游戏接口.行动清单(self.会话) if 项["键"] == 键)
            钮.configure(state=("normal" if 可用 and not self.自动演示中 else "disabled"))
        结束态 = "normal" if (not 局面["结局"] and not self.自动演示中) else "disabled"
        self.结束按钮.configure(state=结束态)

        if self.图谱 is not None:                     # 地图随局面一起刷新
            self.图谱.重绘(局面)
            if self.共边数据 is not None:
                self.地图提示.configure(text=self.图谱.共边状态())
                if self.当前选中县 is not None:
                    最新详 = self.共边数据.县详情(self.当前选中县["entity_id"], 局面=局面)
                    if 最新详 is not None:
                        self._刷新地名志显示(最新详)
                if self.图谱.当前行军规划 is not None:
                    最新规 = self.图谱.刷新行军规划()
                    self._刷新行军显示(最新规)
                    self.图谱.重绘(局面)

    # ── 地图 ──
    def _地图缩放(self, 因子):
        if self.图谱 is not None:
            self.图谱.缩放一步(因子)

    def _地图动作(self, 名称):
        if self.图谱 is None:
            return
        {"适应全图": self.图谱.适应全图, "居中战场": self.图谱.居中战场}[名称]()

    def _切换视图模式(self, 事件=None):
        """三切视图：行政州郡 / 势力控制 / 考据视图。"""
        if self.图谱 is None:
            return
        if self.共边数据 is None:
            self.视图模式变量.set("行政州郡")
            self._设状态("十三州共边地图不可用：" + ("；".join(self.共边问题[:1]) or "运行包缺失"))
            return
        模式 = self.视图模式变量.get()
        self.图谱.设视图模式(模式)
        状态 = self.图谱.共边状态()
        self.地图提示.configure(text=状态)
        self._设状态(状态)

    def _切换关隘古道(self):
        """开关 M2-A 历史关隘、渡口与古道图层。"""
        if self.图谱 is None:
            return
        开 = self.关隘古道开关.get()
        self.图谱.设显示关隘古道(开)
        self._设状态(f"关隘古道层：{'显示（◆雄关 / ▽渡口 / 虚线古道水道）' if 开 else '隐藏'}")

    def _切换前沿战线(self):
        """开关 M5-B 可攻略前沿县虚线战线高亮层。"""
        if self.图谱 is None:
            return
        开 = self.前沿战线开关.get()
        self.图谱.设显示前沿战线(开)
        self._设状态(f"前沿战线层：{'开启（虚线高亮当前可由偏师攻略的共边敌控县）' if 开 else '隐藏'}")

    def _切换山川地貌(self):
        """开关商用安全立体山川阴影 + WorldCover 真实宽幅江湖地貌叠加层。"""
        if self.图谱 is None:
            return
        开 = self.地貌叠加开关.get()
        self.图谱.设显示山川地貌(开)
        self._设状态(f"山川地貌层：{'开启（Copernicus DEM 立体山影 + WorldCover 宽幅江湖）' if 开 else '关闭（纯平涂行政底色）'}")

    def _切换底图(self):
        """开关官方底图。打开时画布缩放会吸附到整数档位（底图只能按 m/n 缩放）。"""
        if self.图谱 is None:
            return
        开 = self.底图开关.get()
        self.图谱.设显示底图(开)
        if 开 and self.图谱.底图层 is None:
            self._设状态("官方底图不可用：" + ("；".join(self.图谱.底图问题[:1]) or "原因未知"))
            return
        if 开 and not self.图谱.底图层.可用():
            self._设状态("官方底图不可用：" + self.图谱.底图层.缺图说明())
            return
        额外 = ("；缩放已吸附到整数档位以保证底图与州郡界对齐" if 开 else
              "；缩放恢复自由（与以前一致）")
        self._设状态(self.图谱.底图状态() + 额外)
        if self.图谱.底图问题:
            self._设状态(self.图谱.底图状态() + "；提示：" + self.图谱.底图问题[0])

    def 城池被点击(self, 城名):
        """在地图上点了某座城：弹出详情，并可直接发起与该城相关的行动。

        行动的"目标序号"由门面向引擎自己的列表函数求得（见 游戏接口.序号_*），
        界面不复制任何筛选或排序逻辑。
        """
        局面 = self.会话.局面()
        if not 局面:
            return
        if self.自动演示中:
            self._设状态("自动演示进行中；结束演示后再操作地图。")
            return
        玩家势力 = 局面.get("玩家势力", "蜀汉")
        主目标 = 局面.get("主目标城池", "洛阳")
        魏城 = next((项 for 项 in 局面["敌方城池"] if 项["城池"] == 城名), None)
        蜀城 = next((项 for 项 in 局面["蜀汉城池"] if 项["城池"] == 城名), None)
        是固有 = 城名 in (局面.get("固有城池") or ())
        if 魏城 is None and 蜀城 is None and not 是固有:
            return
        归属 = 魏城["归属"] if 魏城 is not None else 玩家势力
        类型 = next((城.get("类型", "") for 城 in (self.地图数据 or {}).get("城池", [])
                   if 城["名"] == 城名), "")
        驻将们 = [将["姓名"] for 将 in 局面["将领们"]
                if 将["位置"] == 城名 and 将["状态"] != "已殁"]

        对话 = tk.Toplevel(self)
        对话.title(f"{城名} · {归属}")
        对话.configure(bg=配色["底"])
        对话.transient(self)
        对话.resizable(False, False)
        外 = ttk.Frame(对话, padding=14)
        外.pack(fill="both", expand=True)
        ttk.Label(外, text=f"{城名}（{归属}{'·' + 类型 if 类型 else ''}）",
                 style="提示.TLabel").pack(anchor="w")

        行们 = [("归属", 归属)]
        if 魏城 is not None:
            行们 += [("守军", f"{魏城['守军']:,}"), ("粮草", f"{魏城['粮草']:,}"),
                   ("守将", 魏城["守将"]), ("我方补给", 魏城.get("补给状态", "—"))]
            if 魏城.get("断粮剩余", 0) > 0:
                行们.append(("敌城状态", f"断粮中（剩余 {魏城['断粮剩余']} 回合，守值-20%）"))
            if 魏城.get("敌关阻扼"):
                行们.append(("敌关阻扼", f"{'、'.join(魏城['敌关阻扼'])}（守值+15% · 强攻折损+15%）"))
        if 蜀城 is not None:
            行们.append(("兵力", f"{蜀城['兵力']:,}"))
        行们.append(("驻将", "、".join(驻将们) if 驻将们 else "无"))
        围攻 = 局面["围攻"]
        if 围攻 and 围攻.get("目标") == 城名:
            行们.append(("战况", f"围攻中：还需 {围攻['剩余']} 回合（领将 {围攻['领将']}）"))
        信息 = ttk.Frame(外)
        信息.pack(fill="x", pady=(8, 4))
        for 序号, (键, 值) in enumerate(行们):
            ttk.Label(信息, text=键, style="次.TLabel").grid(row=序号, column=0, sticky="w", pady=1)
            ttk.Label(信息, text=str(值), style="数值.TLabel").grid(
                row=序号, column=1, sticky="w", padx=(12, 0), pady=1)

        铜牌 = ttk.LabelFrame(外, text=" 可执行的操作 ", padding=(10, 6, 10, 8))
        铜牌.pack(fill="x", pady=(8, 4))
        阻挡 = ("本局已结束" if 局面["结局"]
              else ("本回合已用过大事，请先结束本回合" if 局面["大事已用"] else ""))

        if 归属 == 玩家势力:
            if 驻将们:
                姓 = 驻将们[0]
                序 = self.会话.序号_可行动将领(姓)
                if 序 is not None:
                    ttk.Button(铜牌, text=f"部署将领任务（{姓}）", width=28,
                               command=lambda: self._从城池执行(
                                   对话, "部署任务", [序], f"部署{姓}的任务")).pack(fill="x", pady=2)
                    ttk.Button(铜牌, text=f"设定守城指令（{姓}）", width=28,
                               command=lambda: self._从城池执行(
                                   对话, "守城指令", [序], f"设定{姓}的城破指令")).pack(fill="x", pady=2)
                else:
                    ttk.Label(铜牌, text=f"{姓}当前不可行动（重伤 / 被俘 / 已殁）",
                             style="次.TLabel").pack(anchor="w")
            else:
                ttk.Label(铜牌, text="该城暂无驻将：可先用「部署将领任务」派将前来",
                         style="次.TLabel").pack(anchor="w")
        else:
            序军事 = self.会话.序号_军事目标(城名)
            序劝降 = self.会话.序号_可劝降目标(城名)
            if 序军事 is not None:
                钮 = ttk.Button(铜牌, text=f"发起军事行动 · 目标{城名}", width=28,
                              command=lambda: self._从城池执行(
                                  对话, "军事行动", [序军事], f"进攻{城名}"))
                钮.pack(fill="x", pady=2)
                if 阻挡:
                    钮.configure(state="disabled")
            else:
                原因 = (f"进军{主目标}之路未通：需先夺取前置粮道城池"
                      if 城名 == 主目标 else "当前无法进攻该城")
                ttk.Label(铜牌, text=f"✕ {原因}", style="次.TLabel",
                         wraplength=240, justify="left").pack(anchor="w")
            if 序劝降 is not None:
                钮 = ttk.Button(铜牌, text=f"计谋 · 劝降{城名}守将", width=28,
                              command=lambda: self._从城池执行(
                                  对话, "计谋", ["6", 序劝降], f"劝降{城名}"))
                钮.pack(fill="x", pady=2)
                if 阻挡:
                    钮.configure(state="disabled")
            if 阻挡:
                ttk.Label(铜牌, text="（" + 阻挡 + "）", style="次.TLabel",
                         wraplength=240, justify="left").pack(anchor="w", pady=(4, 0))

        ttk.Button(外, text="关闭", command=对话.destroy).pack(fill="x", pady=(6, 0))
        对话.bind("<Escape>", lambda 事件: 对话.destroy())
        self._居中窗口(对话)

    def _从城池执行(self, 对话, 行动键, 预设答案, 说明):
        """先关掉城池详情窗，再执行行动（避免两个模态窗互相抢占），最后刷新界面。"""
        对话.destroy()
        self.update_idletasks()
        self._设状态(说明 + "……")
        成功, 提示 = self.会话.执行行动(行动键, 预设答案=预设答案)
        self.刷新()
        if 提示:
            self._设状态(提示)

    def _居中窗口(self, 窗口):
        窗口.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - 窗口.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - 窗口.winfo_height()) // 3
        窗口.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _填表(self, 表, 行们):
        """填表。奇偶行交替底色（斑马纹）：6 列 9pt 的表格靠底色更易横向对读。
        状态色 tag 只改前景、斑马纹只改背景，同时挂上不冲突。"""
        表.delete(*表.get_children())
        for 序号, 行 in enumerate(行们):
            标签 = []
            if 行[-1]:
                标签.append(行[-1])          # 状态色优先，避免被斑马纹覆盖
            if 序号 % 2:
                标签.append("斑马")
            表.insert("", "end", values=行[:-1], tags=tuple(标签))

    def 刷新槽位(self):
        for 项 in self.会话.槽位概览():
            标签 = self.槽位标签[项["槽位"]]
            if 项["有档"]:
                文本 = (f"{项['显示名']}：{项['摘要']}\n{项['时间']}"
                      if 项["状态"] == "正常" else f"{项['显示名']}：⚠ {项['状态']}")
            else:
                文本 = f"{项['显示名']}：空档位"
            标签.configure(text=文本)

    def _报告结局(self, 结局):
        self._写战报("")
        messagebox.showinfo("本局结束", f"{结局}\n\n（可在「游戏 → 新开局」重开，或读取存档）")
        self.状态.configure(text="本局已结束：" + 结局)

    def _设状态(self, 文本):
        self.状态.configure(text=文本)

    # ── 帮助 ──
    def _玩法速览(self):
        messagebox.showinfo(
            "玩法速览",
            "1. 每回合只能执行【一件大事】：军事 / 计谋 / 外交，执行后请点「结束本回合」。\n"
            "2. 部署将领任务与设定守城指令不占大事名额，可多次操作。\n"
            "3. 计谋没有概率：满足前置条件（如已有情报）即 100% 成功。\n"
            "4. 军事胜负看兵力阈值：进攻兵力 > 守军×1.5 强攻必胜；> ×0.8 可围攻；< ×0.5 判必败。\n"
            "5. 攻占洛阳（需先取宛城或樊城打通粮道）即达成「北伐大捷」。\n"
            "6. 存档有三个槽位，随时可存可读（读档会覆盖当前未存档的进度）。")

    def _关于(self):
        messagebox.showinfo(
            "关于",
            f"{项目名称} —— 图形界面版\n\n"
            "纯 Python 标准库实现（含本界面，tkinter 属标准库），零第三方依赖。\n"
            "界面不含任何游戏规则：所有判定与结算都由引擎完成，\n"
            "界面只负责显示状态与返回玩家意图。\n\n"
            "存档位于程序同级的 saves/ 目录（slot1~slot3）。")


def 主函数():
    try:
        窗口 = 主窗口()
    except Exception as 异常:
        print(f"界面启动失败：{异常!r}")
        return 1
    窗口.mainloop()
    return 0


def 自检():
    """无人工介入的自检（用于验证打包后的 exe 能否真正工作）。

    做四件事：构建界面 → 跑 3 个回合 → 存 / 读一个槽位 → 核对状态一致。
    结果写入系统临时目录的《九州经略_自检报告.txt》，退出码 0 表示全部通过。
    注意：存档写在临时目录（不碰玩家真实存档），且需要可用的图形环境。
    """
    import tempfile
    结果行 = []
    失败 = []

    def 记(文本, 通过=None):
        标记 = "" if 通过 is None else ("[通过] " if 通过 else "[失败] ")
        结果行.append(标记 + 文本)
        if 通过 is False:
            失败.append(文本)

    记(f"Python：{sys.version.split()[0]}　打包运行：{bool(getattr(sys, 'frozen', False))}")
    try:
        import 游戏接口
        import save_manager
        import config_loader
        记(f"引擎与门面导入成功；存档默认目录：{save_manager.默认存档目录()}")
        配置目录 = os.path.join(config_loader.项目根目录, "config")
        记(f"配置目录：{配置目录}", os.path.isdir(配置目录))
        记("五个配置文件齐备",
            all(os.path.isfile(os.path.join(配置目录, 名)) for 名 in
                ("units.json", "schemes.json", "seasons.json", "diplomacy.json", "battle.json")))
    except Exception as 异常:
        记(f"引擎导入失败：{异常!r}", False)
        return _写自检报告(结果行, 失败)

    窗口 = None
    try:
        窗口 = 主窗口()
        窗口.update()
        记("主窗口构建成功", True)
    except Exception as 异常:
        记(f"主窗口构建失败：{异常!r}", False)
        return _写自检报告(结果行, 失败)

    try:
        局 = 窗口.会话
        # 存档改到临时目录，避免污染玩家真实存档
        临时 = tempfile.mkdtemp(prefix="蜀汉自检_")
        原目录 = save_manager.默认存档目录
        save_manager.默认存档目录 = lambda: 临时

        开局 = 局.局面()
        记(f"新开局：第 {开局['回合']} 回合 · {开局['日期']} · 兵力 {开局['蜀汉']['兵力']} · "
          f"{开局['控制城池']} 城", 开局["回合"] == 1)
        记("配置加载无警告（配置文件被正确找到并校验通过）",
            not getattr(局.游戏, "配置警告", ""))
        记(f"只读剧本已加载：{getattr(局.游戏, '当前剧本', {}).get('剧本标识', '缺失')} · 存档契约 v{save_manager.存档版本}",
            not getattr(局.游戏, "剧本警告", "") and save_manager.存档版本 == 2)
        记("开局兵力为 18000（读取配置后的初始值）", 开局["蜀汉"]["兵力"] == 18000)

        for _ in range(3):
            局.结束回合()
        窗口.update()
        记(f"连续推进 3 回合后：第 {局.局面()['回合']} 回合 · {局.局面()['日期']}",
           局.局面()["回合"] == 4)

        存前回合 = 局.局面()["回合"]
        成功, 提示 = 局.保存到槽位("slot3")
        记(f"保存到存档位 3：{提示}", 成功)

        成功, 提示 = 局.读档开局("slot3", 输出回调=lambda 文本: None,
                              询问回调=lambda 提示: "0")
        记(f"从存档位 3 读回：{提示}", 成功)
        记("读档后回合数与存档时一致", 局.局面()["回合"] == 存前回合)

        概览 = {项["槽位"]: 项 for 项 in 局.槽位概览()}
        记("存档位概览：位3 有档、位1 空档",
           概览["slot3"]["有档"] and not 概览["slot1"]["有档"])

        态势 = 局.态势图()
        记(f"战区态势图渲染：{len(态势.splitlines())} 行", bool(态势.strip()))

        # —— 美术资产区域：主题 / 字体私有注册 / 台账（打包后尤其要确认字体被打进去了）——
        记(f"主题已载入：界面配色 {len(资产.主题['界面配色'])} 项 · "
          f"地图配色 {len(资产.主题['地图配色'])} 项 · 字体 {len(资产.主题['字体'])} 组",
            bool(资产.主题["界面配色"]) and bool(资产.主题["字体"]))
        注册 = 资产.注册字体文件()
        记(f"字体进程私有注册：{len(注册)} 个文件", bool(注册))
        首选 = 资产.主题["字体"]["正文"]["候选"][0]
        实际 = 资产.字体("正文")[0]
        记(f"正文字体解析为「{实际}」，候选链首位为「{首选}」", 实际 == 首选)
        台账错误 = 资产.校验台账()
        记(f"资产台账校验通过（共 {资产.资产统计()['总数']} 条资产）", not 台账错误)
        if 台账错误:
            结果行.append("      · " + "；".join(台账错误[:3]))

        # —— M1-C 退役合规守卫：旧四套冲突边界不再载入、不随包分发 ——
        配置项 = os.listdir(配置目录) if os.path.isdir(配置目录) else []
        记("旧四套冲突边界已从运行期退役（无旧考证 / 推定 / 骨架 / 旧地形推断边界）",
           not hasattr(窗口, "考证数据") and not hasattr(窗口, "推定数据")
           and not hasattr(窗口, "骨架数据") and not hasattr(窗口, "地形数据")
           and not any(名.endswith(("骨架.json", "边界.json")) for 名 in 配置项))

        # —— 官方底图：配准可用 / 能画出来 / 在底层 / 关掉后干干净净 ——
        图层 = 窗口.图谱.载入底图() if 窗口.图谱 is not None else None
        if 图层 is None:
            结果行.append("      · 官方底图不可用：" + "；".join(窗口.图谱.底图问题[:1])
                        if 窗口.图谱 and 窗口.图谱.底图问题 else "      · 官方底图不可用")
            记("官方底图（可选层）不可用时不影响其余功能", True)
        else:
            # 这一条只断言「配准数据在」（配准文件随包分发）；
            # 图片本身按政策不入库，在不在由下面分支分别处理。
            记(f"官方底图配准数据已载入：{图层.图像宽}×{图层.图像高}，"
              f"1 图像像素 = {图层.世界每像素():.6f} 世界像素", True)
            if not 图层.可用():
                # 官方底图按政策**不入仓库**（见 assets/manifest.json 的「入库: false」），
                # 所以打包后的 exe 与全新克隆都取不到它 —— 这是正常情况。
                # 此时改为断言「优雅降级」本身，而不是把"没有图"当成失败。
                结果行.append(f"      · 官方底图本机副本不存在（政策：不入仓库），"
                           f"改为校验优雅降级：{图层.缺图说明()}")
                窗口.图谱.设显示底图(True)
                窗口.update()
                图项 = [项 for 项 in 窗口.图谱.find_all()
                      if 窗口.图谱.type(项) == "image" and "官方底图" in 窗口.图谱.gettags(项)]
                记("底图缺图时打开开关不崩、且不产生位图", not 图项)
                记("底图缺图时状态栏说明原因", "缺图片文件" in 窗口.图谱.底图状态())
                窗口.图谱.设显示底图(False)
                窗口.update()
            else:
                缩放前 = 窗口.图谱.缩放
                窗口.图谱.设显示底图(True)
                窗口.update()
                图项 = [项 for 项 in 窗口.图谱.find_all()
                      if 窗口.图谱.type(项) == "image" and "官方底图" in 窗口.图谱.gettags(项)]
                记(f"打开底图后画布上有 {len(图项)} 张官方底图位图", len(图项) == 1)
                倍率 = 图层.世界每像素() * 窗口.图谱.缩放
                m, n, 精确 = 图层.吸附档位(倍率)
                记(f"缩放已吸附到 {m}/{n} 档（精确 {精确:.6f}）", abs(精确 - 倍率) < 1e-9)
                记("打开底图后底图位于最下层",
                   bool(图项) and 窗口.图谱.find_all()[0] == 图项[0])
                窗口.图谱.设显示底图(False)
                窗口.update()
                记("关掉底图后画布上不再有官方底图位图",
                   not [项 for 项 in 窗口.图谱.find_all()
                        if 窗口.图谱.type(项) == "image" and "官方底图" in 窗口.图谱.gettags(项)])
                窗口.图谱.缩放 = 缩放前
                窗口.图谱.重绘()
                窗口.update()

        # —— 唯一严格共边十三州主疆域（config/map_v2/208-09_core/）——
        if 窗口.图谱 is not None and 窗口.共边数据 is not None:
            统 = 窗口.共边数据.统计()
            记(f"十三州共边地图已载入：{统['州数']} 州 / {统['郡数']} 郡 / {统['县数']} 县"
              f"（{统['切面']} 切面 · 门禁签章 {统['门禁通过']}）",
              统["州数"] == 13 and 统["郡数"] == 74 and 统["县数"] == 195 and 统["门禁通过"])
            记(f"同源山川河网已载入：{统['阻隔原子数']} 阻隔原子 / {统['山峰数']} 山峰符 / {统['河段数']} 河段",
              统["含山川河网"] and 统["阻隔原子数"] == 553 and 统["河段数"] > 500)
            记(f"势力控制与关隘古道已载入：{统['关隘数']} 雄关 / {统['渡口数']} 渡口 / {统['古道数']} 古道",
              统["含势力数据"] and 统["含关隘古道"] and 统["关隘数"] >= 10 and 统["古道数"] >= 8)
            记(f"共边弧段平滑与立体山川地貌已就绪：平滑 {统['平滑弧段数']}/{统['弧段数']} 弧段 · 地貌叠加 {统['含地貌叠加']}",
              统["平滑弧段数"] == 统["弧段数"] and 统["含地貌叠加"])
            共边项 = [x for x in 窗口.图谱.find_all() if "共边疆域" in 窗口.图谱.gettags(x)]
            阻隔项 = [x for x in 窗口.图谱.find_all() if "共边阻隔" in 窗口.图谱.gettags(x)]
            地貌项 = [x for x in 窗口.图谱.find_all() if "共边地貌" in 窗口.图谱.gettags(x)]
            河网项 = [x for x in 窗口.图谱.find_all() if "共边水系" in 窗口.图谱.gettags(x)]
            关隘项 = [x for x in 窗口.图谱.find_all() if "共边关隘" in 窗口.图谱.gettags(x)]
            古道项 = [x for x in 窗口.图谱.find_all() if "共边古道" in 窗口.图谱.gettags(x)]
            记(f"默认启动已渲染共边十三州主疆域（{len(共边项)} 图元，含阻隔 {len(阻隔项)} / 地貌 {len(地貌项)} / 水系 {len(河网项)} / 关隘 {len(关隘项)} / 古道 {len(古道项)}）",
              len(共边项) > 0 and len(阻隔项) > 0 and len(地貌项) == 1 and len(河网项) > 0 and len(关隘项) > 0 and len(古道项) > 0)
            窗口.图谱.设显示山川地貌(False)
            窗口.update()
            记("关闭山川地貌后画布不留地貌叠加位图",
              not [x for x in 窗口.图谱.find_all() if "共边地貌" in 窗口.图谱.gettags(x)])
            窗口.图谱.设显示山川地貌(True)
            窗口.update()
            标注们 = list(窗口.图谱.共边标注矩形)
            标重叠 = 0
            for i in range(len(标注们)):
                for j in range(i + 1, len(标注们)):
                    a1, b1, a2, b2 = 标注们[i][2]
                    c1, d1, c2, d2 = 标注们[j][2]
                    if not (a2 <= c1 or a1 >= c2 or b2 <= d1 or b1 >= d2):
                        标重叠 += 1
            记(f"共边地图防重叠标注：{len(标注们)} 个可见标签，重叠 {标重叠} 处",
              len(标注们) > 0 and 标重叠 == 0)
            窗口.图谱.设视图模式("势力控制")
            窗口.update()
            势力项 = [x for x in 窗口.图谱.find_all() if "共边势力" in 窗口.图谱.gettags(x)]
            记(f"切换势力控制视图渲染县级势力面 {len(势力项)} 个", len(势力项) > 100)
            窗口.图谱.设显示关隘古道(False)
            窗口.update()
            记("关闭关隘古道后画布不留关隘/古道图元",
              not [x for x in 窗口.图谱.find_all() if "共边关隘" in 窗口.图谱.gettags(x) or "共边古道" in 窗口.图谱.gettags(x)])
            窗口.图谱.设显示关隘古道(True)
            窗口.图谱.设视图模式("考据视图")
            窗口.update()
            县项 = [x for x in 窗口.图谱.find_all() if "共边县" in 窗口.图谱.gettags(x)]
            记(f"切换考据视图(A/B/C/D)后渲染可见县域 {len(县项)} 个", len(县项) > 0)
            窗口.图谱.设显示共边(False)
            窗口.update()
            记("关闭共边地图后画布不留共边图元",
              not [x for x in 窗口.图谱.find_all() if "共边疆域" in 窗口.图谱.gettags(x)])
            窗口.图谱.设视图模式("行政州郡")
            窗口.图谱.设显示共边(True)
            窗口.update()
            抽检城 = [("成都", "成都"), ("江陵", "江陵")]
            县命中正常 = True
            for 城名, 期望县 in 抽检城:
                pos = 窗口.图谱.城池屏幕位置(城名)
                命中 = 窗口.图谱.命中县(*pos) if pos else None
                if not 命中 or 命中["县"] != 期望县:
                    县命中正常 = False
                    结果行.append(f"      · {城名} 处共边命中县为 {命中}，应为 {期望县}")
            记("共边地图县级命中抽检（成都 / 江陵）", 县命中正常)
            详 = 窗口.图谱.聚焦县("baozhong")
            窗口.县域被点击(详, 切页=True)
            窗口.update()
            选中项 = [x for x in 窗口.图谱.find_all() if "共边选中县" in 窗口.图谱.gettags(x)]
            志文 = 窗口.地名志文本.get("1.0", "end")
            邻数 = len(窗口.邻县表.get_children())
            记(f"县域点击高亮与完整地名志（褒中：高亮 {len(选中项)} 项 · 邻县 {邻数} 个）",
              bool(详) and len(选中项) > 0 and "汉中郡" in 志文 and 邻数 > 0)
            窗口._地名志清除选中()
            窗口.update()
            记("清除选中后画布不留选中高亮图元",
              not [x for x in 窗口.图谱.find_all() if "共边选中县" in 窗口.图谱.gettags(x)])
            # —— M2-B 确定性行军路径与补给线预览自检 ——
            窗口.行军起点变量.set("汉中")
            窗口.行军终点变量.set("洛阳")
            窗口._执行行军推演(聚焦=False)
            窗口.update()
            行军项 = [x for x in 窗口.图谱.find_all() if "共边行军预览" in 窗口.图谱.gettags(x)]
            规划 = 窗口.图谱.当前行军规划 or {}
            记(f"M2-B 行军推演渲染（汉中→洛阳：{规划.get('总里程km', 0):.0f} km / {len(行军项)} 图元 / 补给 {(规划.get('补给状态') or {}).get('状态', '?')}）",
              bool(规划.get("可达")) and len(行军项) > 0 and (规划.get("补给状态") or {}).get("状态") == "断绝")
            窗口._清除行军推演()
            窗口.update()
            记("清除行军推演后画布不留路径图元",
              not [x for x in 窗口.图谱.find_all() if "共边行军预览" in 窗口.图谱.gettags(x)])
            # —— M4-A1 偏师攻略前沿县（县级部分占领 + 地图实时联动）自检 ——
            局前 = 局.局面()
            前沿 = 局前.get("前沿县列表") or []
            记(f"M4-A1 前沿县识别：{len(前沿)} 个共边敌控前沿县", len(前沿) >= 2)
            西城 = next((x for x in 前沿 if x["entity_id"] == "xicheng"), None)
            if 西城 is not None:
                上庸旧守 = next(c["守军"] for c in 局前["敌方城池"] if c["城池"] == "上庸")
                成功, 战报 = 局.执行前沿县攻略("xicheng")
                窗口.刷新()
                窗口.update()
                局后 = 局.局面()
                上庸新守 = next(c["守军"] for c in 局后["敌方城池"] if c["城池"] == "上庸")
                地图归属 = 窗口.共边数据.计算势力归属(局后).get("xicheng")
                记(f"M4-A1 偏师克复西城：上庸守军 {上庸旧守}→{上庸新守} · 地图势力={地图归属}",
                  成功 and 局后["县级覆写"].get("xicheng") == "蜀汉" and 上庸新守 < 上庸旧守 and 地图归属 == "蜀汉")
                # —— M4-A2 补给线三档修正与劫粮道断粮联动自检 ——
                上庸补给 = 局.游戏.大城补给状态("上庸")["状态"]
                洛阳参数 = 局.游戏.计算大城实战参数("洛阳", 10000)
                记(f"M4-A2 补给线联动：克西城后上庸={上庸补给} · 洛阳={洛阳参数['补给状态']}(禁围攻={not 洛阳参数['允许围攻']})",
                  上庸补给 == "畅通" and 洛阳参数["补给状态"] == "断绝" and not 洛阳参数["允许围攻"])
                局.游戏.情报["粮道情报"] = True
                劫成, 劫文 = 局.游戏.计谋_劫粮道("宛城")
                宛参数 = 局.游戏.计算大城实战参数("宛城", 10000)
                记(f"M4-A2 劫粮道断粮联动：宛城断粮 {宛参数['断粮剩余']} 回合 · 实战守军 {局.游戏.敌方城池['宛城']['守军']}→{宛参数['实战守军']}",
                  劫成 and 宛参数["断粮剩余"] == 2 and 宛参数["实战守军"] < 局.游戏.敌方城池["宛城"]["守军"])
                # —— M4-A3 战区 6 座核心雄关与据关阻滞/敌关阻扼及版本号升级自检 ——
                雄关 = 局.游戏.核心雄关状态()
                洛关 = 局.游戏.计算大城实战参数("洛阳", 10000)
                记(f"M4-A3 雄关实体化与版本升级：{局.游戏.游戏版本} · 6 座核心雄关 · 洛阳敌关阻扼={洛关['敌关阻扼']}",
                  局.游戏.游戏版本 == "v0.6.0" and len(雄关) == 6 and "虎牢关" in 洛关["敌关阻扼"] and "函谷关" in 洛关["敌关阻扼"])
                # —— M4-B 治国与民生系统（太守任命、新占区归顺与施政）自检 ——
                民前 = 局.局面().get("民生") or {}
                有西城治区 = any(x["名称"] == "西城" for x in (民前.get("治区列表") or []))
                任成, _ = 局.任命太守("成都", "诸葛亮")
                政成, _ = 局.颁布政令("兴修农桑", "成都")
                窗口.刷新()
                窗口.update()
                民后 = 局.局面().get("民生") or {}
                成都条 = next((x for x in (民后.get("治区列表") or []) if x["名称"] == "成都"), {})
                记(f"M4-B 治国与民生：西城入治={有西城治区} · 成都太守={成都条.get('太守')} · 农桑={成都条.get('农桑')} · 税粮=+{成都条.get('每回合税粮', 0)}",
                  有西城治区 and 任成 and 政成 and 成都条.get("太守") == "诸葛亮" and 成都条.get("农桑", 0) > 78 and 成都条.get("每回合税粮", 0) > 0)
                # —— M4-C 曹魏 / 孙吴独立可玩多阵营剧本自检 ——
                剧本清单 = 局.可用剧本()
                标识们 = {x["剧本标识"] for x in 剧本清单}
                窗口.新开局(问确认=False, 剧本标识="caowei_208_09")
                窗口.update()
                魏局 = 局.局面()
                魏前沿 = len(魏局.get("前沿县列表") or [])
                魏成都关 = 局.游戏.计算大城实战参数("成都", 10000)["敌关阻扼"]
                窗口.新开局(问确认=False, 剧本标识="sunwu_208_09")
                窗口.update()
                吴局 = 局.局面()
                吴前沿 = len(吴局.get("前沿县列表") or [])
                吴襄阳补 = 局.游戏.大城补给状态("襄阳")["状态"]
                记(f"M4-C 三阵营剧本：共 {len(剧本清单)} 套 · 曹魏(主目标={魏局['主目标城池']}/前沿{魏前沿}县/成都阻扼={魏成都关}) · 孙吴(主目标={吴局['主目标城池']}/前沿{吴前沿}县/襄阳={吴襄阳补})",
                  {"shuhan_208_09", "caowei_208_09", "sunwu_208_09"}.issubset(标识们)
                  and 魏局["玩家势力"] == "曹魏" and 魏局["主目标城池"] == "成都" and 魏前沿 >= 5 and "阳平关" in 魏成都关
                  and 吴局["玩家势力"] == "东吴" and 吴局["主目标城池"] == "洛阳" and 吴前沿 >= 8 and 吴襄阳补 == "前线可及")
                窗口.新开局(问确认=False, 剧本标识="shuhan_208_09")
                窗口.update()
                # —— M5-A 历史事件链、民生抉择与本局编年史自检 ——
                事初 = 局.局面().get("事件") or {}
                有秋汛 = any(e["事件id"] == "evt_common_refugee_autumn" for e in (事初.get("待决列表") or []))
                粮前 = 局.游戏.蜀汉["粮草"]
                决成, _ = 局.裁决事件("evt_common_refugee_autumn", "A")
                窗口.刷新()
                窗口.update()
                事后 = 局.局面().get("事件") or {}
                编年含秋汛 = any("秋汛流民潮" in x.get("标题", "") for x in (事后.get("编年史") or []))
                记(f"M5-A 历史事件与民生抉择：开局待决秋汛={有秋汛} · 赈济裁决={决成} · 粮草 {粮前}→{局.游戏.蜀汉['粮草']} · 编年史入录={编年含秋汛}",
                  有秋汛 and 决成 and 局.游戏.蜀汉["粮草"] == 粮前 - 10 and 编年含秋汛 and 事后.get("待决数量") == 0)
                # —— M5-B 战场视觉直觉化（前沿战线高亮、孙吴 5 城动态标牌、纯 Tk 国势走势图）自检 ——
                窗口.图谱.适应全图()
                窗口.update()
                战线项 = [x for x in 窗口.图谱.find_all() if "共边前沿战线" in 窗口.图谱.gettags(x)]
                窗口.图谱.设显示前沿战线(False)
                窗口.update()
                战线关 = [x for x in 窗口.图谱.find_all() if "共边前沿战线" in 窗口.图谱.gettags(x)]
                窗口.图谱.设显示前沿战线(True)
                窗口.新开局(问确认=False, 剧本标识="sunwu_208_09")
                局.询问回调 = lambda 提示="": "0"
                窗口.图谱.适应全图()
                窗口.update()
                建业位 = 窗口.图谱.城池屏幕位置("建业")
                建业命中 = 窗口.图谱.命中城池(*建业位) if 建业位 else None
                局.结束回合()
                窗口.刷新()
                窗口.update()
                折线项 = [x for x in 窗口.走势画布.find_all() if "走势折线" in 窗口.走势画布.gettags(x)]
                记(f"M5-B 视觉与直觉化：前沿战线={len(战线项)}段(关后{len(战线关)}) · 孙吴动态标牌建业命中={建业命中} · 国势折线={len(折线项)}条",
                  len(战线项) > 0 and len(战线关) == 0 and 建业命中 == "建业" and len(折线项) >= 2)
                # —— M5-C 人物功勋成长、政治集团与第二年代剧本（219-08 襄樊威震）自检 ——
                窗口.新开局(问确认=False, 剧本标识="shuhan_219_08")
                局.询问回调 = lambda 提示="": "0"
                窗口.update()
                襄局 = 局.局面()
                有水淹 = any(e["事件id"] == "evt_219_xiangfan_flood" for e in (襄局.get("事件") or {}).get("待决列表", []))
                调成, _ = 局.朝议调和()
                局.游戏.politics.记录功勋(局.游戏.政治状态, "关羽", 20)
                晋成, _ = 局.晋爵将领("关羽", "统御")
                关统 = 局.游戏.按姓名查找("关羽")["统御"]
                窗口.刷新()
                窗口.update()
                记(f"M5-C 人物政治与219年代：{襄局['日期']} · 水淹七军事件={有水淹} · 朝议={调成} · 关羽晋爵统御={关统} · 版本={局.游戏.游戏版本}",
                  襄局["日期"] == "建安二十四年八月" and 有水淹 and 调成 and 晋成 and 关统 == 10 and 局.游戏.游戏版本 == "v0.6.0")
                # —— M6-B 经济钱帛体系与三国特色兵种（无当飞军 / 虎豹骑 / 楼船水师）自检 ——
                窗口.新开局(问确认=False, 剧本标识="shuhan_208_09")
                局.询问回调 = lambda 提示="": "0"
                窗口.update()
                上庸初倍 = 局.游戏.计算大城实战参数("上庸", 10000)["甲械特军倍率"]
                编成, _ = 局.编练特军()
                上庸后倍 = 局.游戏.计算大城实战参数("上庸", 10000)["甲械特军倍率"]
                局.结束回合()
                籴前粮 = 局.游戏.蜀汉["粮草"]
                籴成, _ = 局.执行籴粮()
                籴后粮 = 局.游戏.蜀汉["粮草"]
                窗口.刷新()
                窗口.update()
                经表行 = len(窗口.经济克制表.get_children())
                记(f"M6-B 经济与特色兵种：无当飞军编练={编成} · 上庸倍率 {上庸初倍:.2f}→{上庸后倍:.2f} · 籴粮={籴成}({籴前粮}→{籴后粮}) · 克制表={经表行}城",
                  上庸初倍 == 1.0 and 编成 and 上庸后倍 > 1.05 and 籴成 and 籴后粮 > 籴前粮 and 经表行 >= 4)
                # —— M6-C 第三历史年代剧本（228-02 出师北伐）与 v0.6.0 升级自检 ——
                窗口.新开局(问确认=False, 剧本标识="shuhan_228_02")
                局.询问回调 = lambda 提示="": "0"
                窗口.update()
                北局 = 局.局面()
                有出师表 = any(e["事件id"] == "evt_228_chushibiao" for e in (北局.get("事件") or {}).get("待决列表", []))
                荆州归吴数 = sum(1 for v in (北局.get("县级覆写") or {}).values() if v == "东吴")
                记(f"M6-C 出师北伐228年代：{北局['日期']} · 出师表事件={有出师表} · 荆州归吴={荆州归吴数}县 · 固有城={len(北局['固有城池'])} · 版本={局.游戏.游戏版本}",
                  北局["日期"] == "建兴六年二月" and 有出师表 and 荆州归吴数 == 25 and "江陵" not in 北局["固有城池"] and 局.游戏.游戏版本 == "v0.6.0")
                窗口.新开局(问确认=False, 剧本标识="shuhan_208_09")
                局.询问回调 = lambda 提示="": "0"
                窗口.update()
        else:
            记("十三州共边地图运行包未载入：" + "；".join(窗口.共边问题[:1]), False)

        # —— 地图：数据 / 渲染 / 命中 ——
        记(f"地图数据已载入：{len(窗口.地图数据['州'])} 州 · "
          f"{len(窗口.地图数据['城池'])} 城池",
           窗口.地图数据 is not None and not 窗口.地图错误)
        if 窗口.图谱 is not None:
            窗口.图谱.居中战场()
            窗口.update()
            可见 = 窗口.图谱.可视城池()
            记(f"居中战场后可见城池：{len(可见)} / 10", len(可见) == 10)
            # 标签只在缩放足够时绘制（缩略视野下避免十个标签挤成一团）：
            # 这里先把缩放推到门槛之上，再检查标签的数量与不重叠。
            if 窗口.图谱.缩放 < 地图.地图画布.标签缩放门槛:
                窗口.图谱.缩放一步(4.8 / 窗口.图谱.缩放)
                窗口.update()
            框们 = list(窗口.图谱.标签矩形.values())
            重叠 = 0
            for i in range(len(框们)):
                for j in range(i + 1, len(框们)):
                    a1, b1, a2, b2 = 框们[i]
                    c1, d1, c2, d2 = 框们[j]
                    if not (a2 < c1 or a1 > c2 or b2 < d1 or b1 > d2):
                        重叠 += 1
            记(f"缩放 {窗口.图谱.缩放:.1f}× 下城池数据标签：{len(框们)} 个，重叠 {重叠} 处",
               len(框们) == 10 and 重叠 == 0)
            位置 = 窗口.图谱.城池屏幕位置("襄阳")
            记("地图点击命中城池（襄阳）",
               窗口.图谱.命中城池(*位置) == "襄阳")
            窗口.图谱.适应全图()
            窗口.update()
            宽, 高 = 窗口.图谱.winfo_width(), 窗口.图谱.winfo_height()
            越界 = [名 for 名 in ("成都", "江陵", "阆中", "汉中", "永安",
                               "襄阳", "樊城", "宛城", "上庸", "洛阳")
                  if not (0 <= 窗口.图谱.城池屏幕位置(名)[0] <= 宽
                          and 0 <= 窗口.图谱.城池屏幕位置(名)[1] <= 高)]
            记(f"适应全图后十城均在画布内（越界 {len(越界)} 座）", not 越界)

        # 真实存档目录可写性探针：确认打包后确实能在 exe 同级目录落盘存档
        # （只写一个探针文件并立即删除，不动玩家任何真实存档）
        真实目录 = 原目录()
        try:
            os.makedirs(真实目录, exist_ok=True)
            探针 = os.path.join(真实目录, "._可写性探针")
            with open(探针, "w", encoding="utf-8") as 文件:
                文件.write("probe")
            os.remove(探针)
            记(f"真实存档目录可写：{真实目录}", True)
        except OSError as 异常:
            记(f"真实存档目录不可写：{真实目录}（{异常}）", False)
        save_manager.默认存档目录 = 原目录
    except Exception as 异常:
        import traceback
        记(f"自检过程抛出异常：{异常!r}", False)
        结果行.append(traceback.format_exc())
    finally:
        if 窗口 is not None:
            窗口.destroy()
    return _写自检报告(结果行, 失败)


def _写自检报告(结果行, 失败):
    import tempfile
    路径 = os.path.join(tempfile.gettempdir(), 自检报告文件名)
    头部 = (f"《{项目名称}》图形界面自检报告\n"
          + "=" * 46 + "\n")
    尾部 = ("=" * 46 + "\n" + ("全部通过 ✅\n" if not 失败 else f"存在失败项 {len(失败)} 条 ❌\n"))
    try:
        with open(路径, "w", encoding="utf-8") as 文件:
            文件.write(头部 + "\n".join(结果行) + "\n" + 尾部)
    except OSError:
        pass
    try:                      # --windowed 打包时无控制台，这里能输出就输出
        print("\n".join(结果行))
    except Exception:
        pass
    return 0 if not 失败 else 1


if __name__ == "__main__":
    if "--自检" in sys.argv:
        raise SystemExit(自检())
    raise SystemExit(主函数())
