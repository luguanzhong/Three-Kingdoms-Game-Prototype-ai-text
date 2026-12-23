# 《九州经略》现代 Web 高精前端壳（`web_ui/`）

本目录为《九州经略》UI 重构后的现代 Web 高精实机版本，1:1 还原 Figma 双质感成品设计（黑金沙盘 HUD × 宣纸鎏金奏折），**运行期零第三方依赖**，底层规则 100% 直连现有 `src/游戏接口.py` 与引擎核心，不影响原有 Tkinter 界面与 `dist/九州经略.exe`。

## 启动方式

```powershell
E:\Python\python.exe web_ui\启动新界面.py
```

启动后将自动在默认浏览器打开 `http://127.0.0.1:8765`（可使用 `--port 8765 --no-browser` 自定义端口或不自动弹窗）。

## 静态素材溯源说明
- `static/map_195_relief.png`：由本工程自有商用合规数据包 `config/map_v2/208-09_core/`（Copernicus DEM GLO-30 + ESA WorldCover 2021 v200 + 195 县平滑共边弧段）离线 2× 超采样渲染。
- `static/event_han_river.jpg`：本项目定制生成的《水淹七军·汉水暴涨》水墨淡彩过渡事件插画（供 UI 重构实机演示与作品集使用）。
- `static/banner_jianmen.jpg`：本项目定制生成的《建安山河·剑阁雄关》暗金水墨横幅过渡题图（供 Screen 00 开局选剧本页使用）。
- `static/unit_wudang.jpg`、`static/unit_hubao.jpg`、`static/unit_louchuan.jpg`：本项目定制生成的三阵营特色兵种（蜀汉无当飞军 / 曹魏虎豹骑 / 东吴楼船水师）黑金工笔水墨过渡插画（供 Screen 04 府库与兵种演武界面使用）。
- `static/generals_command_bg.jpg`：本项目定制生成的《点将台·中军帅帐》暗金水墨氛围底图（供 Screen 05 名将谱详录卡使用）。
- `static/chronicle_shanshui.jpg`：本项目定制生成的《宣纸浅绛山水长卷》暖宣纸水墨题头画（供 Screen 06 九州史册卷轴头图使用）。
- `static/governance_banner.jpg`、`static/politics_court_bg.jpg`：本项目定制生成的《郡县农桑·阡陌水利》与《汉宫朝堂·廷议金殿》黑金水墨横幅（供 Screen 07 治国与民生及 Screen 08 朝堂议政界面使用）。
- `static/event_farming.jpg`、`static/event_chibi_wind.jpg`：本项目定制生成的《民生赈济·阡陌农桑》与《赤壁江风·艨艟火舟》暖宣纸浅绛水墨事件插画（与既有 `event_han_river.jpg`、`chronicle_shanshui.jpg`、`banner_jianmen.jpg` 共同覆盖 Screen 03 全部 15 条历史与民生奏折）。
- `static/portraits/{zhugeliang,zhangfei,weiyan,jiangwei,caocao,simayi,zhangliao,zhouyu,lusu,luxun}.jpg`：本项目定制生成的 10 位三国核心名将黑金水墨半身肖像（接入 Screen 05 名将谱、Screen 02 战前主将对峙栏与 Screen 06 名将功勋榜；其余副将自动回退古典阵营鎏金篆印）。
