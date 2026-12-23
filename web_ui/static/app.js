/* 《九州经略》现代 Web 高精前端控制器 — 全部规则 100% 委托给后端 src/游戏接口.py */
(() => {
  let SNAP = null; // { state, scenarios, scenario_cards, slots, logs, meta }
  let activeDrawer = null;
  let currentBattleTarget = null;
  let toastTimer = null;
  let selectedEra = "208-09";
  let selectedScenarioId = "shuhan_208_09";
  let selectedGeneralName = null;
  let activeChartMetric = "troops";
  let activeLedgerTab = "chronicle";
  let activeStrategyTab = "schemes";
  let currentFrontierCountyId = null;
  let alertExpanded = false;

  // ── 方向 2：名将黑金水墨半身肖像与历史事件宣纸专属插画映射 ──
  const PORTRAIT_MAP = {
    "诸葛亮": "/static/portraits/zhugeliang.jpg",
    "张飞": "/static/portraits/zhangfei.jpg",
    "魏延": "/static/portraits/weiyan.jpg",
    "姜维": "/static/portraits/jiangwei.jpg",
    "曹操": "/static/portraits/caocao.jpg",
    "司马懿": "/static/portraits/simayi.jpg",
    "张辽": "/static/portraits/zhangliao.jpg",
    "周瑜": "/static/portraits/zhouyu.jpg",
    "鲁肃": "/static/portraits/lusu.jpg",
    "陆逊": "/static/portraits/luxun.jpg",
  };

  const EVENT_ART_MAP = {
    "evt_219_xiangfan_flood": "/static/event_han_river.jpg",
    "evt_shuhan_chibi_wind": "/static/event_chibi_wind.jpg",
    "evt_219_white_robe_alert": "/static/event_chibi_wind.jpg",
    "evt_common_refugee_autumn": "/static/event_farming.jpg",
    "evt_common_winter_corvee": "/static/event_farming.jpg",
    "evt_common_new_county_gentry": "/static/event_farming.jpg",
    "evt_common_spring_plowing": "/static/event_farming.jpg",
    "evt_caowei_tuntian_decree": "/static/event_farming.jpg",
    "evt_caowei_jingbei_pacify": "/static/event_farming.jpg",
    "evt_sunwu_shanyue_pacify": "/static/event_farming.jpg",
    "evt_228_chushibiao": "/static/chronicle_shanshui.jpg",
    "evt_shuhan_yizhu_harmony": "/static/chronicle_shanshui.jpg",
    "evt_sunwu_jiangdong_gentry": "/static/chronicle_shanshui.jpg",
    "evt_228_jieting_choice": "/static/banner_jianmen.jpg",
    "evt_228_chencang_siege": "/static/banner_jianmen.jpg",
    "evt_219_wei_xuhuang_relief": "/static/unit_hubao.jpg",
    "evt_219_wei_caoren_fortify": "/static/event_han_river.jpg",
    "evt_219_wu_white_robe": "/static/event_chibi_wind.jpg",
    "evt_219_wu_pacify_jingzhou": "/static/event_farming.jpg",
    "evt_228_wei_mengda_blitz": "/static/banner_jianmen.jpg",
    "evt_228_wei_jieting_zhanghe": "/static/unit_hubao.jpg",
  };

  function renderPortraitSpan(name, baseClass) {
    const url = PORTRAIT_MAP[name];
    const ch = (name || "将")[0];
    if (url) {
      return `<span class="${baseClass} has-portrait" aria-hidden="true"><img src="${url}" alt="${esc(name)}" /></span>`;
    }
    return `<span class="${baseClass}" aria-hidden="true">${esc(ch)}</span>`;
  }

  function applyPortraitElement(el, name) {
    if (!el) return;
    const url = PORTRAIT_MAP[name];
    const ch = (name || "将")[0];
    if (url) {
      el.classList.add("has-portrait");
      el.innerHTML = `<img src="${url}" alt="${esc(name)}" />`;
    } else {
      el.classList.remove("has-portrait");
      el.textContent = ch;
    }
  }

  // ── 1. 原生 <dialog closedby="any"> 跨浏览器轻量点击背景关闭回退（Modern Web Guidance）──
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dlg) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dlg of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dlg.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, dlg); });
      dlg.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e, dlg)) dlg.close(); });
    }
  }

  // ── 2. 网络、古风微音效（零外部依赖 Web Audio）与书法过场反馈工具 ──
  const AncientAudio = (() => {
    let ctx = null;
    let muted = false;
    try { muted = localStorage.getItem("jiuzhou_muted") === "1"; } catch (_) {}

    function ensure() {
      if (muted) return null;
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      if (!ctx) ctx = new AC();
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      return ctx;
    }

    function play(kind) {
      const c = ensure();
      if (!c) return;
      const now = c.currentTime;
      try {
        if (kind === "click") {
          const osc = c.createOscillator();
          const gain = c.createGain();
          osc.type = "triangle";
          osc.frequency.setValueAtTime(520, now);
          osc.frequency.exponentialRampToValueAtTime(240, now + 0.045);
          gain.gain.setValueAtTime(0.06, now);
          gain.gain.exponentialRampToValueAtTime(0.001, now + 0.05);
          osc.connect(gain).connect(c.destination);
          osc.start(now);
          osc.stop(now + 0.055);
        } else if (kind === "seal") {
          const osc = c.createOscillator();
          const gain = c.createGain();
          osc.type = "sine";
          osc.frequency.setValueAtTime(195, now);
          osc.frequency.exponentialRampToValueAtTime(78, now + 0.14);
          gain.gain.setValueAtTime(0.14, now);
          gain.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
          osc.connect(gain).connect(c.destination);
          osc.start(now);
          osc.stop(now + 0.17);
        } else if (kind === "drum") {
          const osc = c.createOscillator();
          const gain = c.createGain();
          osc.type = "sine";
          osc.frequency.setValueAtTime(132, now);
          osc.frequency.exponentialRampToValueAtTime(48, now + 0.32);
          gain.gain.setValueAtTime(0.22, now);
          gain.gain.exponentialRampToValueAtTime(0.001, now + 0.36);
          osc.connect(gain).connect(c.destination);
          osc.start(now);
          osc.stop(now + 0.38);
        } else if (kind === "forge") {
          [523.25, 783.99, 1174.66].forEach((freq, i) => {
            const osc = c.createOscillator();
            const gain = c.createGain();
            osc.type = "sine";
            osc.frequency.setValueAtTime(freq, now + i * 0.03);
            gain.gain.setValueAtTime(0.06 / (i + 1), now + i * 0.03);
            gain.gain.exponentialRampToValueAtTime(0.0008, now + 0.38 + i * 0.05);
            osc.connect(gain).connect(c.destination);
            osc.start(now + i * 0.03);
            osc.stop(now + 0.45 + i * 0.05);
          });
        } else if (kind === "turn") {
          [293.66, 440.0].forEach((freq, i) => {
            const osc = c.createOscillator();
            const gain = c.createGain();
            osc.type = "triangle";
            osc.frequency.setValueAtTime(freq, now + i * 0.12);
            gain.gain.setValueAtTime(0.08, now + i * 0.12);
            gain.gain.exponentialRampToValueAtTime(0.0008, now + 0.55 + i * 0.14);
            osc.connect(gain).connect(c.destination);
            osc.start(now + i * 0.12);
            osc.stop(now + 0.72 + i * 0.14);
          });
        }
      } catch (_) {}
    }

    return {
      play,
      isMuted: () => muted,
      toggle() {
        muted = !muted;
        try { localStorage.setItem("jiuzhou_muted", muted ? "1" : "0"); } catch (_) {}
        if (!muted) play("click");
        return muted;
      },
    };
  })();

  const btnAudio = document.getElementById("btn-audio");
  function syncAudioBtn() {
    const m = AncientAudio.isMuted();
    btnAudio.textContent = m ? "静音" : "音效 开";
    btnAudio.setAttribute("aria-pressed", m ? "false" : "true");
    btnAudio.classList.toggle("is-muted", m);
  }
  syncAudioBtn();
  btnAudio.addEventListener("click", () => {
    AncientAudio.toggle();
    syncAudioBtn();
  });

  let ceremonyTimer = null;
  function showCeremony(title, sub = "", tone = "turn") {
    const el = document.getElementById("ceremony-banner");
    el.className = tone === "victory" ? "victory" : "";
    el.innerHTML = `<div class="cb-title">${esc(title)}</div>${sub ? `<div class="cb-sub">${esc(sub)}</div>` : ""}`;
    void el.offsetWidth;
    el.classList.add("show");
    clearTimeout(ceremonyTimer);
    ceremonyTimer = setTimeout(() => el.classList.remove("show"), 1850);
  }

  function showToast(msg, isErr = false) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.toggle("err", Boolean(isErr));
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 3600);
  }

  async function apiGet(url) {
    const res = await fetch(url, { cache: "no-store" });
    return res.json();
  }

  async function apiPost(url, payload = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (data.snapshot && data.snapshot.ok) {
      SNAP = data.snapshot;
      renderAll();
    }
    if (data.message) showToast(data.message, !data.ok);
    return data;
  }

  function esc(str) {
    return String(str ?? "").replace(/[&<>"']/g, (m) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[m]));
  }

  // ── 3. 全屏地图平滑缩放与拖拽漫游 ──
  const mapView = { scale: 1, tx: 0, ty: 0, dragging: false, sx: 0, sy: 0 };
  const viewportEl = document.getElementById("map-viewport");
  const stageEl = document.getElementById("map-stage");

  function applyMapTransform() {
    stageEl.style.transform = `translate(calc(-50% + ${mapView.tx}px), calc(-50% + ${mapView.ty}px)) scale(${mapView.scale})`;
  }
  function resetMapView() {
    mapView.scale = 1;
    mapView.tx = 0;
    mapView.ty = 0;
    applyMapTransform();
  }

  viewportEl.addEventListener("wheel", (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    mapView.scale = Math.max(0.85, Math.min(2.6, mapView.scale * factor));
    applyMapTransform();
  }, { passive: false });

  viewportEl.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".city-pin, .frontier-pin, .pass-pin")) return;
    mapView.dragging = true;
    mapView.sx = e.clientX - mapView.tx;
    mapView.sy = e.clientY - mapView.ty;
    viewportEl.classList.add("dragging");
  });
  window.addEventListener("pointermove", (e) => {
    if (!mapView.dragging) return;
    mapView.tx = Math.max(-720, Math.min(720, e.clientX - mapView.sx));
    mapView.ty = Math.max(-440, Math.min(440, e.clientY - mapView.sy));
    applyMapTransform();
  });
  window.addEventListener("pointerup", () => {
    mapView.dragging = false;
    viewportEl.classList.remove("dragging");
  });
  viewportEl.addEventListener("dblclick", (e) => {
    if (!e.target.closest(".city-pin")) resetMapView();
  });
  document.getElementById("btn-reset-view").addEventListener("click", resetMapView);

  // ── 4. 主 HUD 与地图标牌渲染 ──
  function factionColor(faction) {
    if (faction === "蜀汉") return "var(--faction-shu)";
    if (faction === "曹魏") return "var(--faction-wei)";
    if (faction === "东吴" || faction === "孙吴") return "var(--faction-wu)";
    return "var(--hud-border-gold)";
  }

  function renderHUD() {
    const st = SNAP.state;
    const shu = st["蜀汉"] || {};
    const eco = st["经济"] || {};
    const ev = st["事件"] || {};
    const player = st["玩家势力"] || "蜀汉";

    const crest = document.getElementById("hud-crest");
    crest.textContent = st["玩家称谓"] || player;
    crest.className = "faction-crest" + (player === "曹魏" ? " wei" : (player === "东吴" ? " wu" : ""));

    document.getElementById("hud-date").textContent = `${st["日期"]} · ${st["季节"]}`;
    document.getElementById("hud-turn").textContent = `${st["回合"]}/${st["总回合"]}`;

    document.getElementById("hud-troops").textContent = Number(shu["兵力"] || 0).toLocaleString();
    document.getElementById("tip-troops").title = `总兵力 ${Number(shu["兵力"] || 0).toLocaleString()} ｜ 有效兵力 ${Number(st["有效兵力"] || 0).toLocaleString()}（精锐 ${shu["精锐比例"] || 0}%）`;

    const grainEl = document.getElementById("hud-grain");
    grainEl.textContent = Number(shu["粮草"] || 0).toLocaleString();
    grainEl.className = "res-val" + ((shu["粮草"] || 0) < 35 ? " bad" : "");

    document.getElementById("hud-coin").textContent = Number(eco["钱帛"] || 0).toLocaleString();
    document.getElementById("tip-coin").title = `府库钱帛 ${eco["钱帛"] || 0} 贯（上回商税 +${eco["上回商税"] || 0} · ${eco["特军名称"] || ""} ${eco["特军营数"] || 0}/${eco["特军上限营数"] || 3}营）`;

    const moraleEl = document.getElementById("hud-morale");
    moraleEl.textContent = `${shu["民心"] ?? 100}%`;
    moraleEl.className = "res-val " + ((shu["民心"] ?? 100) >= 75 ? "good" : "warn");

    const pressEl = document.getElementById("hud-pressure");
    pressEl.textContent = String(shu["魏国压力"] ?? 0);
    pressEl.className = "res-val " + ((shu["魏国压力"] ?? 0) >= 70 ? "bad" : "warn");

    const pendingCount = Number(ev["待决数量"] || 0);
    document.getElementById("hud-memorial-count").textContent = String(pendingCount);
    document.getElementById("btn-memorial").classList.toggle("empty", pendingCount === 0);

    document.getElementById("hud-frontier-n").textContent = String((st["前沿县列表"] || []).length);

    const endBtn = document.getElementById("btn-end-turn");
    endBtn.disabled = Boolean(st["结局"]);
    endBtn.textContent = st["结局"] ? "本局已终" : "结束回合 →";

    const campBtn = document.getElementById("btn-campaign");
    campBtn.disabled = Boolean(st["结局"]) || Boolean(st["大事已用"]);
    campBtn.textContent = st["大事已用"] ? "大事已行" : "出征 · 推演";

    const stratBtn = document.getElementById("btn-strategy");
    if (stratBtn) {
      stratBtn.disabled = Boolean(st["结局"]);
    }

    const briefBtn = document.getElementById("btn-turn-brief");
    if (briefBtn) {
      briefBtn.hidden = !Boolean(SNAP && SNAP.last_turn_report);
    }

    const siegePill = document.getElementById("hud-siege-pill");
    const siege = st["围攻"];
    if (siegePill) {
      if (siege && siege["目标"]) {
        siegePill.hidden = false;
        document.getElementById("hud-siege-text").textContent =
          `围城进行中：${siege["领将"] || "我军"} 围攻「${siege["目标"]}」 · 剩 ${siege["剩余"]} 旬破城`;
      } else {
        siegePill.hidden = true;
      }
    }
  }

  function renderCities() {
    const st = SNAP.state;
    const layer = document.getElementById("city-layer");
    layer.innerHTML = "";
    const player = st["玩家势力"] || "蜀汉";
    const siegeTarget = st["围攻"] ? st["围攻"]["目标"] : null;

    // 己方固有城池 + 己方驻防城池（合并去重，确保成都/汉中/阆中/江陵/永安等全部清晰落位）
    const drawnHome = new Set();
    const homeMap = new Map((st["蜀汉城池"] || []).map((c) => [c["城池"], c]));
    const allHomeNames = [...new Set([...(st["固有城池"] || []), ...homeMap.keys()])];
    const cityCoords = SNAP.meta?.city_coords || {};
    for (const name of allHomeNames) {
      const c = homeMap.get(name);
      const coord = c?.["坐标"] || cityCoords[name];
      if (!coord || drawnHome.has(name)) continue;
      drawnHome.add(name);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "city-pin";
      btn.style.left = `${coord[0]}%`;
      btn.style.top = `${coord[1]}%`;
      btn.style.setProperty("--pin-color", factionColor(player));
      const detail = c ? `驻军 ${c["兵力"]} · 驻将：${c["将领"]}` : "己方核心治所";
      btn.title = `${name}（${player} · ${detail}）— 点击管理将领与治区`;
      btn.innerHTML = `<span class="dot"></span><span>${esc(name)}</span>`;
      btn.addEventListener("click", () => openDrawer("generals"));
      layer.appendChild(btn);
    }

    // 敌方/前线城池（已攻克则去旧守军数字、显“已克”绿标）
    for (const c of st["敌方城池"] || []) {
      if (!c["坐标"]) continue;
      const isMine = c["归属"] === player;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "city-pin" + (!isMine && c["可攻"] ? " attackable" : "") + (siegeTarget === c["城池"] ? " sieged" : "");
      btn.style.left = `${c["坐标"][0]}%`;
      btn.style.top = `${c["坐标"][1]}%`;
      btn.style.setProperty("--pin-color", factionColor(c["归属"]));
      const intelBadges = (!isMine && Array.isArray(c["情报标签"]) && c["情报标签"].length)
        ? `<span class="city-intel-row">${c["情报标签"].map((b) => `<span class="intel-badge ${esc(b.tone)}">${esc(b.text)}</span>`).join("")}</span>`
        : "";
      const intelNote = (!isMine && Array.isArray(c["情报标签"]) && c["情报标签"].length)
        ? ` · 军情：${c["情报标签"].map((b) => b.text).join("/")}`
        : "";
      btn.title = isMine
        ? `${c["城池"]}（已归${player}）`
        : `${c["城池"]}（${c["归属"]} · 守军 ${c["守军"]} · 补给：${c["补给状态"]}${intelNote}）— 点击展开战前沙盘推演`;
      const rightTag = isMine
        ? `<span class="garrison" style="color:var(--status-victory)">已克</span>`
        : `<span class="garrison">${Number(c["守军"]).toLocaleString()}</span>`;
      btn.innerHTML = `${intelBadges}<span class="dot"></span><span>${esc(c["城池"])}</span>${rightTag}`;
      btn.dataset.city = c["城池"];
      btn.addEventListener("click", () => {
        AncientAudio.play("click");
        if (isMine) openDrawer("governance");
        else openBattleModal(c["城池"]);
      });
      if (!isMine) {
        btn.addEventListener("pointerenter", () => showMarchRoute(c));
        btn.addEventListener("focus", () => showMarchRoute(c));
        btn.addEventListener("pointerleave", clearMarchRoute);
        btn.addEventListener("blur", clearMarchRoute);
      }
      layer.appendChild(btn);
    }
  }

  // ── 4B. 六大雄关落图 + 悬停动态行军/补给弧线箭矢 ──
  function renderPasses() {
    if (!SNAP) return;
    const st = SNAP.state;
    const player = st["玩家势力"] || "蜀汉";
    const coords = (SNAP.meta && SNAP.meta.pass_coords) || {};
    const layer = document.getElementById("pass-layer");
    if (!layer) return;
    layer.innerHTML = "";

    for (const g of (st["核心雄关"] || [])) {
      const xy = coords[g["pass_id"]];
      if (!xy) continue;
      const owner = g["归属"] || "群雄";
      const cls = owner === player ? "own" : (owner === "曹魏" ? "wei" : (owner === "东吴" ? "wu" : (owner === "群雄" ? "" : "enemy")));
      const shortName = (g["名称"] || "").split("·")[0];
      const el = document.createElement("div");
      el.className = `pass-pin ${cls}`;
      el.dataset.pass = g["pass_id"];
      el.style.left = `${xy[0]}%`;
      el.style.top = `${xy[1]}%`;
      el.title = `${g["名称"]}（${g["所在县名"] || ""}）· 归属：${owner} · 守御：${(g["守御战区"] || []).join("/") || "要冲"}`;
      el.innerHTML = `<span class="pass-diamond" aria-hidden="true"></span><span class="pass-name">${esc(shortName)}</span>`;
      layer.appendChild(el);
    }
  }

  // ── 4C. 实时县域疆域着色 + 前沿县剑锋标牌 + 偏师夺县推演弹窗 ──
  const dlgFrontierRaid = document.getElementById("dlg-frontier-raid");

  function renderFrontierOverlay() {
    if (!SNAP) return;
    const st = SNAP.state;
    const svg = document.getElementById("map-territory-svg");
    const layer = document.getElementById("frontier-layer");
    if (!svg || !layer) return;

    const fillMap = {
      "蜀汉": "rgba(45, 138, 100, 0.44)",
      "曹魏": "rgba(59, 105, 184, 0.42)",
      "东吴": "rgba(200, 88, 56, 0.40)",
    };

    const capturedPolys = (st["已占县多边形"] || []).map((p) => {
      const fill = fillMap[p["归属"]] || "rgba(138, 117, 84, 0.35)";
      return `<polygon class="captured-poly" data-cid="${esc(p["entity_id"])}" points="${p["svg_poly"]}" fill="${fill}" />`;
    }).join("");

    const frontiers = st["前沿县列表"] || [];
    const frontierPolys = frontiers.filter((f) => f["svg_poly"]).map((f) =>
      `<polygon class="frontier-poly" data-fcid="${esc(f["entity_id"])}" points="${f["svg_poly"]}" />`
    ).join("");
    svg.innerHTML = capturedPolys + frontierPolys;

    const used = Boolean(st["本回合已攻前沿县"]) || Boolean(st["结局"]);
    layer.innerHTML = "";
    for (const f of frontiers) {
      if (!f["坐标"]) continue;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `frontier-pin ${used ? "used" : ""}`;
      btn.dataset.fcid = f["entity_id"];
      btn.style.left = `${f["坐标"][0]}%`;
      btn.style.top = `${f["坐标"][1]}%`;
      const terr = f["河谷走廊"] ? "河谷走廊" : `山道 ${f["最小坡度"]}°`;
      const linkNote = f["关联大城"] ? ` · 克复削弱「${f["关联大城"]}」` : "";
      btn.title = `前沿县「${f["县名"]}」（${f["郡名"]}·${terr}·守备 ${f["守备值"]}${linkNote}）— 点击偏师推演`;
      const label = (f["关联大城"] && f["县名"] === f["关联大城"]) ? `${f["县名"]}县` : f["县名"];
      btn.innerHTML = `<span class="fpin-sword" aria-hidden="true">⚔</span><span>${esc(label)}</span>`;

      const setHover = (on) => {
        const poly = svg.querySelector(`polygon[data-fcid="${CSS.escape(f["entity_id"])}"]`);
        if (poly) poly.classList.toggle("hovered", on);
      };
      btn.addEventListener("pointerenter", () => setHover(true));
      btn.addEventListener("focus", () => setHover(true));
      btn.addEventListener("pointerleave", () => setHover(false));
      btn.addEventListener("blur", () => setHover(false));
      btn.addEventListener("click", () => {
        AncientAudio.play("click");
        openFrontierRaidModal(f["entity_id"]);
      });
      layer.appendChild(btn);
    }
  }

  async function openFrontierRaidModal(countyId, generalName = null) {
    if (!countyId) return;
    currentFrontierCountyId = countyId;
    const qs = new URLSearchParams({ county_id: countyId });
    if (generalName) qs.set("general", generalName);
    const data = await apiGet(`/api/frontier_preview?${qs.toString()}`);
    if (!data.ok || !data.preview) {
      showToast(data.message || "无法获取该前沿县偏师推演。", true);
      return;
    }
    const p = data.preview;
    document.getElementById("fraid-title").textContent = `偏师夺县 · ${p.county_name}`;
    document.getElementById("fraid-region").textContent = `${p.commandery} · ${p.province}`;
    document.getElementById("fraid-terrain").textContent = p.corridor ? "河谷走廊（易攻）" : `山道 ${p.slope}°`;

    const verdict = document.getElementById("fraid-verdict");
    verdict.textContent = p.can_conquer ? "偏师可克" : "兵力不足";
    verdict.className = "verdict-seal" + (p.can_conquer ? "" : " danger");

    const genSel = document.getElementById("fraid-general-select");
    genSel.innerHTML = (p.available_generals || []).map((g) =>
      `<option value="${esc(g["姓名"])}" ${g["姓名"] === p.selected_general ? "selected" : ""}>${esc(g["姓名"])} (统${g["统御"]})</option>`
    ).join("");

    document.getElementById("fraid-atk-num").textContent = Number(p.detachment_power || 0).toLocaleString();
    document.getElementById("fraid-atk-note").innerHTML = `<span class="tag-chip gold">${esc(p.note || "确定性偏师判定")}</span>`;

    document.getElementById("fraid-def-label").textContent = `${p.owner} · 县域守备`;
    document.getElementById("fraid-def-num").textContent = Number(p.defense || 0).toLocaleString();
    document.getElementById("fraid-def-note").innerHTML = p.linked_city
      ? `<span class="tag-chip good">克复削弱「${esc(p.linked_city)}」并拓展补给</span>`
      : `<span class="tag-chip">拓展前线补给通道</span>`;

    document.getElementById("fraid-loss").textContent = `-${Number(p.est_loss || 0).toLocaleString()}`;
    document.getElementById("fraid-grain").textContent = `-${Number(p.grain_cost || 0)}`;

    const goBtn = document.getElementById("btn-fraid-go");
    const dis = p.used_this_turn || p.ended || !p.can_conquer;
    goBtn.disabled = dis;
    goBtn.textContent = p.used_this_turn ? "本回合已攻前沿县" : (p.can_conquer ? `偏师攻略${p.county_name}` : "兵力尚不足克县");

    if (!dlgFrontierRaid.open) dlgFrontierRaid.showModal();
  }

  document.getElementById("fraid-general-select").addEventListener("change", (e) => {
    openFrontierRaidModal(currentFrontierCountyId, e.target.value);
  });
  document.getElementById("btn-fraid-cancel").addEventListener("click", () => dlgFrontierRaid.close());
  document.getElementById("btn-fraid-go").addEventListener("click", async () => {
    if (!currentFrontierCountyId) return;
    const general = document.getElementById("fraid-general-select").value;
    const titleTxt = document.getElementById("fraid-title").textContent.replace("偏师夺县 · ", "");
    AncientAudio.play("drum");
    const res = await apiPost("/api/action/frontier", { county_id: currentFrontierCountyId, general });
    if (res.ok) {
      dlgFrontierRaid.close();
      showCeremony(`偏师捷报 · 克复${titleTxt}`, `${general || "偏师"}夺县开道，疆域新拓`, "victory");
    }
  });

  function clearMarchRoute() {
    const svg = document.getElementById("map-tactical-svg");
    if (svg) svg.innerHTML = "";
  }

  function showMarchRoute(enemyCity) {
    if (!SNAP || !enemyCity || !enemyCity["坐标"]) return;
    const svg = document.getElementById("map-tactical-svg");
    if (!svg) return;
    const st = SNAP.state;
    const player = st["玩家势力"] || "蜀汉";
    const allCoords = (SNAP.meta && SNAP.meta.city_coords) || {};

    const friendly = new Set(st["固有城池"] || []);
    for (const c of (st["蜀汉城池"] || [])) friendly.add(c["城池"]);
    for (const c of (st["敌方城池"] || [])) {
      if (c["归属"] === player) friendly.add(c["城池"]);
    }

    const tx = enemyCity["坐标"][0] * 19.2;
    const ty = enemyCity["坐标"][1] * 10.8;
    let bestName = null;
    let bestCoord = null;
    let bestDist = Infinity;
    for (const fn of friendly) {
      const fc = allCoords[fn];
      if (!fc) continue;
      const fx = fc[0] * 19.2;
      const fy = fc[1] * 10.8;
      const d = Math.hypot(tx - fx, ty - fy);
      if (d > 8 && d < bestDist) {
        bestDist = d;
        bestName = fn;
        bestCoord = [fx, fy];
      }
    }
    if (!bestCoord) return;

    const [sx, sy] = bestCoord;
    const mx = (sx + tx) * 0.5;
    const my = (sy + ty) * 0.5;
    const dx = tx - sx;
    const dy = ty - sy;
    const len = Math.max(1, Math.hypot(dx, dy));
    const bend = Math.min(82, Math.max(28, len * 0.22));
    const cx = mx - (dy / len) * bend * (dx >= 0 ? 1 : -1);
    const cy = my + (dx / len) * bend * (dx >= 0 ? 1 : -1) - 18;

    const blocked = (enemyCity["敌关阻扼"] && enemyCity["敌关阻扼"].length > 0) || enemyCity["补给状态"] === "断绝";
    const strokeClr = blocked ? "#e06452" : (enemyCity["可攻"] ? "#faeaac" : "#a89878");
    const statusTxt = (enemyCity["敌关阻扼"] && enemyCity["敌关阻扼"].length)
      ? `敌关阻扼：${enemyCity["敌关阻扼"].map((x) => x.split("·")[0]).join("·")}`
      : (enemyCity["补给状态"] || "前线可及");
    const labelText = `${bestName} → ${enemyCity["城池"]} · ${statusTxt}`;
    const pillW = Math.max(176, labelText.length * 13 + 26);
    const lx = 0.25 * sx + 0.5 * cx + 0.25 * tx;
    const ly = (0.25 * sy + 0.5 * cy + 0.25 * ty) - 16;

    svg.innerHTML = `
      <defs>
        <marker id="march-head" markerWidth="10" markerHeight="10" refX="7" refY="5" orient="auto">
          <path d="M1,1 L9,5 L1,9 L3,5 Z" fill="${strokeClr}" />
        </marker>
      </defs>
      <path class="march-arc-glow" d="M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${tx.toFixed(1)} ${ty.toFixed(1)}" stroke="${strokeClr}" stroke-width="8" />
      <path class="march-arc" d="M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${tx.toFixed(1)} ${ty.toFixed(1)}" stroke="${strokeClr}" stroke-width="3" marker-end="url(#march-head)" />
      <circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="5.5" fill="#14171d" stroke="${strokeClr}" stroke-width="2.4" />
      <g transform="translate(${lx.toFixed(1)}, ${ly.toFixed(1)})">
        <rect x="${(-pillW / 2).toFixed(1)}" y="-14" width="${pillW}" height="28" rx="5" fill="rgba(14,17,22,0.92)" stroke="${strokeClr}" stroke-width="1.2" />
        <text x="0" y="4" text-anchor="middle" fill="${blocked ? "#f8b4a8" : "#faeaac"}" font-family="Noto Sans SC, sans-serif" font-size="13" font-weight="600">${esc(labelText)}</text>
      </g>
    `;
  }

  // ── 5. Modal 1: 战前攻城推演对比卡 ──
  const dlgBattle = document.getElementById("dlg-battle");

  async function openBattleModal(targetCity = null, selectedGeneral = null) {
    const enemies = (SNAP.state["敌方城池"] || []).filter((c) => c["归属"] !== SNAP.state["玩家势力"]);
    const target = targetCity || (enemies.find((c) => c["可攻"]) || enemies[0] || (SNAP.state["敌方城池"] || [])[0])?.["城池"];
    if (!target) {
      showToast("当前战区已无敌方城池可攻！", false);
      return;
    }
    currentBattleTarget = target;
    const qs = new URLSearchParams({ target });
    if (selectedGeneral) qs.set("general", selectedGeneral);
    const data = await apiGet(`/api/battle_preview?${qs.toString()}`);
    if (!data.ok) {
      showToast(data.message || "无法获取战前推演", true);
      return;
    }
    renderBattlePreview(data.preview);
    if (!dlgBattle.open) dlgBattle.showModal();
  }

  function renderBattlePreview(p) {
    document.getElementById("battle-title").textContent = `攻打 · ${p.target}`;
    document.getElementById("battle-terrain").textContent = p.terrain;

    const targetSel = document.getElementById("battle-target-select");
    targetSel.innerHTML = (SNAP.state["敌方城池"] || []).map((c) => {
      const tag = c["归属"] === SNAP.state["玩家势力"] ? "已克" : (c["可攻"] ? "可攻" : "未通");
      return `<option value="${esc(c["城池"])}" ${c["城池"] === p.target ? "selected" : ""}>${esc(c["城池"])} (${tag})</option>`;
    }).join("");

    const verdictEl = document.getElementById("battle-verdict");
    verdictEl.textContent = p.verdict;
    verdictEl.className = "verdict-seal" + (p.verdict_tone === "victory" ? "" : ` ${p.verdict_tone}`);

    document.getElementById("battle-ratio-fill").style.width = `${p.power_ratio_pct}%`;
    document.getElementById("battle-ratio-diamond").style.left = `${p.power_ratio_pct}%`;

    document.getElementById("battle-atk-label").textContent = `${SNAP.state["玩家称谓"] || "我方"}主将`;
    applyPortraitElement(document.getElementById("battle-atk-avatar"), p.selected_general);
    const genSel = document.getElementById("battle-general-select");
    genSel.innerHTML = (p.available_generals || []).map((g) =>
      `<option value="${esc(g["姓名"])}" ${g["姓名"] === p.selected_general ? "selected" : ""}>${esc(g["姓名"])} (统${g["统御"]})</option>`
    ).join("");

    document.getElementById("battle-atk-num").textContent = Number(p.attacker_power).toLocaleString();
    const atkChips = [];
    const supTone = p.supply_status === "畅通" ? "good" : (p.supply_status === "断绝" ? "bad" : "warn");
    atkChips.push(`<span class="tag-chip ${supTone}">补给：${esc(p.supply_status)}</span>`);
    if (p.army_note) {
      atkChips.push(`<span class="tag-chip gold">${esc(p.army_note)}</span>`);
    } else {
      atkChips.push(`<span class="tag-chip">常规编组 ×1.00</span>`);
    }
    document.getElementById("battle-atk-chips").innerHTML = atkChips.join("");

    document.getElementById("battle-def-label").textContent = `${p.owner} · ${p.defender_general}`;
    applyPortraitElement(document.getElementById("battle-def-avatar"), p.defender_general);
    document.getElementById("battle-def-num").textContent = Number(p.defender_power).toLocaleString();
    const defChips = [];
    if (p.grain_cut_left > 0) defChips.push(`<span class="tag-chip warn">断粮 ${p.grain_cut_left} 回合 (-20%)</span>`);
    if ((p.enemy_passes || []).length > 0) {
      defChips.push(`<span class="tag-chip bad">敌关阻扼：${esc(p.enemy_passes.join("/"))} (+15%)</span>`);
    } else {
      defChips.push(`<span class="tag-chip">无雄关阻扼</span>`);
    }
    if (p.defender_power < p.raw_defender_power) {
      defChips.push(`<span class="tag-chip good">原守军 ${p.raw_defender_power.toLocaleString()}</span>`);
    }
    document.getElementById("battle-def-chips").innerHTML = defChips.join("");

    document.getElementById("battle-loss").textContent = p.can_assault ? `-${p.est_loss.toLocaleString()}` : "—";
    document.getElementById("battle-grain").textContent = String(p.extra_grain);

    const goBtn = document.getElementById("btn-battle-go");
    const raidBBtn = document.getElementById("btn-battle-raid-b");
    const playable = p.can_attack_now && (p.can_assault || p.can_siege || p.can_raid) && Boolean(p.selected_general);
    goBtn.disabled = !playable;
    raidBBtn.hidden = true;
    raidBBtn.disabled = true;

    if (p.siege_busy && p.active_siege) {
      goBtn.textContent = `已有围攻（${p.active_siege["目标"]}剩${p.active_siege["剩余"]}旬）`;
    } else if (p.can_assault) {
      goBtn.textContent = p.major_used ? "本回合大事已用" : `发兵强攻${p.target}`;
    } else if (p.can_siege) {
      goBtn.textContent = p.major_used ? "本回合大事已用" : `开始围攻${p.target} (${p.siege_turns}旬)`;
    } else if (p.can_raid && p.in_target_list) {
      goBtn.textContent = p.major_used ? "本回合大事已用" : "死士突袭 · 弃卒保将 (A)";
      raidBBtn.hidden = false;
      raidBBtn.disabled = !playable;
      raidBBtn.textContent = "死士突袭 · 主将殉国 (B)";
    } else {
      goBtn.textContent = p.verdict;
    }
  }

  async function executeBattleAction(raidChoice = "A") {
    const gen = document.getElementById("battle-general-select").value;
    const targetName = currentBattleTarget;
    AncientAudio.play("drum");
    clearMarchRoute();
    const res = await apiPost("/api/action/attack", { target: targetName, general: gen, raid_choice: raidChoice });
    if (res.ok) {
      dlgBattle.close();
      const player = SNAP?.state?.["玩家势力"] || "蜀汉";
      const captured = (SNAP?.state?.["敌方城池"] || []).some((c) => c["城池"] === targetName && c["归属"] === player);
      const siege = SNAP?.state?.["围攻"];
      if (captured) {
        showCeremony(`大捷 · 克复${targetName}`, `${gen || "三军"}用命，旌旗易帜`, "victory");
      } else if (siege && siege["目标"] === targetName) {
        showCeremony(`合围 · 围攻${targetName}`, `${gen || "我军"}筑垒围城，${siege["剩余"]} 旬后破城`, "turn");
      }
    }
  }

  document.getElementById("battle-target-select").addEventListener("change", (e) => {
    openBattleModal(e.target.value, document.getElementById("battle-general-select").value);
  });
  document.getElementById("battle-general-select").addEventListener("change", (e) => {
    openBattleModal(currentBattleTarget, e.target.value);
  });
  document.getElementById("btn-battle-cancel").addEventListener("click", () => dlgBattle.close());
  document.getElementById("btn-battle-go").addEventListener("click", () => executeBattleAction("A"));
  document.getElementById("btn-battle-raid-b").addEventListener("click", () => executeBattleAction("B"));

  // ── 6. Modal 2: 宣纸历史事件奏折弹窗 ──
  const dlgMemorial = document.getElementById("dlg-memorial");

  function openMemorialModal() {
    const ev = SNAP.state["事件"] || {};
    const list = ev["待决列表"] || [];
    if (!list.length) {
      showToast("当前暂无待批奏折，推进回合或攻克新县后将自动呈报。", false);
      return;
    }
    const cur = list[0];
    document.getElementById("memorial-date").textContent = `${SNAP.state["日期"]} · ${cur["类别"] || "军机奏议"}`;
    document.getElementById("memorial-title").textContent = cur["标题"] || "军机急奏";
    document.getElementById("memorial-body").textContent = cur["正文"] || "";
    const artEl = document.getElementById("memorial-art");
    if (artEl) {
      artEl.src = EVENT_ART_MAP[cur["事件id"]] || "/static/event_han_river.jpg";
      artEl.alt = `${cur["标题"] || "水墨事件"}插画`;
    }

    const wrap = document.getElementById("memorial-choices");
    wrap.innerHTML = (cur["选项"] || []).map((opt) => {
      const pills = formatOptionDeltas(opt["效果"] || {}, opt["说明"] || "");
      return `
        <div class="choice-card">
          <div>
            <div class="choice-title">${esc(opt["键"])} · ${esc(opt["标题"])}</div>
            <div class="chip-row">${pills}</div>
          </div>
          <button type="button" class="btn-scroll-seal" data-ev="${esc(cur["事件id"])}" data-choice="${esc(opt["键"])}">准奏</button>
        </div>
      `;
    }).join("");

    for (const btn of wrap.querySelectorAll("button[data-ev]")) {
      btn.addEventListener("click", async () => {
        AncientAudio.play("seal");
        const res = await apiPost("/api/action/event", { event_id: btn.dataset.ev, choice: btn.dataset.choice });
        if (res.ok) {
          const remain = (SNAP.state["事件"]?.["待决列表"] || []).length;
          if (remain > 0) openMemorialModal();
          else dlgMemorial.close();
        }
      });
    }
    if (!dlgMemorial.open) dlgMemorial.showModal();
  }

  function formatOptionDeltas(eff, fallbackNote) {
    const chips = [];
    const nameMap = {
      "兵力": "兵", "粮草": "粮", "民心": "民心", "精锐比例": "精锐%",
      "魏国压力": "魏压", "东吴好感": "东吴好感", "东吴观望": "东吴观望",
      "首都人口": "人口", "首都农桑": "农桑", "全境归顺": "全境归顺",
    };
    for (const [k, v] of Object.entries(eff)) {
      if (typeof v === "number" && v !== 0) {
        const label = nameMap[k] || k;
        const sign = v > 0 ? "+" : "";
        const isGood = (k === "魏国压力" || k === "东吴观望") ? (v < 0) : (v > 0);
        chips.push(`<span class="delta-pill ${isGood ? "pos" : "neg"}">${esc(label)} ${sign}${v.toLocaleString()}</span>`);
      } else if (typeof v === "boolean" && v) {
        chips.push(`<span class="delta-pill pos">获${esc(k)}</span>`);
      }
    }
    if (!chips.length && fallbackNote) {
      chips.push(`<span class="delta-pill">${esc(fallbackNote)}</span>`);
    }
    return chips.join("");
  }

  document.getElementById("btn-memorial").addEventListener("click", openMemorialModal);
  document.getElementById("btn-memorial-close").addEventListener("click", () => dlgMemorial.close());

  // ── 7A. Modal 3A: Screen 04 府库 · 军械工坊与三国特色兵种（专属高保真弹窗） ──
  const dlgTreasury = document.getElementById("dlg-treasury");
  const UNIT_ART_MAP = {
    "蜀汉": "/static/unit_wudang.jpg",
    "曹魏": "/static/unit_hubao.jpg",
    "东吴": "/static/unit_louchuan.jpg",
  };
  const BATTALION_NAMES = ["第一营", "第二营", "第三营"];

  function openTreasuryModal() {
    if (!SNAP) return;
    if (dlgDrawer.open) dlgDrawer.close();
    if (dlgGenerals.open) dlgGenerals.close();
    if (dlgChronicle.open) dlgChronicle.close();
    if (dlgGovernance.open) dlgGovernance.close();
    if (dlgPolitics.open) dlgPolitics.close();
    if (dlgStrategy.open) dlgStrategy.close();
    for (const b of document.querySelectorAll(".dock-btn")) {
      b.classList.toggle("active", b.dataset.drawer === "economy");
    }
    renderTreasuryModal();
    if (!dlgTreasury.open) dlgTreasury.showModal();
  }

  dlgTreasury.addEventListener("close", () => {
    for (const b of document.querySelectorAll(".dock-btn")) {
      if (b.dataset.drawer === "economy") b.classList.remove("active");
    }
  });
  document.getElementById("btn-treasury-close").addEventListener("click", () => dlgTreasury.close());

  function renderTreasuryModal() {
    if (!SNAP) return;
    const st = SNAP.state;
    const e = st["经济"] || {};
    const cat = (SNAP.meta && SNAP.meta.economy_catalog) || {};
    const faction = e["阵营"] || st["玩家势力"] || "蜀汉";
    const dis = Boolean(e["本回合已行商"]) || Boolean(st["结局"]);
    const coins = Number(e["钱帛"] || 0);
    const grain = Number((st["蜀汉"] || {})["粮草"] || 0);
    const batCur = Number(e["特军营数"] || 0);
    const batMax = Number(e["特军上限营数"] || 3);
    const armLv = Number(e["甲械等级"] || 0);

    const fPill = document.getElementById("treasury-faction-pill");
    fPill.textContent = st["日期"] ? `${faction} · ${st["日期"]}` : faction;
    fPill.dataset.faction = faction;

    document.getElementById("treasury-coins").textContent = `${coins.toLocaleString()} 贯`;
    const baseTax = Number((cat.base_tax || {})[faction] || 20);
    const shownTax = Number(e["上回商税"] || 0) || baseTax;
    document.getElementById("treasury-tax").textContent = `+${shownTax} 商税/回`;

    const turnBadge = document.getElementById("treasury-turn-badge");
    turnBadge.textContent = st["结局"] ? "战局已终" : (e["本回合已行商"] ? "本回合已行商" : "本回合可施令");
    turnBadge.classList.toggle("used", dis);

    // 左栏：特色兵种演武卡
    const unitCard = document.getElementById("treasury-unit-card");
    unitCard.dataset.faction = faction;
    const artEl = document.getElementById("treasury-unit-art");
    const targetArt = UNIT_ART_MAP[faction] || UNIT_ART_MAP["蜀汉"];
    if (!artEl.getAttribute("src") || !artEl.getAttribute("src").endsWith(targetArt)) {
      artEl.src = targetArt;
    }
    artEl.alt = `${faction} · ${e["特军名称"] || "特色兵种"}水墨插画`;

    document.getElementById("treasury-unit-terrain").textContent = `▲ 克制${e["特军优势地形"] || "山地"}`;
    document.getElementById("treasury-unit-name").textContent = e["特军名称"] || "无当飞军";
    document.getElementById("treasury-unit-desc").textContent = e["特军定位"] || "";
    document.getElementById("treasury-unit-count").textContent = `${batCur} / ${batMax} 营`;

    const uProg = document.getElementById("treasury-unit-progress");
    uProg.max = batMax;
    uProg.value = batCur;

    document.getElementById("treasury-battalion-slots").innerHTML = Array.from({ length: batMax }, (_, i) => {
      const active = i < batCur;
      return `
        <div class="bat-slot ${active ? "active" : ""}">
          <div class="bn">${BATTALION_NAMES[i] || `第${i + 1}营`}</div>
          <div class="bs">${active ? "已编练 · 整装" : "空缺 · 待募"}</div>
        </div>
      `;
    }).join("");

    const uSpec = (cat.special_units || {})[faction] || {};
    const advPct = Math.round(Number(uSpec["优势大城每营战力加成"] || 0.06) * 100);
    const regPct = Math.round(Number(uSpec["常规大城每营战力加成"] || 0.02) * 100);
    const slopePct = Math.round(Number(uSpec["前沿县坡度每营减免"] || 0) * 100);
    const lossPct = Math.round(Number(uSpec["每营强攻减损"] || 0) * 100);
    const frontAdvPct = Math.round(Number(uSpec["前沿县优势每营战力加成"] || 0.05) * 100);
    let traitChip = { k: "前沿优势", v: `+${frontAdvPct}% / 营`, hi: true };
    if (slopePct > 0) traitChip = { k: "前沿破险减坡", v: `-${slopePct}% / 营`, hi: true };
    else if (lossPct > 0) traitChip = { k: "强攻减损", v: `-${lossPct}% / 营`, hi: true };

    const bonusChips = [
      { k: `${e["特军优势地形"] || "优势"}大城`, v: `+${advPct}% / 营`, hi: true },
      traitChip,
      { k: "常规大城", v: `+${regPct}% / 营`, hi: false },
    ];
    document.getElementById("treasury-unit-bonuses").innerHTML = bonusChips.map((c) => `
      <div class="u-bonus-chip ${c.hi ? "hi" : ""}">
        <div class="bk">${esc(c.k)}</div>
        <div class="bv">${esc(c.v)}</div>
      </div>
    `).join("");

    const trainCost = Number(e["编练特军费用"] || 120);
    const trainGrain = Number(e["编练特军耗粮"] || 10);
    document.getElementById("treasury-train-cost").textContent = `${trainCost} 贯 · ${trainGrain} 军粮`;
    const btnTrain = document.getElementById("btn-treasury-train");
    const maxedBat = batCur >= batMax;
    const canAffordBat = coins >= trainCost && grain >= trainGrain;
    btnTrain.textContent = maxedBat ? `已满编 ${batMax}/${batMax} 营` : `编练${e["特军名称"] || "特军"}`;
    btnTrain.disabled = dis || maxedBat || !canAffordBat;
    btnTrain.title = maxedBat ? "特色兵种已满编" : (!canAffordBat ? `需 ${trainCost} 贯与 ${trainGrain} 粮草` : "");

    // 右栏上：甲械工坊四阶铸造轨
    const tiers = (cat.armory_tiers && cat.armory_tiers.length) ? cat.armory_tiers : [
      { "等级": 0, "名称": "常规武备", "升级费用": 0, "战力加成": 0 },
      { "等级": 1, "名称": "百炼刀甲", "升级费用": 160, "战力加成": 0.05 },
      { "等级": 2, "名称": "明光重铠", "升级费用": 240, "战力加成": 0.10 },
      { "等级": 3, "名称": "神机玄甲", "升级费用": 320, "战力加成": 0.15 },
    ];
    document.getElementById("treasury-armory-pill").textContent =
      `当前 Lv.${armLv} ${e["甲械名称"] || ""} · +${e["甲械加成百分比"] || 0}%`;
    const aProg = document.getElementById("treasury-armory-progress");
    aProg.max = Math.max(1, tiers.length - 1);
    aProg.value = armLv;

    document.getElementById("treasury-armory-steps").innerHTML = tiers.map((t) => {
      const lv = Number(t["等级"]);
      const cls = lv < armLv ? "done" : (lv === armLv ? "active" : (lv === armLv + 1 ? "next" : "locked"));
      const pct = Math.round(Number(t["战力加成"] || 0) * 100);
      return `
        <li class="arm-step ${cls}" ${lv === armLv ? 'aria-current="step"' : ""}>
          <span class="arm-dot" aria-hidden="true"></span>
          <span class="arm-name">${esc(t["名称"])}</span>
          <span class="arm-meta">Lv.${lv} · +${pct}%</span>
        </li>
      `;
    }).join("");

    const nextFee = Number(e["下级甲械费用"] || 0);
    const nextTier = tiers.find((t) => Number(t["等级"]) === armLv + 1);
    const btnForge = document.getElementById("btn-treasury-forge");
    if (nextFee > 0 && nextTier) {
      const nextPct = Math.round(Number(nextTier["战力加成"] || 0) * 100);
      document.getElementById("treasury-armory-next").textContent =
        `下阶铸造：${nextTier["名称"]}（全军出征与偏师战力 +${nextPct}%）`;
      btnForge.textContent = `铸造升级 · ${nextFee} 贯`;
      btnForge.disabled = dis || coins < nextFee;
      btnForge.title = coins < nextFee ? `府库钱帛不足（需 ${nextFee} 贯）` : "";
    } else {
      document.getElementById("treasury-armory-next").textContent = "已达最高军备「神机玄甲」（全军战力 +15%）";
      btnForge.textContent = "甲械已满级";
      btnForge.disabled = true;
      btnForge.title = "";
    }

    // 右栏中：商贸粮市
    const buyFee = Number(e["籴粮费用"] || 80);
    const buyGain = Number(e["籴粮得粮"] || 25);
    const sellCost = Number(e["粜粮耗粮"] || 20);
    const sellGain = Number(e["粜粮得钱"] || 70);
    const sellFloor = Number((cat.trade_rules || {})["粜粮余粮下限"] || 30);
    const isPreferential = Boolean(st["已结盟"]) || faction === "东吴";
    document.getElementById("treasury-buy-rate").textContent =
      `-${buyFee} 贯 → +${buyGain} 粮${isPreferential ? "（水运优价）" : ""}`;
    document.getElementById("treasury-sell-rate").textContent =
      `-${sellCost} 粮 → +${sellGain} 贯（留 ≥${sellFloor} 粮）`;

    const btnBuy = document.getElementById("btn-treasury-buy");
    const btnSell = document.getElementById("btn-treasury-sell");
    btnBuy.disabled = dis || coins < buyFee;
    btnSell.disabled = dis || (grain - sellCost < sellFloor);

    // 右栏下：大城地形克制推演表
    document.getElementById("treasury-matrix-sub").textContent =
      `甲械 +${e["甲械加成百分比"] || 0}% · ${e["特军名称"] || "特军"} ${batCur} 营生效`;
    document.getElementById("treasury-matrix-body").innerHTML = (e["大城克制表"] || []).map((r) => {
      const isAdv = r["特军克制"] === "克制生效";
      const isReady = r["特军克制"] === "适配待编";
      const pillCls = isAdv ? "adv" : (isReady ? "ready" : "");
      return `
        <tr class="${isAdv ? "is-adv" : ""}">
          <th scope="row">${esc(r["城池"])}</th>
          <td>${esc(r["地形"])}</td>
          <td><span class="counter-pill ${pillCls}">${esc(r["特军克制"])}</span></td>
          <td style="font-family:var(--font-mono);font-weight:700;color:${isAdv ? "var(--status-victory)" : "var(--hud-accent-gold)"}">×${Number(r["战力倍率"]).toFixed(2)}</td>
          <td style="font-family:var(--font-mono)">${r["强攻减损"] > 0 ? `-${r["强攻减损"]}%` : "—"}</td>
          <td style="color:var(--hud-text-secondary)">${esc(r["说明"])}</td>
        </tr>
      `;
    }).join("") || '<tr><td colspan="6" style="text-align:center;color:var(--hud-text-secondary)">敌方大城已尽数归附</td></tr>';
  }

  document.getElementById("btn-treasury-train").addEventListener("click", () => {
    AncientAudio.play("forge");
    apiPost("/api/action/economy", { op: "train_special" });
  });
  document.getElementById("btn-treasury-forge").addEventListener("click", () => {
    AncientAudio.play("forge");
    apiPost("/api/action/economy", { op: "forge" });
  });
  document.getElementById("btn-treasury-buy").addEventListener("click", () => {
    AncientAudio.play("seal");
    apiPost("/api/action/economy", { op: "buy_grain" });
  });
  document.getElementById("btn-treasury-sell").addEventListener("click", () => {
    AncientAudio.play("seal");
    apiPost("/api/action/economy", { op: "sell_grain" });
  });
  document.getElementById("tip-coin").addEventListener("click", openTreasuryModal);
  document.getElementById("tip-coin").style.cursor = "pointer";

  // ── 7B. Modal 4: Screen 05 名将谱 · 麾下将领与军令派任（专属高保真弹窗） ──
  const dlgGenerals = document.getElementById("dlg-generals");
  const TASK_META = {
    "北伐先锋": "统领主力与偏师攻坚",
    "镇守城池": "固守本城并兼练/募兵",
    "驻守险关": "扼守雄关大幅增防",
    "练兵": "每回提升全军精锐度",
    "后方屯田": "每回增产军粮补给",
    "外交使节": "出使东吴斡旋邦交",
  };
  const FACTION_RADAR_STYLE = {
    "蜀汉": { fill: "rgba(85, 182, 136, 0.34)", stroke: "#68d391" },
    "曹魏": { fill: "rgba(108, 150, 224, 0.34)", stroke: "#84aef2" },
    "东吴": { fill: "rgba(224, 155, 82, 0.34)", stroke: "#f0ae67" },
  };

  function openGeneralsModal() {
    if (!SNAP) return;
    if (dlgDrawer.open) dlgDrawer.close();
    if (dlgTreasury.open) dlgTreasury.close();
    if (dlgChronicle.open) dlgChronicle.close();
    if (dlgGovernance.open) dlgGovernance.close();
    if (dlgPolitics.open) dlgPolitics.close();
    if (dlgStrategy.open) dlgStrategy.close();
    for (const b of document.querySelectorAll(".dock-btn")) {
      b.classList.toggle("active", b.dataset.drawer === "generals");
    }
    renderGeneralsModal();
    if (!dlgGenerals.open) dlgGenerals.showModal();
  }

  dlgGenerals.addEventListener("close", () => {
    for (const b of document.querySelectorAll(".dock-btn")) {
      if (b.dataset.drawer === "generals") b.classList.remove("active");
    }
  });
  document.getElementById("btn-generals-close").addEventListener("click", () => dlgGenerals.close());

  function buildRadarSvg(g, faction) {
    const cx = 124;
    const cy = 106;
    const R = 64;
    const loyRaw = Number(g["忠诚"] || 0);
    const loyMax = loyRaw > 10 ? 100 : 10;
    const vals = [
      { label: "统御", raw: Number(g["统御"] || 0), norm: Math.min(1, Math.max(0.08, Number(g["统御"] || 0) / 10)), dx: 0, dy: -1 },
      { label: "智谋", raw: Number(g["智谋"] || 0), norm: Math.min(1, Math.max(0.08, Number(g["智谋"] || 0) / 10)), dx: 1, dy: 0 },
      { label: "内政", raw: Number(g["内政"] || 0), norm: Math.min(1, Math.max(0.08, Number(g["内政"] || 0) / 10)), dx: 0, dy: 1 },
      { label: "忠诚", raw: loyRaw, norm: Math.min(1, Math.max(0.08, loyRaw / loyMax)), dx: -1, dy: 0 },
    ];
    const rings = [0.25, 0.5, 0.75, 1].map((s) => {
      const pts = vals.map((v) => `${(cx + v.dx * R * s).toFixed(1)},${(cy + v.dy * R * s).toFixed(1)}`).join(" ");
      return `<polygon points="${pts}" fill="none" stroke="rgba(201,162,77,${s === 1 ? 0.45 : 0.22})" stroke-width="${s === 1 ? 1.2 : 0.9}"/>`;
    }).join("");

    const axes = `
      <line x1="${cx}" y1="${cy - R}" x2="${cx}" y2="${cy + R}" stroke="rgba(201,162,77,0.3)" stroke-width="1"/>
      <line x1="${cx - R}" y1="${cy}" x2="${cx + R}" y2="${cy}" stroke="rgba(201,162,77,0.3)" stroke-width="1"/>
    `;

    const polyPts = vals.map((v) => `${(cx + v.dx * R * v.norm).toFixed(1)},${(cy + v.dy * R * v.norm).toFixed(1)}`).join(" ");
    const rs = FACTION_RADAR_STYLE[faction] || FACTION_RADAR_STYLE["蜀汉"];
    const dots = vals.map((v) => {
      const x = (cx + v.dx * R * v.norm).toFixed(1);
      const y = (cy + v.dy * R * v.norm).toFixed(1);
      return `<circle cx="${x}" cy="${y}" r="3.6" fill="#FAEAAC" stroke="${rs.stroke}" stroke-width="1.5"/>`;
    }).join("");

    const labels = `
      <text x="${cx}" y="${cy - R - 18}" text-anchor="middle" fill="#B8AA92" font-size="11">统御</text>
      <text x="${cx}" y="${cy - R - 5}" text-anchor="middle" fill="#FAEAAC" font-family="JetBrains Mono, monospace" font-weight="700" font-size="13">${vals[0].raw}</text>
      <text x="${cx + R + 12}" y="${cy - 3}" text-anchor="start" fill="#B8AA92" font-size="11">智谋</text>
      <text x="${cx + R + 12}" y="${cy + 13}" text-anchor="start" fill="#FAEAAC" font-family="JetBrains Mono, monospace" font-weight="700" font-size="13">${vals[1].raw}</text>
      <text x="${cx}" y="${cy + R + 16}" text-anchor="middle" fill="#B8AA92" font-size="11">内政</text>
      <text x="${cx}" y="${cy + R + 31}" text-anchor="middle" fill="#FAEAAC" font-family="JetBrains Mono, monospace" font-weight="700" font-size="13">${vals[2].raw}</text>
      <text x="${cx - R - 12}" y="${cy - 3}" text-anchor="end" fill="#B8AA92" font-size="11">忠诚</text>
      <text x="${cx - R - 12}" y="${cy + 13}" text-anchor="end" fill="#FAEAAC" font-family="JetBrains Mono, monospace" font-weight="700" font-size="13">${vals[3].raw}</text>
    `;

    return `${rings}${axes}<polygon points="${polyPts}" fill="${rs.fill}" stroke="${rs.stroke}" stroke-width="2"/>${dots}${labels}`;
  }

  function renderGeneralsModal() {
    if (!SNAP) return;
    const st = SNAP.state;
    const faction = st["玩家势力"] || "蜀汉";
    const list = st["将领们"] || [];
    const polMap = {};
    for (const p of ((st["政治"] || {})["人物列表"] || [])) {
      if (p["姓名"]) polMap[p["姓名"]] = p;
    }
    const prefectMap = {};
    for (const r of ((st["民生"] || {})["治区列表"] || [])) {
      if (r["太守"]) prefectMap[r["太守"]] = r["名称"];
    }

    const fPill = document.getElementById("generals-faction-pill");
    fPill.textContent = st["日期"] ? `${faction} · ${st["日期"]}` : faction;
    fPill.dataset.faction = faction;

    const alive = list.filter((g) => g["状态"] === "正常");
    const avgLead = alive.length
      ? (alive.reduce((s, g) => s + Number(g["统御"] || 0), 0) / alive.length).toFixed(1)
      : "0.0";
    document.getElementById("generals-active-count").textContent = `${alive.length}/${list.length}`;
    document.getElementById("generals-avg-lead").textContent = `均统 ${avgLead}`;

    if (!list.length) return;
    if (!selectedGeneralName || !list.some((g) => g["姓名"] === selectedGeneralName)) {
      selectedGeneralName = list[0]["姓名"];
    }

    const detailPane = document.getElementById("gen-detail-pane");
    detailPane.dataset.faction = faction;
    const sealColor = faction === "曹魏" ? "#3b5998" : (faction === "东吴" ? "#a85c20" : "#2d6a4f");

    // 左栏名录渲染
    const rosterEl = document.getElementById("gen-roster-list");
    rosterEl.innerHTML = list.map((g) => {
      const p = polMap[g["姓名"]] || {};
      const checked = g["姓名"] === selectedGeneralName;
      return `
        <label class="gen-roster-card ${g["状态"] !== "正常" ? "is-inactive" : ""}" style="--g-accent:${sealColor}">
          <input type="radio" name="selected-general" class="sr-only" value="${esc(g["姓名"])}" ${checked ? "checked" : ""} />
          ${renderPortraitSpan(g["姓名"], "gen-seal-sm")}
          <span class="gen-rc-body">
            <span class="gen-rc-top">
              <span class="gen-rc-name">${esc(g["姓名"])}</span>
              <span class="gen-rc-task">${esc(g["任务"])}</span>
            </span>
            <span class="gen-rc-meta">
              <span>${esc(g["位置"])} · ${esc(p["品阶"] || "偏将")}</span>
              <span class="gen-rc-stats">统${g["统御"]} 智${g["智谋"]} 政${g["内政"]}</span>
            </span>
          </span>
        </label>
      `;
    }).join("");

    for (const inp of rosterEl.querySelectorAll('input[name="selected-general"]')) {
      inp.addEventListener("change", () => {
        selectedGeneralName = inp.value;
        renderGeneralsModal();
      });
    }

    // 右栏详录渲染
    const g = list.find((x) => x["姓名"] === selectedGeneralName) || list[0];
    const p = polMap[g["姓名"]] || {};
    const prefCity = prefectMap[g["姓名"]] || null;
    const isAlive = g["状态"] === "正常" && !st["结局"];

    applyPortraitElement(document.getElementById("gen-detail-seal"), g["姓名"]);
    document.getElementById("gen-detail-name").textContent = g["姓名"];
    document.getElementById("gen-detail-rank").textContent = p["品阶"] || "偏将";

    const stPill = document.getElementById("gen-detail-status");
    stPill.textContent = g["状态"] === "正常" ? "正常在阵" : g["状态"];
    stPill.classList.toggle("bad", g["状态"] !== "正常");

    const tags = [
      `<span class="tag-chip gold">${esc(p["派系"] || faction)}</span>`,
      `<span class="tag-chip">驻地 · ${esc(g["位置"])}</span>`,
    ];
    if (prefCity) {
      tags.push(`<span class="tag-chip good">兼任 · ${esc(prefCity)}太守</span>`);
    }
    document.getElementById("gen-detail-tags").innerHTML = tags.join("");

    const totalMerit = Number(p["功勋"] || 0);
    const availMerit = Number(p["可用功勋"] || 0);
    const canPromote = Boolean(p["可晋爵"]) && isAlive;
    document.getElementById("gen-merit-readout").textContent = `累计 ${totalMerit} · 可用 ${availMerit}/20`;
    const mProg = document.getElementById("gen-merit-progress");
    mProg.max = 20;
    mProg.value = Math.min(20, availMerit);

    document.getElementById("gen-prom-hint").textContent = canPromote
      ? `功勋已足！消耗 20 可用功勋与 6 粮草晋爵（${p["派系"] || "本派"}向心 +5）`
      : `需 20 可用功勋与 6 军粮晋爵（${p["派系"] || "本派"}向心 +5）`;

    const btnLead = document.getElementById("btn-gen-prom-lead");
    const btnGov = document.getElementById("btn-gen-prom-gov");
    btnLead.disabled = !canPromote || Number(g["统御"] || 0) >= 10;
    btnGov.disabled = !canPromote || Number(g["内政"] || 0) >= 10;
    btnLead.textContent = Number(g["统御"] || 0) >= 10 ? "统御已满 (10)" : "晋爵 · 统御+1";
    btnGov.textContent = Number(g["内政"] || 0) >= 10 ? "内政已满 (10)" : "晋爵 · 内政+1";

    document.getElementById("gen-radar-svg").innerHTML = buildRadarSvg(g, faction);

    // 军令派任台
    document.getElementById("gen-current-order").textContent = `当前：${g["任务"]} · 驻地 ${g["位置"]}`;
    const tasks = (SNAP.meta && SNAP.meta.tasks) || Object.keys(TASK_META);
    const taskGrid = document.getElementById("gen-task-grid");
    taskGrid.innerHTML = tasks.map((t) => {
      const act = g["任务"] === t;
      return `
        <button type="button" class="gen-task-btn ${act ? "active" : ""}" data-gtask="${esc(t)}" ${!isAlive ? "disabled" : ""}>
          <div class="gt-title"><span>${esc(t)}</span>${act ? '<span style="font-size:11px;color:#faeaac;">● 执行中</span>' : ""}</div>
          <div class="gt-desc">${esc(TASK_META[t] || "按军令部署")}</div>
        </button>
      `;
    }).join("");

    for (const btn of taskGrid.querySelectorAll("button[data-gtask]")) {
      btn.addEventListener("click", () => {
        if (btn.dataset.gtask === g["任务"]) return;
        apiPost("/api/action/general_task", { general: g["姓名"], task: btn.dataset.gtask });
      });
    }

    // 守城子任务
    const subs = (SNAP.meta && SNAP.meta.sub_tasks) || ["无", "练兵", "募兵"];
    const canSub = isAlive && g["任务"] === "镇守城池";
    document.getElementById("gen-subtask-hint").textContent = canSub ? "镇守本城期间生效" : "派任「镇守城池」后启用";
    const subRow = document.getElementById("gen-subtask-row");
    subRow.innerHTML = subs.map((s) => `
      <button type="button" class="gen-seg-btn ${g["子任务"] === s ? "active" : ""}" data-gsub="${esc(s)}" ${!canSub ? "disabled" : ""}>${esc(s)}</button>
    `).join("");
    for (const btn of subRow.querySelectorAll("button[data-gsub]")) {
      btn.addEventListener("click", () => {
        if (btn.dataset.gsub === g["子任务"]) return;
        apiPost("/api/action/general_task", { general: g["姓名"], sub_task: btn.dataset.gsub });
      });
    }

    // 城破临战指令
    const dirs = (SNAP.meta && SNAP.meta.directives) || ["默认驻守", "提前撤退", "死守"];
    const dirRow = document.getElementById("gen-directive-row");
    dirRow.innerHTML = dirs.map((d) => `
      <button type="button" class="gen-seg-btn ${g["指令"] === d ? "active" : ""}" data-gdir="${esc(d)}" ${!isAlive ? "disabled" : ""}>${esc(d)}</button>
    `).join("");
    for (const btn of dirRow.querySelectorAll("button[data-gdir]")) {
      btn.addEventListener("click", () => {
        if (btn.dataset.gdir === g["指令"]) return;
        apiPost("/api/action/general_task", { general: g["姓名"], directive: btn.dataset.gdir });
      });
    }
  }

  document.getElementById("btn-gen-prom-lead").addEventListener("click", () => {
    if (selectedGeneralName) apiPost("/api/action/politics", { op: "promote", general: selectedGeneralName, attr: "统御" });
  });
  document.getElementById("btn-gen-prom-gov").addEventListener("click", () => {
    if (selectedGeneralName) apiPost("/api/action/politics", { op: "promote", general: selectedGeneralName, attr: "内政" });
  });

  // ── 7C. Modal 5: Screen 06 史册 · 战局复盘与编年史（紫檀木轴宣纸长卷） ──
  const dlgChronicle = document.getElementById("dlg-chronicle");

  function openChronicleModal() {
    if (!SNAP) return;
    if (dlgDrawer.open) dlgDrawer.close();
    if (dlgTreasury.open) dlgTreasury.close();
    if (dlgGenerals.open) dlgGenerals.close();
    if (dlgGovernance.open) dlgGovernance.close();
    if (dlgPolitics.open) dlgPolitics.close();
    if (dlgStrategy.open) dlgStrategy.close();
    for (const b of document.querySelectorAll(".dock-btn")) {
      b.classList.toggle("active", b.dataset.drawer === "chronicle");
    }
    renderChronicleModal();
    if (!dlgChronicle.open) dlgChronicle.showModal();
  }

  dlgChronicle.addEventListener("close", () => {
    for (const b of document.querySelectorAll(".dock-btn")) {
      if (b.dataset.drawer === "chronicle") b.classList.remove("active");
    }
  });
  document.getElementById("btn-chronicle-close").addEventListener("click", () => dlgChronicle.close());
  document.getElementById("btn-chronicle-restart").addEventListener("click", () => {
    dlgChronicle.close();
    openLauncher();
  });

  function wireAccessibleTablist(tablistEl, onSelect) {
    const tabs = Array.from(tablistEl.querySelectorAll('[role="tab"]'));
    function activate(tab, moveFocus) {
      for (const t of tabs) {
        const sel = t === tab;
        t.setAttribute("aria-selected", sel ? "true" : "false");
        t.tabIndex = sel ? 0 : -1;
      }
      if (moveFocus) tab.focus();
      onSelect(tab);
    }
    for (const t of tabs) {
      t.addEventListener("click", () => activate(t, false));
      t.addEventListener("keydown", (e) => {
        const idx = tabs.indexOf(t);
        let next = -1;
        if (e.key === "ArrowRight") next = (idx + 1) % tabs.length;
        else if (e.key === "ArrowLeft") next = (idx - 1 + tabs.length) % tabs.length;
        else if (e.key === "Home") next = 0;
        else if (e.key === "End") next = tabs.length - 1;
        if (next >= 0) {
          e.preventDefault();
          activate(tabs[next], true);
        }
      });
    }
    return activate;
  }

  wireAccessibleTablist(document.getElementById("chart-tablist"), (tab) => {
    activeChartMetric = tab.dataset.metric || "troops";
    renderChronicleChart();
  });

  const activateLedgerTab = wireAccessibleTablist(document.getElementById("ledger-tablist"), (tab) => {
    activeLedgerTab = tab.dataset.ledger || "chronicle";
    syncLedgerPanels();
  });

  function syncLedgerPanels() {
    const map = {
      chronicle: "panel-ledger-chronicle",
      merit: "panel-ledger-merit",
      logs: "panel-ledger-logs",
    };
    for (const [k, pid] of Object.entries(map)) {
      const panel = document.getElementById(pid);
      if (!panel) continue;
      if (k === activeLedgerTab) {
        panel.removeAttribute("hidden");
        panel.tabIndex = 0;
      } else {
        panel.setAttribute("hidden", "until-found");
        panel.removeAttribute("tabindex");
      }
    }
    updateLedgerCountBadge();
  }

  for (const [k, pid, tid] of [
    ["chronicle", "panel-ledger-chronicle", "tab-ledger-chronicle"],
    ["merit", "panel-ledger-merit", "tab-ledger-merit"],
    ["logs", "panel-ledger-logs", "tab-ledger-logs"],
  ]) {
    document.getElementById(pid)?.addEventListener("beforematch", () => {
      activeLedgerTab = k;
      activateLedgerTab(document.getElementById(tid), false);
    });
  }

  function updateLedgerCountBadge() {
    if (!SNAP) return;
    const st = SNAP.state;
    const badge = document.getElementById("chronicle-ledger-count");
    if (activeLedgerTab === "chronicle") {
      const n = ((st["事件"] || {})["编年史"] || []).length;
      badge.textContent = `${n} 记`;
    } else if (activeLedgerTab === "merit") {
      badge.textContent = `${(st["将领们"] || []).length} 将`;
    } else {
      badge.textContent = `${(SNAP.logs || []).length} 条`;
    }
  }

  function renderChronicleChart() {
    if (!SNAP) return;
    const hist = SNAP.state["国势历史"] || [];
    const svg = document.getElementById("chronicle-chart-svg");
    const leg = document.getElementById("chronicle-chart-legend");

    const W = 540, H = 206;
    const padL = 50, padR = 24, padT = 22, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const specs = {
      troops: [
        { key: "兵力", label: "总兵力", color: "#266047", fill: "rgba(38, 96, 71, 0.16)", fmt: (v) => Number(v).toLocaleString() },
      ],
      supply: [
        { key: "粮草", label: "军粮储量", color: "#a67622", fill: "rgba(166, 118, 34, 0.14)", fmt: (v) => String(v) },
        { key: "民心", label: "民心(%)", color: "#8e2418", fill: "rgba(142, 36, 24, 0.10)", fmt: (v) => `${v}%` },
      ],
      land: [
        { key: "控制县数", label: "控制县数", color: "#266047", fill: "rgba(38, 96, 71, 0.15)", fmt: (v) => `${v}县` },
        { key: "总人口", label: "总人口(万)", color: "#4a3f32", fill: "rgba(74, 63, 50, 0.10)", scale: 1 / 10000, fmt: (v) => `${(v / 10000).toFixed(1)}万` },
      ],
    };
    const series = specs[activeChartMetric] || specs.troops;

    const first = hist[0] || {};
    const last = hist[hist.length - 1] || {};
    leg.innerHTML = `
      <div class="legend-items">
        ${series.map((s) => {
          const curVal = Number(last[s.key] || 0);
          const initVal = Number(first[s.key] || 0);
          const diff = curVal - initVal;
          const diffTxt = hist.length > 1 ? ` (${diff >= 0 ? "+" : ""}${s.scale ? (diff * s.scale).toFixed(1) : diff.toLocaleString()})` : "";
          return `<span><span class="leg-dot" style="background:${s.color}"></span><strong>${s.label}</strong> ${s.fmt(curVal)}${diffTxt}</span>`;
        }).join("")}
      </div>
      <span>共记录 ${hist.length} 回合</span>
    `;

    if (!hist.length) {
      svg.innerHTML = `<text x="${W / 2}" y="${H / 2}" text-anchor="middle" fill="#7a6445" font-size="13">尚无回合走势记录</text>`;
      return;
    }

    const scaledVal = (row, s) => Number(row[s.key] || 0) * (s.scale || 1);
    const allVals = [];
    for (const s of series) {
      for (const row of hist) allVals.push(scaledVal(row, s));
    }
    const rawMin = Math.min(...allVals);
    const rawMax = Math.max(...allVals);
    const span = rawMax - rawMin;
    const minY = Math.max(0, Math.floor(rawMin - (span > 0 ? span * 0.18 : Math.max(5, rawMax * 0.25))));
    const maxY = Math.ceil(rawMax + (span > 0 ? span * 0.22 : Math.max(5, rawMax * 0.25)));
    const denomY = Math.max(1, maxY - minY);

    const xOf = (i) => hist.length === 1 ? (padL + plotW * 0.5) : (padL + (i / (hist.length - 1)) * plotW);
    const yOf = (val) => padT + plotH - ((val - minY) / denomY) * plotH;

    // 4 horizontal vermilion-sepia ledger lines
    let gridHtml = "";
    for (let g = 0; g <= 3; g++) {
      const frac = g / 3;
      const y = (padT + plotH - frac * plotH).toFixed(1);
      const tickVal = Math.round(minY + frac * denomY);
      const tickStr = tickVal >= 10000 ? `${(tickVal / 1000).toFixed(0)}k` : String(tickVal);
      gridHtml += `
        <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="rgba(154,119,54,${g === 0 ? 0.52 : 0.25})" stroke-dasharray="${g === 0 ? "" : "3,3"}" stroke-width="1"/>
        <text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" fill="#7a6445" font-family="JetBrains Mono, monospace" font-size="10">${tickStr}</text>
      `;
    }

    // X-axis turn labels (at most 6 evenly spaced labels)
    let xTicksHtml = "";
    const step = Math.max(1, Math.ceil(hist.length / 6));
    for (let i = 0; i < hist.length; i++) {
      if (i !== 0 && i !== hist.length - 1 && i % step !== 0) continue;
      const x = xOf(i).toFixed(1);
      xTicksHtml += `<text x="${x}" y="${H - 10}" text-anchor="middle" fill="#6b563a" font-family="JetBrains Mono, monospace" font-size="10">第${hist[i]["回合"]}回</text>`;
    }

    let curvesHtml = "";
    for (const s of series) {
      const pts = hist.map((row, i) => ({ x: xOf(i), y: yOf(scaledVal(row, s)), raw: row[s.key] }));
      if (pts.length === 1) {
        const p = pts[0];
        curvesHtml += `
          <line x1="${padL}" y1="${p.y.toFixed(1)}" x2="${W - padR}" y2="${p.y.toFixed(1)}" stroke="${s.color}" stroke-dasharray="4,4" stroke-width="1.4" opacity="0.65"/>
          <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="5" fill="#fbf6ea" stroke="${s.color}" stroke-width="2.4"/>
          <text x="${p.x.toFixed(1)}" y="${(p.y - 11).toFixed(1)}" text-anchor="middle" fill="${s.color}" font-family="JetBrains Mono, monospace" font-weight="700" font-size="11">${s.fmt(p.raw)}</text>
        `;
      } else {
        const linePts = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
        const areaPts = `${padL},${padT + plotH} ${linePts} ${(W - padR).toFixed(1)},${padT + plotH}`;
        const dots = pts.map((p, idx) => {
          const isLast = idx === pts.length - 1;
          return `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${isLast ? 4.4 : 2.8}" fill="${isLast ? "#fbf6ea" : s.color}" stroke="${s.color}" stroke-width="${isLast ? 2.2 : 1.2}"/>`;
        }).join("");
        const lastP = pts[pts.length - 1];
        curvesHtml += `
          <polygon points="${areaPts}" fill="${s.fill}"/>
          <polyline points="${linePts}" fill="none" stroke="${s.color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>
          ${dots}
          <text x="${(lastP.x - 4).toFixed(1)}" y="${(lastP.y - 9).toFixed(1)}" text-anchor="end" fill="${s.color}" font-family="JetBrains Mono, monospace" font-weight="700" font-size="11">${s.fmt(lastP.raw)}</text>
        `;
      }
    }

    const hintTxt = hist.length === 1
      ? `<text x="${W - padR}" y="${padT + 12}" text-anchor="end" fill="#8b7352" font-size="10">首回立基 · 推进回合后自动绘出走势曲线</text>`
      : "";

    svg.innerHTML = `${gridHtml}${xTicksHtml}${curvesHtml}${hintTxt}`;
  }

  function renderChronicleModal() {
    if (!SNAP) return;
    const st = SNAP.state;
    const faction = st["玩家势力"] || "蜀汉";
    const shu = st["蜀汉"] || {};
    const eco = st["经济"] || {};
    const hist = st["国势历史"] || [];
    const last = hist[hist.length - 1] || {};
    const ending = st["结局"];

    document.getElementById("chronicle-subdate").textContent =
      `${st["剧本名称"] || faction} · ${st["日期"] || ""} · 第 ${st["回合"]}/${st["总回合"]} 回合`;

    const sealEl = document.getElementById("chronicle-seal-stamp");
    const endBar = document.getElementById("chronicle-ending-bar");
    if (ending) {
      sealEl.textContent = ending.length <= 4 ? ending : "青史";
      document.getElementById("chronicle-ending-text").textContent = ending;
      endBar.hidden = false;
    } else {
      sealEl.textContent = "史册";
      endBar.hidden = true;
    }

    // 4 格国势总览印签
    const popVal = Number(last["总人口"] || (st["民生"] || {})["总人口"] || 0);
    const ctrlCities = last["控制城池"] ?? st["控制城池"] ?? 0;
    const ctrlCounties = last["控制县数"] ?? 0;
    const wuStance = (st["全局"] || {})["东吴外交倾向"] || "观望";
    document.getElementById("chronicle-kpi-strip").innerHTML = `
      <div class="c-kpi-box">
        <div class="c-kpi-k">实控疆域</div>
        <div class="c-kpi-v jade">${ctrlCities} 城 · ${ctrlCounties} 县</div>
        <div class="c-kpi-sub">主攻目标：${esc(st["主目标城池"] || "洛阳")}</div>
      </div>
      <div class="c-kpi-box">
        <div class="c-kpi-k">总兵力与民心</div>
        <div class="c-kpi-v">${Number(shu["兵力"] || 0).toLocaleString()}</div>
        <div class="c-kpi-sub">民心 ${shu["民心"] ?? 100}% · 精锐 ${shu["精锐比例"] || 0}%</div>
      </div>
      <div class="c-kpi-box">
        <div class="c-kpi-k">生齿与府库</div>
        <div class="c-kpi-v">${(popVal / 10000).toFixed(1)} 万</div>
        <div class="c-kpi-sub">钱帛 ${Number(eco["钱帛"] || 0).toLocaleString()} 贯 · 军粮 ${shu["粮草"] || 0}</div>
      </div>
      <div class="c-kpi-box">
        <div class="c-kpi-k">外势与邦交</div>
        <div class="c-kpi-v seal">敌压 ${shu["魏国压力"] ?? 0}</div>
        <div class="c-kpi-sub">东吴：${esc(wuStance)}${st["已结盟"] ? "（已结盟）" : ""}</div>
      </div>
    `;

    renderChronicleChart();

    // 六大雄关图印
    const gates = st["核心雄关"] || [];
    const ownedCount = gates.filter((g) => g["归属"] === faction).length;
    document.getElementById("chronicle-pass-summary").textContent = `我方据守 ${ownedCount} / ${gates.length} 关`;
    document.getElementById("chronicle-pass-grid").innerHTML = gates.map((g) => {
      const owner = g["归属"] || "群雄";
      const cls = owner === faction ? "own" : (owner === "群雄" ? "" : "enemy");
      const shortName = (g["名称"] || "").split("·")[0];
      return `
        <div class="pass-seal ${cls}">
          <div class="ps-top">
            <span class="ps-name">${esc(shortName)}</span>
            <span class="ps-owner">${esc(owner)}</span>
          </div>
          <div class="ps-loc">${esc(g["所在县名"] || "")} · ${(g["守御战区"] || []).slice(0, 2).map(esc).join("/")}</div>
        </div>
      `;
    }).join("");

    // 右栏 1：本局编年史
    const chron = ((st["事件"] || {})["编年史"] || []).slice().reverse();
    const timelineItems = chron.length ? chron : [{
      "日期": st["日期"] || "建安十三年九月",
      "标题": `${faction}执印开局`,
      "摘要": `开启《${st["剧本名称"] || "九州经略"}》，现控 ${ctrlCities} 城 ${ctrlCounties} 县、据守雄关 ${ownedCount} 座。后续裁决奏折与大事纪要将逐一载入史册。`,
    }];
    document.getElementById("chronicle-timeline-list").innerHTML = timelineItems.map((c) => {
      const cat = c["类别"] ? ` · ${c["类别"]}` : "";
      const body = c["内容"] || c["摘要"] || "";
      return `
        <li class="ct-item">
          <div class="ct-date">${esc((c["日期"] || "") + cat)}</div>
          <div class="ct-title">${esc(c["标题"] || "军国纪事")}</div>
          ${body ? `<div class="ct-summary">${esc(body)}</div>` : ""}
        </li>
      `;
    }).join("");

    // 右栏 2：名将功勋榜
    const polMap = {};
    for (const p of ((st["政治"] || {})["人物列表"] || [])) {
      if (p["姓名"]) polMap[p["姓名"]] = p;
    }
    const ranked = (st["将领们"] || []).slice().sort((a, b) => {
      const ma = Number((polMap[a["姓名"]] || {})["功勋"] || 0);
      const mb = Number((polMap[b["姓名"]] || {})["功勋"] || 0);
      if (mb !== ma) return mb - ma;
      return Number(b["统御"] || 0) - Number(a["统御"] || 0);
    });
    document.getElementById("chronicle-merit-list").innerHTML = ranked.map((g) => {
      const p = polMap[g["姓名"]] || {};
      return `
        <li class="merit-row">
          <div class="mr-left">
            ${renderPortraitSpan(g["姓名"], "mr-seal")}
            <div>
              <div class="mr-name">${esc(g["姓名"])} · ${esc(p["品阶"] || "偏将")}</div>
              <div class="mr-meta">${esc(p["派系"] || faction)} · ${esc(g["位置"])} · ${esc(g["任务"])}</div>
            </div>
          </div>
          <div class="mr-right">
            <div class="mr-merit">功勋 ${Number(p["功勋"] || 0)}</div>
            <div class="mr-stats">统${g["统御"]} 智${g["智谋"]} 政${g["内政"]}</div>
          </div>
        </li>
      `;
    }).join("");

    // 右栏 3：军机战报录
    const logs = (SNAP.logs || []).slice().reverse();
    document.getElementById("chronicle-dispatch-list").innerHTML = logs.length
      ? logs.map((l) => `<li>${esc(l)}</li>`).join("")
      : "<li>尚无军机战报，请先于沙盘行令或推进回合。</li>";

    syncLedgerPanels();
  }

  // ── 7D. Modal 6: Screen 07 治国与民生（专属高保真弹窗） ──
  const dlgGovernance = document.getElementById("dlg-governance");

  function openGovernanceModal() {
    if (!SNAP) return;
    if (dlgDrawer.open) dlgDrawer.close();
    if (dlgTreasury.open) dlgTreasury.close();
    if (dlgGenerals.open) dlgGenerals.close();
    if (dlgChronicle.open) dlgChronicle.close();
    if (dlgPolitics.open) dlgPolitics.close();
    for (const b of document.querySelectorAll(".dock-btn")) {
      b.classList.toggle("active", b.dataset.drawer === "governance");
    }
    renderGovernanceModal();
    if (!dlgGovernance.open) dlgGovernance.showModal();
  }

  dlgGovernance.addEventListener("close", () => {
    for (const b of document.querySelectorAll(".dock-btn")) {
      if (b.dataset.drawer === "governance") b.classList.remove("active");
    }
  });
  document.getElementById("btn-governance-close").addEventListener("click", () => dlgGovernance.close());

  function renderGovernanceModal() {
    if (!SNAP) return;
    const st = SNAP.state;
    const m = st["民生"] || {};
    const faction = st["玩家势力"] || "蜀汉";
    const grain = Number((st["蜀汉"] || {})["粮草"] || 0);
    const disDecree = Boolean(m["本回合已施政"]) || Boolean(st["结局"]);
    const regs = m["治区列表"] || [];
    const availGens = (st["将领们"] || []).filter((g) => g["状态"] === "正常");
    const totalTax = regs.reduce((s, r) => s + Number(r["每回合税粮"] || 0), 0);

    const fPill = document.getElementById("gov-faction-pill");
    fPill.textContent = st["日期"] ? `${faction} · ${st["日期"]}` : faction;
    fPill.dataset.faction = faction;

    const turnBadge = document.getElementById("gov-turn-badge");
    turnBadge.textContent = st["结局"] ? "战局已终" : (m["本回合已施政"] ? "本回合已施政" : "本回合可颁政令");
    turnBadge.classList.toggle("used", disDecree);

    document.getElementById("gov-kpi-row").innerHTML = `
      <div class="b-kpi"><div class="b-kpi-k">全境总人口</div><div class="b-kpi-v">${(Number(m["总人口"] || 0) / 10000).toFixed(1)} 万</div></div>
      <div class="b-kpi"><div class="b-kpi-k">平均农桑</div><div class="b-kpi-v">${Number(m["平均农桑"] || 0).toFixed(1)}</div></div>
      <div class="b-kpi"><div class="b-kpi-k">平均归顺度</div><div class="b-kpi-v good">${Number(m["平均归顺"] || 0).toFixed(1)}%</div></div>
      <div class="b-kpi"><div class="b-kpi-k">回合治区税粮</div><div class="b-kpi-v good">+${totalTax} 粮</div></div>
    `;

    const btnRelief = document.getElementById("btn-gov-tax-relief");
    btnRelief.disabled = disDecree || grain < 6;
    btnRelief.title = grain < 6 ? "军粮不足（需 6 粮草）" : "";

    const grid = document.getElementById("gov-cards-grid");
    grid.innerHTML = regs.map((r) => {
      const agr = Number(r["农桑"] || 0);
      const loy = Number(r["归顺度"] || 0);
      const tax = Number(r["每回合税粮"] || 0);
      const curPref = (r["太守"] && r["太守"] !== "—") ? r["太守"] : "";
      const lowLoy = loy < 60;
      return `
        <article class="gov-region-card ${lowLoy ? "low-loyalty" : ""}">
          <div class="grc-head">
            <div class="grc-title-wrap">
              <h2 class="grc-name">${esc(r["名称"])}</h2>
              <span class="grc-cmd">${esc(r["郡名"] || "")}${r["类型"] ? ` · ${esc(r["类型"])}` : ""}</span>
            </div>
            <span class="grc-tax ${tax > 0 ? "" : "muted"}">${tax > 0 ? `+${tax} 税粮/回` : "委任太守启征"}</span>
          </div>

          <div class="grc-stats-row">
            <div class="grc-stat">
              <div class="grc-stat-top"><span>人口</span></div>
              <div class="grc-stat-val">${Number(r["人口"] || 0).toLocaleString()}</div>
            </div>
            <div class="grc-stat">
              <div class="grc-stat-top"><span>农桑</span><span class="grc-stat-val">${agr}</span></div>
              <progress class="han-progress" value="${Math.min(100, agr)}" max="100" aria-label="${esc(r["名称"])}农桑度"></progress>
            </div>
            <div class="grc-stat">
              <div class="grc-stat-top"><span>归顺</span><span class="grc-stat-val ${lowLoy ? "warn" : ""}">${loy}%</span></div>
              <progress class="han-progress ${lowLoy ? "warn-fill" : "jade-fill"}" value="${Math.min(100, loy)}" max="100" aria-label="${esc(r["名称"])}归顺度"></progress>
            </div>
          </div>

          <div class="grc-foot">
            <label class="grc-prefect-wrap">
              <span>郡太守</span>
              <select class="general-select" data-gov-reg="${esc(r["名称"])}" ${st["结局"] ? "disabled" : ""}>
                <option value="">（暂缺）</option>
                ${availGens.map((g) => `<option value="${esc(g["姓名"])}" ${curPref === g["姓名"] ? "selected" : ""}>${esc(g["姓名"])}（政${g["内政"]}）</option>`).join("")}
              </select>
            </label>
            <div class="grc-actions">
              <button type="button" class="btn-ghost grc-decree-btn" data-gov-decree="兴修农桑" data-gov-target="${esc(r["名称"])}" ${disDecree || grain < 8 ? "disabled" : ""}>兴农 · 8粮</button>
              <button type="button" class="btn-ghost grc-decree-btn" data-gov-decree="安抚归顺" data-gov-target="${esc(r["名称"])}" ${disDecree || grain < 10 ? "disabled" : ""}>安抚 · 10粮</button>
            </div>
          </div>
        </article>
      `;
    }).join("");

    for (const s of grid.querySelectorAll("select[data-gov-reg]")) {
      s.addEventListener("change", () => apiPost("/api/action/governance", {
        op: "appoint",
        region: s.dataset.govReg,
        general: s.value || null,
      }));
    }
    for (const b of grid.querySelectorAll("button[data-gov-decree]")) {
      b.addEventListener("click", () => apiPost("/api/action/governance", {
        op: "decree",
        decree: b.dataset.govDecree,
        region: b.dataset.govTarget,
      }));
    }
  }

  document.getElementById("btn-gov-tax-relief").addEventListener("click", () => {
    AncientAudio.play("seal");
    apiPost("/api/action/governance", { op: "decree", decree: "轻徭薄赋", region: null });
  });

  // ── 7E. Modal 7: Screen 08 朝堂议政 · 三派向心与论功晋爵（专属高保真弹窗） ──
  const dlgPolitics = document.getElementById("dlg-politics");

  function openPoliticsModal() {
    if (!SNAP) return;
    if (dlgDrawer.open) dlgDrawer.close();
    if (dlgTreasury.open) dlgTreasury.close();
    if (dlgGenerals.open) dlgGenerals.close();
    if (dlgChronicle.open) dlgChronicle.close();
    if (dlgGovernance.open) dlgGovernance.close();
    for (const b of document.querySelectorAll(".dock-btn")) {
      b.classList.toggle("active", b.dataset.drawer === "politics");
    }
    renderPoliticsModal();
    if (!dlgPolitics.open) dlgPolitics.showModal();
  }

  dlgPolitics.addEventListener("close", () => {
    for (const b of document.querySelectorAll(".dock-btn")) {
      if (b.dataset.drawer === "politics") b.classList.remove("active");
    }
  });
  document.getElementById("btn-politics-close").addEventListener("click", () => dlgPolitics.close());

  function renderPoliticsModal() {
    if (!SNAP) return;
    const st = SNAP.state;
    const p = st["政治"] || {};
    const faction = p["阵营"] || st["玩家势力"] || "蜀汉";
    const grain = Number((st["蜀汉"] || {})["粮草"] || 0);
    const cliques = p["派系向心"] || {};
    const figures = p["人物列表"] || [];
    const disCourt = Boolean(p["本回合已朝议"]) || Boolean(st["结局"]);
    const sealColor = faction === "曹魏" ? "#3b5998" : (faction === "东吴" ? "#a85c20" : "#2d6a4f");

    const fPill = document.getElementById("pol-faction-pill");
    fPill.textContent = st["日期"] ? `${faction} · ${st["日期"]}` : faction;
    fPill.dataset.faction = faction;

    const climate = p["朝议态势"] || "大体平稳";
    document.getElementById("pol-climate-badge").textContent = `朝议态势：${climate}`;
    const turnBadge = document.getElementById("pol-turn-badge");
    turnBadge.textContent = st["结局"] ? "战局已终" : (p["本回合已朝议"] ? "本回合已朝议" : "本回合可朝议");
    turnBadge.classList.toggle("used", disCourt);

    const avg = Number(p["平均向心"] ?? 70);
    document.getElementById("pol-avg-score").textContent = avg.toFixed(1);
    document.getElementById("pol-climate-note").textContent =
      avg >= 75 ? "三派归心，朝堂上下同气连枝" : (avg >= 55 ? "三派大体平稳，宜兼顾太守与政令平衡" : "派系掣肘加剧，亟须朝议调和安抚");

    const entries = Object.entries(cliques);
    let minName = "";
    let minVal = 999;
    for (const [k, v] of entries) {
      if (Number(v) < minVal) {
        minVal = Number(v);
        minName = k;
      }
    }
    document.getElementById("pol-reconcile-hint").textContent =
      minName ? `耗粮 8 · 安抚「${minName}」向心 +12` : "耗粮 8 · 安抚最低派系向心 +12";
    const btnRec = document.getElementById("btn-pol-reconcile");
    btnRec.disabled = disCourt || grain < 8;
    btnRec.title = grain < 8 ? "军粮不足（需 8 粮草）" : "";

    // 三派向心力支柱
    const membersByClique = {};
    for (const f of figures) {
      (membersByClique[f["派系"]] ||= []).push(f["姓名"]);
    }
    document.getElementById("pol-pillars-grid").innerHTML = entries.map(([name, val]) => {
      const score = Number(val || 0);
      const isDanger = score < 55;
      const isGood = score >= 75;
      const isLowest = name === minName;
      const tagCls = isDanger ? "bad" : (isGood ? "good" : "gold");
      const tagTxt = isDanger ? "离心预警" : (isGood ? "稳固归心" : "平稳均衡");
      const fillCls = isDanger ? "warn-fill" : (isGood ? "jade-fill" : "");
      const members = membersByClique[name] || [];
      return `
        <article class="pol-pillar ${isLowest ? "is-lowest" : ""} ${isDanger ? "is-danger" : ""}">
          <div class="pp-head">
            <h2 class="pp-name">${esc(name)}</h2>
            <span class="tag-chip ${tagCls}">${tagTxt}</span>
          </div>
          <div class="pp-score-row">
            <span class="pp-score">${score} <small>/ 100</small></span>
            ${isLowest ? '<span class="matrix-sub" style="color:var(--hud-accent-gold);">朝议优先安抚</span>' : ""}
          </div>
          <progress class="han-progress ${fillCls}" value="${Math.min(100, score)}" max="100" aria-label="${esc(name)}向心力"></progress>
          <div class="pp-members">
            ${members.length ? members.map((mn) => `<span class="tag-chip">${esc(mn)}</span>`).join("") : '<span class="matrix-sub">暂无在阵代表</span>'}
          </div>
        </article>
      `;
    }).join("");

    // 群臣功勋与论功晋爵卡片
    const sortedFigs = figures.slice().sort((a, b) => Number(b["可用功勋"] || 0) - Number(a["可用功勋"] || 0) || Number(b["功勋"] || 0) - Number(a["功勋"] || 0));
    const meritGrid = document.getElementById("pol-merit-grid");
    meritGrid.innerHTML = sortedFigs.map((x) => {
      const canProm = Boolean(x["可晋爵"]) && x["状态"] === "正常" && !st["结局"];
      const leadMax = Number(x["统御"] || 0) >= 10;
      const govMax = Number(x["内政"] || 0) >= 10;
      return `
        <article class="pol-figure-card ${canProm ? "can-prom" : ""}">
          <div class="pf-left">
            <span class="gen-seal-sm" style="--g-accent:${sealColor}" aria-hidden="true">${esc((x["姓名"] || "臣")[0])}</span>
            <div class="pf-info">
              <div class="pf-top">
                <span class="pf-name">${esc(x["姓名"])}</span>
                <span class="gen-rank-pill">${esc(x["品阶"] || "偏将")}</span>
                <span class="tag-chip">${esc(x["派系"] || "")}</span>
              </div>
              <div class="pf-sub">功勋 ${x["功勋"]} · 可用 ${x["可用功勋"]}/20 ｜ 统 ${x["统御"]} · 政 ${x["内政"]}</div>
              <progress class="han-progress ${canProm ? "jade-fill" : ""}" value="${Math.min(20, Number(x["可用功勋"] || 0))}" max="20" aria-label="${esc(x["姓名"])}可用功勋"></progress>
            </div>
          </div>
          <div class="pf-btns">
            <button type="button" class="btn-ghost pf-prom-btn" data-pol-prom="${esc(x["姓名"])}" data-pol-attr="统御" ${!canProm || leadMax ? "disabled" : ""}>${leadMax ? "统御已满" : "统御 +1"}</button>
            <button type="button" class="btn-ghost pf-prom-btn" data-pol-prom="${esc(x["姓名"])}" data-pol-attr="内政" ${!canProm || govMax ? "disabled" : ""}>${govMax ? "内政已满" : "内政 +1"}</button>
          </div>
        </article>
      `;
    }).join("");

    for (const b of meritGrid.querySelectorAll("button[data-pol-prom]")) {
      b.addEventListener("click", () => apiPost("/api/action/politics", {
        op: "promote",
        general: b.dataset.polProm,
        attr: b.dataset.polAttr,
      }));
    }
  }

  document.getElementById("btn-pol-reconcile").addEventListener("click", () => {
    AncientAudio.play("seal");
    apiPost("/api/action/politics", { op: "reconcile" });
  });

  // ── 7F. Modal 8: Screen 09 谋略与邦交（六大确定性计谋 + 三大外交行动） ──
  const dlgStrategy = document.getElementById("dlg-strategy");

  function openStrategyModal(initialTab = null) {
    if (!SNAP) return;
    if (dlgDrawer.open) dlgDrawer.close();
    if (dlgTreasury.open) dlgTreasury.close();
    if (dlgGenerals.open) dlgGenerals.close();
    if (dlgChronicle.open) dlgChronicle.close();
    if (dlgGovernance.open) dlgGovernance.close();
    if (dlgPolitics.open) dlgPolitics.close();
    if (initialTab) {
      activeStrategyTab = initialTab;
      const tabBtn = document.querySelector(`#strategy-tablist [data-stab="${initialTab}"]`);
      if (tabBtn) activateStrategyTab(tabBtn, false);
    }
    renderStrategyModal();
    if (!dlgStrategy.open) dlgStrategy.showModal();
  }

  document.getElementById("btn-strategy-close").addEventListener("click", () => dlgStrategy.close());

  const activateStrategyTab = wireAccessibleTablist(document.getElementById("strategy-tablist"), (tab) => {
    activeStrategyTab = tab.dataset.stab || "schemes";
    syncStrategyPanels();
  });

  function syncStrategyPanels() {
    const map = { schemes: "panel-strat-schemes", diplomacy: "panel-strat-diplomacy" };
    for (const [k, pid] of Object.entries(map)) {
      const panel = document.getElementById(pid);
      if (!panel) continue;
      if (k === activeStrategyTab) {
        panel.removeAttribute("hidden");
        panel.tabIndex = 0;
      } else {
        panel.setAttribute("hidden", "until-found");
        panel.removeAttribute("tabindex");
      }
    }
  }

  for (const [k, pid, tid] of [
    ["schemes", "panel-strat-schemes", "tab-strat-schemes"],
    ["diplomacy", "panel-strat-diplomacy", "tab-strat-diplomacy"],
  ]) {
    document.getElementById(pid)?.addEventListener("beforematch", () => {
      activeStrategyTab = k;
      activateStrategyTab(document.getElementById(tid), false);
    });
  }

  function renderStrategyModal() {
    if (!SNAP) return;
    const st = SNAP.state;
    const faction = st["玩家势力"] || "蜀汉";
    const mainEnemy = st["主敌势力"] || "曹魏";
    const thirdParty = st["第三方势力"] || "东吴";
    const shu = st["蜀汉"] || {};
    const wu = st["东吴"] || {};
    const intel = st["情报"] || {};
    const cat = (SNAP.meta && SNAP.meta.strategy_catalog) || {};
    const grain = Number(shu["粮草"] || 0);
    const majorUsed = Boolean(st["大事已用"]) || Boolean(st["结局"]);

    const fPill = document.getElementById("strat-faction-pill");
    fPill.textContent = st["日期"] ? `${faction} · ${st["日期"]}` : faction;
    fPill.dataset.faction = faction;

    const majBadge = document.getElementById("strat-major-badge");
    majBadge.textContent = st["结局"] ? "战局已终" : (st["大事已用"] ? "本回合大事已用" : "本回合大事可用");
    majBadge.classList.toggle("used", majorUsed);

    // Tab 1: 情报总览条
    const hasGrainIntel = Boolean(intel["粮道"] || intel["粮道情报"]);
    const hasWindIntel = Boolean(intel["风向"] || intel["风向情报"]);
    const scoutCost = Number(cat.scout_cost || 10);
    const raidDrop = Number(cat.raid_drop_pct || 30);
    const fireDrop = Number(cat.fire_drop_pct || 25);
    const fireGrain = Number(cat.fire_grain_drop || 30);

    document.getElementById("strat-intel-strip").innerHTML = `
      <div class="st-stat-card">
        <span class="st-stat-k">粮道情报（劫粮道前置）</span>
        <span class="st-stat-v ${hasGrainIntel ? "good" : ""}">${hasGrainIntel ? "✓ 已查明" : "未侦查"}</span>
      </div>
      <div class="st-stat-card">
        <span class="st-stat-k">风向情报（火攻前置）</span>
        <span class="st-stat-v ${hasWindIntel ? "good" : ""}">${hasWindIntel ? "✓ 东南风已明" : "未侦查"}</span>
      </div>
      <div class="st-stat-card">
        <span class="st-stat-k">当前可用军粮</span>
        <span class="st-stat-v ${grain < scoutCost ? "warn" : ""}">${grain}</span>
      </div>
      <div class="st-stat-card">
        <span class="st-stat-k">零随机法则</span>
        <span class="st-stat-v good">条件达即 100% 成</span>
      </div>
    `;

    // 六大确定性计谋卡片
    const canScoutGrain = !majorUsed && !hasGrainIntel && grain >= scoutCost;
    const canRaidGrain = !majorUsed && hasGrainIntel;
    const canScoutWind = !majorUsed && !hasWindIntel && grain >= scoutCost;
    const canFire = !majorUsed && hasWindIntel;

    const holdList = cat.hold_pass_candidates || [];
    const readyHold = holdList.filter((h) => h["可据险"]);
    const passLocs = (cat.pass_locations || []).join("、") || "汉中、阆中、永安";

    const persuadeTargets = cat.persuade_targets || [];
    const availGens = (st["将领们"] || []).filter((g) => g["状态"] === "正常");
    const minInt = Number(cat.persuade_min_int || 8);
    const maxLoy = Number(cat.persuade_max_loy || 5);
    const defaultTarget = (persuadeTargets.find((t) => t["可劝"]) || persuadeTargets[0] || {})["城池"] || "";
    const defaultEnvoy = (availGens.slice().sort((a, b) => Number(b["智谋"] || 0) - Number(a["智谋"] || 0))[0] || {})["姓名"] || "";
    const anyPersuadeReady = persuadeTargets.some((t) => t["可劝"]) && availGens.some((g) => Number(g["智谋"] || 0) >= minInt);

    const grid = document.getElementById("strat-scheme-grid");
    grid.innerHTML = `
      <article class="scheme-card ${canScoutGrain ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">1. 侦查粮道</h2>
          <span class="tag-chip ${hasGrainIntel ? "good" : (canScoutGrain ? "gold" : "")}">${hasGrainIntel ? "情报已备" : (canScoutGrain ? "✓ 可立即施展" : "条件未足")}</span>
        </div>
        <p class="sc-desc">派遣精锐斥候查明${esc(mainEnemy)}转运粮道，为下回合「劫粮道」奠定确定性情报前提。</p>
        <div class="sc-foot">
          <span class="sc-cost">消耗：军粮 -${scoutCost} · 占大事</span>
          <button type="button" class="btn-gold" data-scheme="scout_grain" ${!canScoutGrain ? "disabled" : ""}>${hasGrainIntel ? "已获情报" : "派出斥候"}</button>
        </div>
      </article>

      <article class="scheme-card ${canRaidGrain ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">2. 劫粮道</h2>
          <span class="tag-chip ${canRaidGrain ? "good" : "warn"}">${canRaidGrain ? "✓ 100% 必成" : "需先侦查粮道"}</span>
        </div>
        <p class="sc-desc">奇袭截断${esc(mainEnemy)}粮道：敌总兵力 -${raidDrop}%，并令前线敌城陷入 <strong>断粮 2 回合（实战守值 -20%）</strong>。</p>
        <div class="sc-foot">
          <span class="sc-cost">前置：粮道情报 · 占大事</span>
          <button type="button" class="btn-seal" data-scheme="raid_grain" ${!canRaidGrain ? "disabled" : ""}>发兵劫粮</button>
        </div>
      </article>

      <article class="scheme-card ${canScoutWind ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">3. 侦查风向</h2>
          <span class="tag-chip ${hasWindIntel ? "good" : (canScoutWind ? "gold" : "")}">${hasWindIntel ? "风向已明" : (canScoutWind ? "✓ 可立即施展" : "条件未足")}</span>
        </div>
        <p class="sc-desc">观星察候预判三日后风向，避免逆风自焚，为「火攻」锁定确定性天时。</p>
        <div class="sc-foot">
          <span class="sc-cost">消耗：军粮 -${scoutCost} · 占大事</span>
          <button type="button" class="btn-gold" data-scheme="scout_wind" ${!canScoutWind ? "disabled" : ""}>观天察风</button>
        </div>
      </article>

      <article class="scheme-card ${canFire ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">4. 火攻连营</h2>
          <span class="tag-chip ${canFire ? "good" : "warn"}">${canFire ? "✓ 100% 必成" : "需先侦查风向"}</span>
        </div>
        <p class="sc-desc">乘东南大风纵火焚营：${esc(mainEnemy)}总兵力 -${fireDrop}%、敌粮 -${fireGrain}，大幅压制敌军攻势。</p>
        <div class="sc-foot">
          <span class="sc-cost">前置：风向情报 · 占大事</span>
          <button type="button" class="btn-seal" data-scheme="fire_attack" ${!canFire ? "disabled" : ""}>纵火破敌</button>
        </div>
      </article>

      <article class="scheme-card ${!majorUsed && readyHold.length ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">5. 据险而守</h2>
          <span class="tag-chip ${readyHold.length ? "good" : ""}">${readyHold.length ? `✓ ${readyHold.length} 将就绪` : "需设「驻守险关」"}</span>
        </div>
        <p class="sc-desc">令驻扎险关（${esc(passLocs)}）且任务为「${esc(cat.hold_pass_task || "驻守险关")}」的将领依山立寨，<strong>防御力翻倍</strong>。</p>
        <div class="sc-controls">
          <select id="sel-hold-general" class="general-select" aria-label="选择据险而守将领">
            ${holdList.map((h) => `<option value="${esc(h["姓名"])}" ${readyHold[0]?.["姓名"] === h["姓名"] ? "selected" : ""}>${esc(h["姓名"])}（${esc(h["位置"])} · ${h["据险"] ? "已据险" : (h["可据险"] ? "✓可据险" : h["任务"])}）</option>`).join("")}
          </select>
        </div>
        <div class="sc-foot">
          <span class="sc-cost">前置：险关 + 驻守险关 · 占大事</span>
          <button type="button" class="btn-gold" data-scheme="hold_pass" ${majorUsed || !holdList.length ? "disabled" : ""}>立寨据险</button>
        </div>
      </article>

      <article class="scheme-card ${!majorUsed && anyPersuadeReady ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">6. 劝降敌城守将</h2>
          <span class="tag-chip ${anyPersuadeReady ? "good" : ""}">${anyPersuadeReady ? "✓ 存在可劝目标" : `需守将忠<${maxLoy} · 使臣智≥${minInt}`}</span>
        </div>
        <p class="sc-desc">遣高智使臣（智谋 ≥${minInt}）游说低忠守将（忠诚 &lt;${maxLoy}），<strong>兵不血刃献城归附</strong>并收编守军、使臣获功勋 +10。</p>
        <div class="sc-controls">
          <select id="sel-persuade-target" class="general-select" aria-label="选择劝降敌城">
            ${persuadeTargets.map((t) => `<option value="${esc(t["城池"])}" ${t["城池"] === defaultTarget ? "selected" : ""}>${esc(t["城池"])} · ${esc(t["守将"])}（忠${t["守将忠诚"]}${t["可劝"] ? " ✓可劝" : ""}）</option>`).join("") || '<option value="">无敌城可劝</option>'}
          </select>
          <select id="sel-persuade-envoy" class="general-select" aria-label="选择出使使臣">
            ${availGens.map((g) => `<option value="${esc(g["姓名"])}" ${g["姓名"] === defaultEnvoy ? "selected" : ""}>使臣 ${esc(g["姓名"])}（智${g["智谋"]}${Number(g["智谋"] || 0) >= minInt ? " ✓" : ""}）</option>`).join("")}
          </select>
        </div>
        <div class="sc-foot">
          <span class="sc-cost">条件达即 100% 归降 · 占大事</span>
          <button type="button" class="btn-seal" data-scheme="persuade" ${majorUsed || !persuadeTargets.length ? "disabled" : ""}>遣使劝降</button>
        </div>
      </article>
    `;

    for (const b of grid.querySelectorAll("button[data-scheme]")) {
      b.addEventListener("click", async () => {
        const op = b.dataset.scheme;
        const payload = { op };
        if (op === "hold_pass") payload.general = document.getElementById("sel-hold-general")?.value || "";
        if (op === "persuade") {
          payload.target = document.getElementById("sel-persuade-target")?.value || "";
          payload.general = document.getElementById("sel-persuade-envoy")?.value || "";
        }
        AncientAudio.play(op === "raid_grain" || op === "fire_attack" ? "drum" : "seal");
        const res = await apiPost("/api/action/scheme", payload);
        if (res.ok) {
          if (op === "persuade") {
            dlgStrategy.close();
            showCeremony(`不战屈兵 · ${payload.target}归附`, res.message, "victory");
          } else if (op === "raid_grain" || op === "fire_attack") {
            showCeremony(op === "raid_grain" ? "奇袭劫粮 · 大捷" : "火攻连营 · 大捷", res.message, "victory");
          }
        }
      });
    }

    // Tab 2: 外交与邦交
    const wuLike = Number(shu["东吴好感"] ?? 0);
    const wuWatch = Number(wu["观望态度"] ?? 0);
    const allied = Boolean(st["已结盟"]);
    const captured = cat.captured_generals || [];

    document.getElementById("strat-diplo-strip").innerHTML = `
      <div class="st-stat-card">
        <span class="st-stat-k">${esc(thirdParty)}好感度（结盟需 ≥70）</span>
        <span class="st-stat-v ${wuLike >= 70 ? "good" : ""}">${wuLike} / 100</span>
        <progress class="han-progress ${wuLike >= 70 ? "jade-fill" : ""}" value="${Math.min(100, wuLike)}" max="100"></progress>
      </div>
      <div class="st-stat-card">
        <span class="st-stat-k">${esc(thirdParty)}观望态度</span>
        <span class="st-stat-v ${wuWatch >= 60 ? "warn" : ""}">${wuWatch}</span>
      </div>
      <div class="st-stat-card">
        <span class="st-stat-k">盟约状态</span>
        <span class="st-stat-v ${allied ? "good" : ""}">${allied ? "✓ 已结盟（水运优价）" : "未结盟"}</span>
      </div>
      <div class="st-stat-card">
        <span class="st-stat-k">被俘将领</span>
        <span class="st-stat-v ${captured.length ? "warn" : "good"}">${captured.length ? `${captured.length} 人待赎` : "全军无俘"}</span>
      </div>
    `;

    const canAlly = !majorUsed && !allied && wuLike >= 70;
    const canCede = !majorUsed && grain >= 30;
    const canRansom = !majorUsed && captured.length > 0 && grain >= 40;

    const dGrid = document.getElementById("strat-diplo-grid");
    dGrid.innerHTML = `
      <article class="diplo-card ${canAlly ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">与${esc(thirdParty)}结盟</h2>
          <span class="tag-chip ${allied ? "good" : (canAlly ? "good" : "gold")}">${allied ? "✓ 已缔盟" : (canAlly ? "✓ 可立盟约" : `好感 ${wuLike}/70`)}</span>
        </div>
        <p class="sc-desc">正式缔结盟约：${esc(thirdParty)}观望 -40、解除侧翼背刺隐忧，且府库「籴粮济军」永久享水运优价（+30 粮）；敌方忌惮压力 +10。</p>
        <div class="sc-foot">
          <span class="sc-cost">前置：好感 ≥70 · 占大事</span>
          <button type="button" class="btn-seal" data-diplo="ally_wu" ${!canAlly ? "disabled" : ""}>${allied ? "已结盟" : "缔结盟约"}</button>
        </div>
      </article>

      <article class="diplo-card ${canCede ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">割地示好</h2>
          <span class="tag-chip ${canCede ? "gold" : ""}">${canCede ? "可施行" : "需 30 军粮"}</span>
        </div>
        <p class="sc-desc">以粮土厚礼安抚${esc(thirdParty)}，立刻降低其观望态度 -20，化解东线异动危机。</p>
        <div class="sc-foot">
          <span class="sc-cost">消耗：军粮 -30 · 占大事</span>
          <button type="button" class="btn-gold" data-diplo="cede_land" ${!canCede ? "disabled" : ""}>遣使示好</button>
        </div>
      </article>

      <article class="diplo-card ${canRansom ? "ready" : ""}">
        <div class="sc-head">
          <h2 class="sc-title">赎回被俘将领</h2>
          <span class="tag-chip ${captured.length ? "warn" : "good"}">${captured.length ? `${captured.length} 将待赎` : "无被俘将领"}</span>
        </div>
        <p class="sc-desc">轻量外交行动（成功后不占本回合大事名额），斥军粮 40 赎回被俘将领重归帐下。</p>
        <div class="sc-controls">
          <select id="sel-ransom-general" class="general-select" aria-label="选择赎回将领" ${!captured.length ? "disabled" : ""}>
            ${captured.length ? captured.map((gn) => `<option value="${esc(gn)}">${esc(gn)}（被俘）</option>`).join("") : '<option value="">暂无被俘将领</option>'}
          </select>
        </div>
        <div class="sc-foot">
          <span class="sc-cost">消耗：军粮 -40 · 轻量不占大事</span>
          <button type="button" class="btn-gold" data-diplo="ransom" ${!canRansom ? "disabled" : ""}>斥粮赎将</button>
        </div>
      </article>
    `;

    for (const b of dGrid.querySelectorAll("button[data-diplo]")) {
      b.addEventListener("click", async () => {
        const op = b.dataset.diplo;
        const payload = { op };
        if (op === "ransom") payload.general = document.getElementById("sel-ransom-general")?.value || "";
        AncientAudio.play("seal");
        const res = await apiPost("/api/action/diplomacy", payload);
        if (res.ok && op === "ally_wu") {
          showCeremony(`盟约已立 · 联${thirdParty}抗敌`, "东线无忧，商路水运优价开启", "victory");
        }
      });
    }

    syncStrategyPanels();
  }

  // ── 7. Modal 3: 底部 5 格 Dock 系统抽屉 + 前沿偏师 + 剧本/存档菜单 ──
  const dlgDrawer = document.getElementById("dlg-drawer");
  const drawerTitle = document.getElementById("drawer-title");
  const drawerContent = document.getElementById("drawer-content");

  function openDrawer(kind) {
    if (kind === "economy") {
      openTreasuryModal();
      return;
    }
    if (kind === "generals") {
      openGeneralsModal();
      return;
    }
    if (kind === "chronicle") {
      openChronicleModal();
      return;
    }
    if (kind === "governance") {
      openGovernanceModal();
      return;
    }
    if (kind === "politics") {
      openPoliticsModal();
      return;
    }
    if (dlgTreasury.open) dlgTreasury.close();
    if (dlgGenerals.open) dlgGenerals.close();
    if (dlgChronicle.open) dlgChronicle.close();
    if (dlgGovernance.open) dlgGovernance.close();
    if (dlgPolitics.open) dlgPolitics.close();
    if (dlgStrategy.open) dlgStrategy.close();
    activeDrawer = kind;
    for (const b of document.querySelectorAll(".dock-btn")) {
      b.classList.toggle("active", b.dataset.drawer === kind);
    }
    renderDrawerContent();
    if (!dlgDrawer.open) dlgDrawer.showModal();
  }

  dlgDrawer.addEventListener("close", () => {
    activeDrawer = null;
    for (const b of document.querySelectorAll(".dock-btn")) b.classList.remove("active");
  });
  document.getElementById("btn-drawer-close").addEventListener("click", () => dlgDrawer.close());

  function renderDrawerContent() {
    if (!activeDrawer || !SNAP) return;
    const st = SNAP.state;

    if (activeDrawer === "generals") {
      drawerTitle.textContent = "将领与军令部署";
      const tasks = SNAP.meta.tasks;
      const subs = SNAP.meta.sub_tasks;
      const dirs = SNAP.meta.directives;
      drawerContent.innerHTML = `
        <table class="data-table">
          <thead><tr><th>将领</th><th>驻地</th><th>统/智/政</th><th>状态</th><th>当前任务</th><th>守城子任务</th><th>城破指令</th></tr></thead>
          <tbody>
            ${(st["将领们"] || []).map((g) => `
              <tr>
                <td><strong>${esc(g["姓名"])}</strong></td>
                <td>${esc(g["位置"])}</td>
                <td style="font-family:var(--font-mono)">${g["统御"]}/${g["智谋"]}/${g["内政"]}</td>
                <td>${esc(g["状态"])}</td>
                <td><select data-gen="${esc(g["姓名"])}" data-field="task" ${g["状态"] !== "正常" ? "disabled" : ""}>
                  ${tasks.map((t) => `<option value="${esc(t)}" ${g["任务"] === t ? "selected" : ""}>${esc(t)}</option>`).join("")}
                </select></td>
                <td><select data-gen="${esc(g["姓名"])}" data-field="sub_task" ${g["状态"] !== "正常" || g["任务"] !== "镇守城池" ? "disabled" : ""}>
                  ${subs.map((s) => `<option value="${esc(s)}" ${g["子任务"] === s ? "selected" : ""}>${esc(s)}</option>`).join("")}
                </select></td>
                <td><select data-gen="${esc(g["姓名"])}" data-field="directive" ${g["状态"] !== "正常" ? "disabled" : ""}>
                  ${dirs.map((d) => `<option value="${esc(d)}" ${g["指令"] === d ? "selected" : ""}>${esc(d)}</option>`).join("")}
                </select></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;
      for (const sel of drawerContent.querySelectorAll("select[data-gen]")) {
        sel.addEventListener("change", () => {
          const payload = { general: sel.dataset.gen };
          payload[sel.dataset.field] = sel.value;
          apiPost("/api/action/general_task", payload);
        });
      }
      return;
    }

    if (activeDrawer === "economy") {
      const e = st["经济"] || {};
      const dis = Boolean(e["本回合已行商"]) || Boolean(st["结局"]);
      drawerTitle.textContent = "府库钱帛与三国特色兵种";
      drawerContent.innerHTML = `
        <div class="kpi-strip">
          <div class="kpi-box"><div class="k">府库钱帛（上回商税 +${e["上回商税"] || 0}）</div><div class="v">${Number(e["钱帛"] || 0).toLocaleString()} 贯</div></div>
          <div class="kpi-box"><div class="k">甲械工坊（+${e["甲械加成百分比"] || 0}% 战力）</div><div class="v">Lv.${e["甲械等级"] || 0} ${esc(e["甲械名称"] || "")}</div></div>
          <div class="kpi-box"><div class="k">阵营特色兵种（克${esc(e["特军优势地形"] || "")}）</div><div class="v">${esc(e["特军名称"] || "")} ${e["特军营数"] || 0}/${e["特军上限营数"] || 3}营</div></div>
        </div>
        <div class="action-bar">
          <button type="button" class="mini-btn" data-eco="buy_grain" ${dis ? "disabled" : ""}>籴粮济军 (-${e["籴粮费用"]}贯 → +${e["籴粮得粮"]}粮)</button>
          <button type="button" class="mini-btn" data-eco="sell_grain" ${dis ? "disabled" : ""}>粜粮充库 (-${e["粜粮耗粮"]}粮 → +${e["粜粮得钱"]}贯)</button>
          <button type="button" class="mini-btn" data-eco="forge" ${dis || !e["下级甲械费用"] ? "disabled" : ""}>铸造甲械 ${e["下级甲械费用"] ? `(${e["下级甲械费用"]}贯)` : "(满级)"}</button>
          <button type="button" class="mini-btn seal" data-eco="train_special" ${dis || e["特军营数"] >= e["特军上限营数"] ? "disabled" : ""}>编练${esc(e["特军名称"])} (${e["编练特军费用"]}贯+${e["编练特军耗粮"]}粮)</button>
        </div>
        <table class="data-table">
          <thead><tr><th>敌方大城</th><th>地形</th><th>特军克制</th><th>战力倍率</th><th>强攻减损</th><th>生效明细</th></tr></thead>
          <tbody>
            ${(e["大城克制表"] || []).map((r) => `
              <tr>
                <td><strong>${esc(r["城池"])}</strong></td>
                <td>${esc(r["地形"])}</td>
                <td>${esc(r["特军克制"])}</td>
                <td style="font-family:var(--font-mono);color:var(--hud-accent-gold)">×${Number(r["战力倍率"]).toFixed(2)}</td>
                <td>${r["强攻减损"] > 0 ? `-${r["强攻减损"]}%` : "—"}</td>
                <td style="color:var(--hud-text-secondary)">${esc(r["说明"])}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;
      for (const b of drawerContent.querySelectorAll("button[data-eco]")) {
        b.addEventListener("click", () => apiPost("/api/action/economy", { op: b.dataset.eco }));
      }
      return;
    }

    if (activeDrawer === "governance") {
      const m = st["民生"] || {};
      const disDecree = Boolean(m["本回合已施政"]) || Boolean(st["结局"]);
      const availGens = (st["将领们"] || []).filter((g) => g["状态"] === "正常").map((g) => g["姓名"]);
      drawerTitle.textContent = "治国与民生";
      drawerContent.innerHTML = `
        <div class="kpi-strip">
          <div class="kpi-box"><div class="k">总人口</div><div class="v">${Number(m["总人口"] || 0).toLocaleString()}</div></div>
          <div class="kpi-box"><div class="k">平均农桑</div><div class="v">${Number(m["平均农桑"] || 0).toFixed(1)}</div></div>
          <div class="kpi-box"><div class="k">平均归顺</div><div class="v">${Number(m["平均归顺"] || 0).toFixed(1)}%</div></div>
        </div>
        <div class="action-bar">
          <button type="button" class="mini-btn" data-decree="轻徭薄赋" ${disDecree ? "disabled" : ""}>轻徭薄赋（全境安民 · -6粮）</button>
          <span style="font-size:12px;color:var(--hud-text-secondary)">${disDecree ? "本回合已颁布政令" : "可对下方单治区颁布「兴修农桑」或「安抚归顺」"}</span>
        </div>
        <table class="data-table">
          <thead><tr><th>治区</th><th>人口</th><th>农桑</th><th>归顺</th><th>税粮</th><th>郡太守</th><th>政令</th></tr></thead>
          <tbody>
            ${(m["治区列表"] || []).map((r) => `
              <tr>
                <td><strong>${esc(r["名称"])}</strong></td>
                <td style="font-family:var(--font-mono)">${Number(r["人口"]).toLocaleString()}</td>
                <td>${r["农桑"]}</td>
                <td>${r["归顺度"]}%</td>
                <td style="color:var(--status-victory)">${r["每回合税粮"] > 0 ? `+${r["每回合税粮"]}` : "—"}</td>
                <td><select data-gov-reg="${esc(r["名称"])}">
                  <option value="">（免任）</option>
                  ${availGens.map((gn) => `<option value="${esc(gn)}" ${r["太守"] === gn ? "selected" : ""}>${esc(gn)}</option>`).join("")}
                </select></td>
                <td>
                  <button type="button" class="mini-btn" data-decree="兴修农桑" data-reg="${esc(r["名称"])}" ${disDecree ? "disabled" : ""}>兴农</button>
                  <button type="button" class="mini-btn" data-decree="安抚归顺" data-reg="${esc(r["名称"])}" ${disDecree ? "disabled" : ""}>安抚</button>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;
      for (const s of drawerContent.querySelectorAll("select[data-gov-reg]")) {
        s.addEventListener("change", () => apiPost("/api/action/governance", { op: "appoint", region: s.dataset.govReg, general: s.value || null }));
      }
      for (const b of drawerContent.querySelectorAll("button[data-decree]")) {
        b.addEventListener("click", () => apiPost("/api/action/governance", { op: "decree", decree: b.dataset.decree, region: b.dataset.reg || null }));
      }
      return;
    }

    if (activeDrawer === "politics") {
      const p = st["政治"] || {};
      const cl = p["派系向心"] || {};
      drawerTitle.textContent = `朝议与人物 · ${p["朝议态势"] || ""}`;
      drawerContent.innerHTML = `
        <div class="kpi-strip">
          ${Object.entries(cl).map(([k, v]) => `<div class="kpi-box"><div class="k">${esc(k)}</div><div class="v">${v}</div></div>`).join("")}
        </div>
        <div class="action-bar">
          <button type="button" class="mini-btn seal" id="btn-reconcile" ${p["本回合已朝议"] || st["结局"] ? "disabled" : ""}>朝议调和（耗粮 8 · 安抚最低派系+12）</button>
        </div>
        <table class="data-table">
          <thead><tr><th>人物</th><th>派系</th><th>品阶</th><th>功勋/可用</th><th>统/政</th><th>论功晋爵</th></tr></thead>
          <tbody>
            ${(p["人物列表"] || []).map((x) => `
              <tr>
                <td><strong>${esc(x["姓名"])}</strong></td>
                <td>${esc(x["派系"])}</td>
                <td style="color:var(--hud-accent-gold)">${esc(x["品阶"])}</td>
                <td style="font-family:var(--font-mono)">${x["功勋"]} / ${x["可用功勋"]}</td>
                <td style="font-family:var(--font-mono)">${x["统御"]} / ${x["内政"]}</td>
                <td>
                  <button type="button" class="mini-btn" data-prom="${esc(x["姓名"])}" data-attr="统御" ${!x["可晋爵"] ? "disabled" : ""}>统御+1</button>
                  <button type="button" class="mini-btn" data-prom="${esc(x["姓名"])}" data-attr="内政" ${!x["可晋爵"] ? "disabled" : ""}>内政+1</button>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;
      document.getElementById("btn-reconcile")?.addEventListener("click", () => apiPost("/api/action/politics", { op: "reconcile" }));
      for (const b of drawerContent.querySelectorAll("button[data-prom]")) {
        b.addEventListener("click", () => apiPost("/api/action/politics", { op: "promote", general: b.dataset.prom, attr: b.dataset.attr }));
      }
      return;
    }

    if (activeDrawer === "chronicle") {
      const hist = st["国势历史"] || [];
      const chron = (st["事件"] || {})["编年史"] || [];
      const last = hist[hist.length - 1] || {};
      drawerTitle.textContent = "国势走势与《本局编年史》";
      drawerContent.innerHTML = `
        <div class="kpi-strip">
          <div class="kpi-box"><div class="k">控城 / 控县</div><div class="v">${last["控制城池"] ?? st["控制城池"]} 城 / ${last["控制县数"] ?? 0} 县</div></div>
          <div class="kpi-box"><div class="k">战区雄关</div><div class="v" style="font-size:13px">${esc((st["核心雄关"] || []).filter((g) => g["归属"] === st["玩家势力"]).map((g) => g["名称"].split("·")[0]).join(" / ") || "无")}</div></div>
          <div class="kpi-box"><div class="k">东吴外交</div><div class="v" style="font-size:15px">${esc(st["全局"]?.["东吴外交倾向"] || "观望")} ${st["已结盟"] ? "(已结盟)" : ""}</div></div>
        </div>
        <div style="font-family:var(--font-serif);color:var(--hud-accent-gold);font-size:15px;">《本局编年史》（共 ${chron.length} 记）</div>
        <div class="log-box">
          ${chron.slice().reverse().map((c) => `<div><strong>[${esc(c["日期"])}] ${esc(c["标题"])}</strong> — ${esc(c["摘要"])}</div>`).join("") || "尚无纪事。"}
        </div>
        <div style="font-family:var(--font-serif);color:var(--hud-accent-gold);font-size:15px;">近期战报</div>
        <div class="log-box">
          ${(SNAP.logs || []).slice().reverse().map((l) => `<div>${esc(l)}</div>`).join("") || "暂无战报。"}
        </div>
      `;
      return;
    }

    if (activeDrawer === "frontier") {
      const list = st["前沿县列表"] || [];
      const used = Boolean(st["本回合已攻前沿县"]);
      const linkedCount = list.filter((f) => Boolean(f["关联大城"])).length;
      const drawerSub = document.getElementById("drawer-sub");
      drawerTitle.textContent = "前沿偏师名录 · 逐县拓土";
      if (drawerSub) drawerSub.textContent = "与我方疆域严格共边接壤的敌控前沿县（每回合限攻 1 县，不占大事）";
      drawerContent.innerHTML = `
        <div class="kpi-strip">
          <div class="kpi-box"><div class="k">共边前沿县</div><div class="v">${list.length} 县</div></div>
          <div class="kpi-box"><div class="k">本回合偏师名额</div><div class="v" style="color:${used ? "var(--hud-text-secondary)" : "#7ce6b0"}">${used ? "已行偏师" : "待命可攻"}</div></div>
          <div class="kpi-box"><div class="k">削弱大城要冲</div><div class="v" style="color:var(--hud-accent-gold)">${linkedCount} 处</div></div>
        </div>
        <div class="frontier-card-grid">
          ${list.map((f) => `
            <article class="frontier-card">
              <div class="frontier-card-head">
                <div>
                  <div class="fc-name">⚔ ${esc(f["县名"])}</div>
                  <div class="fc-region">${esc(f["郡名"])} · ${esc(f["州名"])}</div>
                </div>
                <span class="tag-chip ${f["河谷走廊"] ? "good" : "gold"}">${f["河谷走廊"] ? "河谷走廊" : `山道 ${f["最小坡度"]}°`}</span>
              </div>
              <div class="fc-meta">
                ${f["关联大城"] ? `<span class="tag-chip gold">克复削弱「${esc(f["关联大城"])}」并通补给</span>` : `<span class="tag-chip">拓展前线共边补给通道</span>`}
              </div>
              <div class="fc-foot">
                <span class="fc-def">县防 <strong>${Number(f["守备值"]).toLocaleString()}</strong></span>
                <button type="button" class="mini-btn seal" data-fraid="${esc(f["entity_id"])}" ${used || st["结局"] ? "disabled" : ""}>偏师推演 →</button>
              </div>
            </article>
          `).join("") || '<div style="grid-column:1/-1;text-align:center;padding:24px;color:var(--hud-text-secondary)">当前无共边敌控前沿县，可先攻占敌方大城或调整战线。</div>'}
        </div>
      `;
      for (const b of drawerContent.querySelectorAll("button[data-fraid]")) {
        b.addEventListener("click", () => {
          AncientAudio.play("click");
          dlgDrawer.close();
          openFrontierRaidModal(b.dataset.fraid);
        });
      }
      return;
    }

    if (activeDrawer === "menu") {
      const drawerSub = document.getElementById("drawer-sub");
      drawerTitle.textContent = "存档玉简与剧本快切";
      if (drawerSub) drawerSub.textContent = "三槽位存档与单文件 exe 共用 saves/ 目录，支持跨年代无损读档";
      const sealChars = ["壹", "贰", "叁"];
      const eraGroups = [
        { era: "208-09", label: "208 · 赤壁前夕" },
        { era: "219-08", label: "219 · 襄樊威震" },
        { era: "228-02", label: "228 · 出师北伐" },
      ];
      drawerContent.innerHTML = `
        <div class="drawer-sec-title">
          <span>三槽位玉简存档</span>
          <div style="display:flex;gap:8px;">
            <button type="button" class="mini-btn" id="btn-drawer-shortcuts">快捷键指南 (H)</button>
            <button type="button" class="mini-btn" id="btn-drawer-launcher">返回择主门面</button>
          </div>
        </div>
        <div class="save-slot-grid">
          ${(SNAP.slots || []).map((sl, idx) => `
            <article class="save-card ${sl["有档"] ? "" : "empty"}">
              <div class="save-card-head">
                <span class="save-seal"><span class="save-seal-badge">${sealChars[idx] || (idx + 1)}</span>${esc(sl["显示名"])}</span>
                <span class="save-status-pill">${esc(sl["状态"])}</span>
              </div>
              <div class="save-summary">${sl["有档"] ? esc(sl["摘要"] || "已存档") : "空槽位 · 随时封存当前军政进度"}</div>
              <div class="save-actions">
                <button type="button" class="mini-btn seal" data-save="${esc(sl["槽位"])}">封存此槽</button>
                <button type="button" class="mini-btn" data-load="${esc(sl["槽位"])}" ${!sl["有档"] ? "disabled" : ""}>启封读档</button>
              </div>
            </article>
          `).join("")}
        </div>
        <div class="drawer-sec-title" style="margin-top:8px;">
          <span>快速切换历史年代与阵营剧本（共 ${(SNAP.scenarios || []).length} 套）</span>
        </div>
        <div class="era-sc-groups">
          ${eraGroups.map((eg) => {
            const list = (SNAP.scenarios || []).filter((sc) => sc["历史切面"] === eg.era);
            if (!list.length) return "";
            return `
              <div class="era-sc-row">
                <div class="era-sc-label">${esc(eg.label)}</div>
                <div class="era-sc-btns">
                  ${list.map((sc) => `
                    <button type="button" class="mini-btn ${sc["剧本标识"] === st["剧本标识"] ? "seal" : ""}" data-sc="${esc(sc["剧本标识"])}">
                      ${esc(sc["默认阵营"])} · ${esc((sc["剧本名称"] || "").split("·").pop().trim())}
                    </button>
                  `).join("")}
                </div>
              </div>
            `;
          }).join("")}
        </div>
      `;
      document.getElementById("btn-drawer-shortcuts")?.addEventListener("click", () => {
        dlgDrawer.close();
        openShortcutsModal();
      });
      document.getElementById("btn-drawer-launcher")?.addEventListener("click", () => {
        dlgDrawer.close();
        openLauncher();
      });
      for (const b of drawerContent.querySelectorAll("button[data-sc]")) {
        b.addEventListener("click", async () => {
          AncientAudio.play("seal");
          hideTurnBrief();
          await apiPost("/api/action/scenario", { scenario_id: b.dataset.sc });
          dlgDrawer.close();
        });
      }
      for (const b of drawerContent.querySelectorAll("button[data-save]")) {
        b.addEventListener("click", () => {
          AncientAudio.play("seal");
          apiPost("/api/action/save", { slot: b.dataset.save });
        });
      }
      for (const b of drawerContent.querySelectorAll("button[data-load]")) {
        b.addEventListener("click", async () => {
          AncientAudio.play("click");
          hideTurnBrief();
          await apiPost("/api/action/load", { slot: b.dataset.load });
          dlgDrawer.close();
        });
      }
    }
  }

  // ── 7.5 Screen 00 开局年代与阵营选择门面控制器 ──
  const launcherEl = document.getElementById("launcher-overlay");

  function openLauncher() {
    hideTurnBrief();
    document.body.classList.add("in-launcher");
    launcherEl.classList.remove("hidden");
    renderLauncher();
  }

  function closeLauncher() {
    document.body.classList.remove("in-launcher");
    launcherEl.classList.add("hidden");
  }

  function renderLauncher() {
    if (!SNAP || !SNAP.scenario_cards) return;
    const cards = SNAP.scenario_cards;
    for (const btn of document.querySelectorAll(".era-node[data-era]")) {
      btn.classList.toggle("active", btn.dataset.era === selectedEra);
    }

    const eraCards = cards.filter((c) => c.era === selectedEra);
    if (!eraCards.some((c) => c.id === selectedScenarioId) && eraCards.length) {
      selectedScenarioId = eraCards[0].id;
    }

    const fWrap = document.getElementById("launcher-factions");
    const subMap = {
      "蜀汉": "绝境巴蜀 · 汉青",
      "曹魏": "挟势中原 · 玄蓝",
      "东吴": "雄踞江东 · 丹赤",
    };
    const clrMap = {
      "蜀汉": "var(--faction-shu)",
      "曹魏": "var(--faction-wei)",
      "东吴": "var(--faction-wu)",
    };
    fWrap.innerHTML = eraCards.map((c) => `
      <button type="button" class="faction-plaque ${c.id === selectedScenarioId ? "active" : ""}" data-sid="${esc(c.id)}" data-f="${esc(c.faction)}" style="--f-clr:${clrMap[c.faction] || "var(--hud-border-gold)"}">
        <span class="plaque-bar"></span>
        <span class="plaque-emb">${esc(c.faction === "东吴" ? "吴" : c.faction[0])}</span>
        <span>
          <span class="plaque-name">${esc(c.faction === "东吴" ? "孙吴" : c.faction)} · ${esc(c.title_short)}</span><br>
          <span class="plaque-sub">${esc(subMap[c.faction] || c.era)}</span>
        </span>
      </button>
    `).join("");

    for (const b of fWrap.querySelectorAll("button[data-sid]")) {
      b.addEventListener("click", () => {
        selectedScenarioId = b.dataset.sid;
        renderLauncher();
      });
    }

    const cur = eraCards.find((c) => c.id === selectedScenarioId) || cards[0];
    if (!cur) return;

    document.getElementById("brief-banner").src = cur.banner;
    document.getElementById("brief-title").textContent = cur.name;
    document.getElementById("brief-hook").textContent = cur.tagline;

    const troopPct = Math.min(100, Math.max(18, Math.round((cur.troops / 36000) * 100)));
    const grainPct = Math.min(100, Math.max(18, Math.round((cur.grain / 140) * 100)));
    const coinPct = Math.min(100, Math.max(20, Math.round((cur.coins / 500) * 100)));
    document.getElementById("brief-bar-troops").style.width = `${troopPct}%`;
    document.getElementById("brief-val-troops").textContent = cur.troops.toLocaleString();
    document.getElementById("brief-bar-grain").style.width = `${grainPct}%`;
    document.getElementById("brief-val-grain").textContent = String(cur.grain);
    document.getElementById("brief-bar-coins").style.width = `${coinPct}%`;
    document.getElementById("brief-val-coins").textContent = `${cur.coins} 贯`;

    document.getElementById("brief-unit").textContent = cur.special_unit;
    document.getElementById("brief-target").textContent = cur.target;
    document.getElementById("brief-generals").innerHTML = (cur.generals || [])
      .map((gn) => `<span class="tag-chip gold">${esc(gn)}</span>`).join("");

    const hasSave = (SNAP.slots || []).some((sl) => sl["有档"]);
    const contBtn = document.getElementById("btn-launcher-continue");
    contBtn.disabled = !hasSave;
    contBtn.title = hasSave ? "打开存档槽位继续旧局" : "当前暂无可用存档";

    const hallBadge = document.getElementById("launcher-hall-badge");
    if (hallBadge && SNAP.achievements) {
      hallBadge.textContent = `${SNAP.achievements["已获勋章数"] || 0}/${SNAP.achievements["勋章总数"] || 8}`;
    }
  }

  for (const eb of document.querySelectorAll(".era-node[data-era]")) {
    eb.addEventListener("click", () => {
      if (eb.disabled) return;
      selectedEra = eb.dataset.era;
      renderLauncher();
    });
  }

  document.getElementById("btn-launcher-start").addEventListener("click", async () => {
    AncientAudio.play("seal");
    const res = await apiPost("/api/action/scenario", { scenario_id: selectedScenarioId });
    if (res.ok) {
      closeLauncher();
      if (SNAP && SNAP.state) {
        showCeremony(SNAP.state["剧本名称"] || "九州经略", `${SNAP.state["日期"] || ""} · 执印启幕`, "turn");
      }
    }
  });

  document.getElementById("btn-launcher-continue").addEventListener("click", () => {
    closeLauncher();
    openDrawer("menu");
  });

  document.getElementById("btn-open-launcher").addEventListener("click", openLauncher);

  // ── 7.8 非阻塞「上回军政简报」悬浮卡 & 全局单键快捷键体系 ──
  const turnBriefEl = document.getElementById("turn-brief-card");
  const dlgShortcuts = document.getElementById("dlg-shortcuts");
  const supportsPopover = Boolean(turnBriefEl && typeof turnBriefEl.showPopover === "function");

  function isTurnBriefOpen() {
    if (!turnBriefEl) return false;
    if (supportsPopover) {
      try { return turnBriefEl.matches(":popover-open"); } catch (_) {}
    }
    return turnBriefEl.classList.contains("is-open");
  }

  function hideTurnBrief() {
    if (!turnBriefEl) return;
    if (supportsPopover) {
      try { if (turnBriefEl.matches(":popover-open")) turnBriefEl.hidePopover(); } catch (_) {}
    }
    turnBriefEl.classList.remove("is-open");
  }

  function showTurnBrief(report) {
    if (!turnBriefEl || !report) return;
    const d = report.deltas || {};
    document.getElementById("tb-period").textContent =
      `${report.prev_date || ""} → ${report.new_date || ""}（${report.season || ""} · 第${report.new_turn || ""}回）`;

    const fmtDelta = (val, suffix = "", invertGood = false) => {
      const n = Number(val || 0);
      if (n === 0) return { text: `0${suffix}`, cls: "" };
      const sign = n > 0 ? "+" : "";
      const isGood = invertGood ? n < 0 : n > 0;
      return { text: `${sign}${n.toLocaleString()}${suffix}`, cls: isGood ? "pos" : "neg" };
    };

    const items = [
      { k: "兵力变化", ...fmtDelta(d.troops) },
      { k: "粮草净变", ...fmtDelta(d.grain) },
      { k: "钱帛入库", ...fmtDelta(d.coins, "贯"), sub: d.tax ? `商税 +${d.tax}` : "" },
      { k: "民心起伏", ...fmtDelta(d.morale, "%") },
      { k: "敌军压力", ...fmtDelta(d.pressure, "", true) },
      { k: "治境人口", ...fmtDelta(d.population) },
    ];
    document.getElementById("tb-deltas").innerHTML = items.map((it) => `
      <div class="tb-delta-box">
        <span class="dk">${esc(it.k)}</span>
        <span class="dv ${it.cls}">${esc(it.text)}</span>
        ${it.sub ? `<span class="ds">${esc(it.sub)}</span>` : ""}
      </div>
    `).join("");

    const evWrap = document.getElementById("tb-events");
    const newEvs = report.new_events || [];
    if (newEvs.length) {
      evWrap.hidden = false;
      evWrap.innerHTML = `<span style="font-size:11px;color:#f5c8be;font-weight:700;">新抵奏折：</span>` +
        newEvs.map((t) => `<button type="button" class="tb-ev-btn">${esc(t)}</button>`).join("");
      for (const btn of evWrap.querySelectorAll(".tb-ev-btn")) {
        btn.addEventListener("click", () => {
          hideTurnBrief();
          openMemorialModal();
        });
      }
    } else {
      evWrap.hidden = true;
      evWrap.innerHTML = "";
    }

    const highs = (report.highlights || []).slice(-6);
    const ul = document.getElementById("tb-highlights");
    ul.innerHTML = highs.map((line) => {
      const clean = String(line).replace(/^【[^】]+】/, "");
      const isAlert = /告急|失守|粮荒|冻伤|背刺|进攻|报复|压境|减损/.test(clean);
      const isGood = /克复|击退|攻占|屯田|练兵|商税|农桑|入录|归队/.test(clean);
      const cls = isAlert ? "alert" : (isGood ? "good" : "");
      return `<li class="${cls}">${esc(clean)}</li>`;
    }).join("") || `<li>本回合军政平稳，无额外异动。</li>`;

    if (supportsPopover) {
      try { if (!turnBriefEl.matches(":popover-open")) turnBriefEl.showPopover(); } catch (_) {}
    }
    turnBriefEl.classList.add("is-open");
  }

  function toggleTurnBrief() {
    if (!SNAP || !SNAP.last_turn_report) {
      showToast("本局尚无上回军政简报（结束首个回合后生成）。");
      return;
    }
    if (isTurnBriefOpen()) hideTurnBrief();
    else showTurnBrief(SNAP.last_turn_report);
  }

  document.getElementById("btn-tb-close")?.addEventListener("click", hideTurnBrief);
  document.getElementById("btn-turn-brief")?.addEventListener("click", () => {
    AncientAudio.play("click");
    toggleTurnBrief();
  });

  function openShortcutsModal() {
    if (!dlgShortcuts) return;
    if (dlgShortcuts.open) dlgShortcuts.close();
    else {
      closeAllModals();
      dlgShortcuts.showModal();
    }
  }
  document.getElementById("btn-shortcuts")?.addEventListener("click", () => {
    AncientAudio.play("click");
    openShortcutsModal();
  });
  document.getElementById("btn-shortcuts-close")?.addEventListener("click", () => dlgShortcuts?.close());

  function closeAllModals(exceptDlg = null) {
    for (const d of document.querySelectorAll("dialog[open]")) {
      if (d !== exceptDlg) d.close();
    }
  }

  window.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    if (!launcherEl.classList.contains("hidden")) return;
    const tag = (e.target && e.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.target?.isContentEditable) return;

    const k = e.key;
    const low = k.toLowerCase();
    const anyModalOpen = Boolean(document.querySelector("dialog[open]"));

    if (k === "Escape" && !anyModalOpen && isTurnBriefOpen()) {
      hideTurnBrief();
      return;
    }
    if (k === "?" || low === "h") {
      e.preventDefault();
      AncientAudio.play("click");
      openShortcutsModal();
      return;
    }
    const dockMap = {
      "1": ["generals", dlgGenerals],
      "2": ["governance", dlgGovernance],
      "3": ["economy", dlgTreasury],
      "4": ["politics", dlgPolitics],
      "5": ["chronicle", dlgChronicle],
    };
    if (dockMap[k]) {
      e.preventDefault();
      AncientAudio.play("click");
      const [name, targetDlg] = dockMap[k];
      if (targetDlg && targetDlg.open) targetDlg.close();
      else {
        closeAllModals();
        openDrawer(name);
      }
      return;
    }
    if (low === "s") {
      e.preventDefault();
      AncientAudio.play("click");
      if (dlgStrategy.open) dlgStrategy.close();
      else {
        closeAllModals();
        openStrategyModal();
      }
      return;
    }
    if (low === "m") {
      e.preventDefault();
      AncientAudio.play("click");
      if (dlgMemorial.open) dlgMemorial.close();
      else {
        closeAllModals();
        openMemorialModal();
      }
      return;
    }
    if (low === "f") {
      e.preventDefault();
      AncientAudio.play("click");
      if (dlgDrawer.open && activeDrawer === "frontier") dlgDrawer.close();
      else {
        closeAllModals();
        openDrawer("frontier");
      }
      return;
    }
    if (low === "b") {
      e.preventDefault();
      AncientAudio.play("click");
      toggleTurnBrief();
      return;
    }
    if (low === "r" && !anyModalOpen) {
      e.preventDefault();
      AncientAudio.play("click");
      resetMapView();
      return;
    }
    if (k === " " && !anyModalOpen && tag !== "BUTTON") {
      const campBtn = document.getElementById("btn-campaign");
      if (campBtn && !campBtn.disabled) {
        e.preventDefault();
        AncientAudio.play("click");
        openBattleModal();
      }
    }
  });

  // ── 8. 按钮绑定与启动加载 ──
  for (const b of document.querySelectorAll(".dock-btn")) {
    b.addEventListener("click", () => {
      AncientAudio.play("click");
      openDrawer(b.dataset.drawer);
    });
  }
  document.getElementById("btn-frontier").addEventListener("click", () => { AncientAudio.play("click"); openDrawer("frontier"); });
  document.getElementById("btn-menu").addEventListener("click", () => { AncientAudio.play("click"); openDrawer("menu"); });
  document.getElementById("btn-strategy").addEventListener("click", () => { AncientAudio.play("click"); openStrategyModal(); });
  document.getElementById("btn-campaign").addEventListener("click", () => { AncientAudio.play("click"); openBattleModal(); });
  document.getElementById("btn-end-turn").addEventListener("click", async () => {
    AncientAudio.play("turn");
    clearMarchRoute();
    const res = await apiPost("/api/action/end_turn", {});
    if (res.ended && res.ending) {
      hideTurnBrief();
      showToast(`【结局】${res.ending}`, false);
      showCeremony("青史留名", res.ending, "victory");
      openChronicleModal();
    } else if (SNAP && SNAP.state) {
      showCeremony(SNAP.state["日期"] || "新回合", `${SNAP.state["季节"] || ""} · 第 ${SNAP.state["回合"]}/${SNAP.state["总回合"]} 回合`, "turn");
      if (res.turn_report) showTurnBrief(res.turn_report);
    }
  });

  function dispatchAlertAction(kind, payload) {
    AncientAudio.play("click");
    alertExpanded = false;
    renderIntelAlerts();
    if (kind === "strategy") {
      activeStrategyTab = payload === "diplomacy" ? "diplomacy" : "schemes";
      openStrategyModal();
    } else if (kind === "generals") {
      openDrawer("generals");
    } else if (kind === "economy") {
      openDrawer("economy");
    } else if (kind === "governance") {
      openDrawer("governance");
    }
  }

  function renderIntelAlerts() {
    const wrap = document.getElementById("hud-alert-strip");
    if (!wrap || !SNAP) return;
    const alerts = (SNAP.state && SNAP.state["敌情预警"]) || [];
    if (!alerts.length) {
      wrap.hidden = true;
      wrap.innerHTML = "";
      alertExpanded = false;
      return;
    }
    wrap.hidden = false;
    const top = alerts[0];
    const rest = alerts.slice(1);
    if (!rest.length) alertExpanded = false;

    wrap.innerHTML = `
      <div class="alert-pill ${esc(top.level)}">
        <span class="alert-tag">${esc(top.tag)}</span>
        <span class="alert-text" title="${esc(top.text)}">${esc(top.text)}</span>
        <button type="button" class="alert-cta" data-ak="${esc(top.action_kind)}" data-ap="${esc(top.action_payload || "")}">${esc(top.action_label)}</button>
        ${rest.length ? `<button type="button" class="alert-more-btn" id="btn-alert-more" aria-expanded="${alertExpanded ? "true" : "false"}">${alertExpanded ? "收起" : `+${rest.length} 项`}</button>` : ""}
      </div>
      ${rest.length ? `
        <div class="alert-dropdown" id="hud-alert-dropdown" ${alertExpanded ? "" : "hidden"}>
          ${rest.map((a) => `
            <div class="alert-drop-row ${esc(a.level)}">
              <span><strong>[${esc(a.tag)}]</strong> ${esc(a.text)}</span>
              <button type="button" class="alert-cta" data-ak="${esc(a.action_kind)}" data-ap="${esc(a.action_payload || "")}">${esc(a.action_label)}</button>
            </div>
          `).join("")}
        </div>
      ` : ""}
    `;

    wrap.querySelector("#btn-alert-more")?.addEventListener("click", () => {
      AncientAudio.play("click");
      alertExpanded = !alertExpanded;
      renderIntelAlerts();
    });
    for (const b of wrap.querySelectorAll("button.alert-cta")) {
      b.addEventListener("click", () => dispatchAlertAction(b.dataset.ak, b.dataset.ap));
    }
  }

  // ── 7.9 九州功业榜弹窗控制器（跨局勋章殿堂 + 8 剧本通关录） ──
  const dlgHall = document.getElementById("dlg-hall");

  function renderHallModal() {
    if (!SNAP || !SNAP.achievements) return;
    const h = SNAP.achievements;
    document.getElementById("hall-kpi-strip").innerHTML = `
      <div class="kpi-box"><div class="k">战略勋章</div><div class="v" style="color:var(--hud-accent-gold)">${h["已获勋章数"]} / ${h["勋章总数"]}</div></div>
      <div class="kpi-box"><div class="k">历代通关剧本</div><div class="v" style="color:#7ce6b0">${h["已通剧本数"]} / ${h["剧本总数"]}</div></div>
      <div class="kpi-box"><div class="k">累计完成战局</div><div class="v">${h["累计通关次"]} 局</div></div>
    `;

    document.getElementById("hall-medals-grid").innerHTML = (h["勋章列表"] || []).map((m) => `
      <article class="medal-card ${m["已获得"] ? "unlocked" : ""}">
        <div class="medal-head">
          <span class="medal-seal" aria-hidden="true">${esc(m["印字"])}</span>
          <div>
            <div class="medal-name">${esc(m["名称"])}</div>
            <div class="medal-state">${m["已获得"] ? `✓ ${esc(m["获得时间"] || "已点亮")}` : "尚未点亮"}</div>
          </div>
        </div>
        <div class="medal-cond">${esc(m["已获得"] && m["说明"] ? m["说明"] : m["条件"])}</div>
      </article>
    `).join("");

    const scWrap = document.getElementById("hall-scenarios-grid");
    scWrap.innerHTML = (h["剧本记录"] || []).map((sc) => `
      <article class="hall-sc-card ${sc["已通关"] ? "cleared" : ""}">
        <div>
          <div class="hsc-title">${esc(sc["历史切面"])} · ${esc(sc["默认阵营"])} · ${esc((sc["剧本名称"] || "").split("·").pop().trim())}</div>
          <div class="hsc-meta">${sc["已通关"] ? `最佳：${esc(sc["最佳评级"])}${sc["最短胜局回合"] ? ` · 最短 ${sc["最短胜局回合"]} 回` : ""} · 峰值兵力 ${Number(sc["最高兵力"] || 0).toLocaleString()}` : "尚未留下通关纪录"}</div>
        </div>
        <div class="hsc-right">
          <span class="tag-chip ${sc["已通关"] ? "good" : ""}">${esc(sc["最佳评级"] || "未启")}</span>
          <button type="button" class="mini-btn seal" data-hall-sc="${esc(sc["剧本标识"])}">执印挑战</button>
        </div>
      </article>
    `).join("");

    for (const b of scWrap.querySelectorAll("button[data-hall-sc]")) {
      b.addEventListener("click", async () => {
        AncientAudio.play("seal");
        hideTurnBrief();
        const res = await apiPost("/api/action/scenario", { scenario_id: b.dataset.hallSc });
        if (res.ok) {
          dlgHall.close();
          closeLauncher();
          if (SNAP && SNAP.state) {
            showCeremony(SNAP.state["剧本名称"] || "九州经略", `${SNAP.state["日期"] || ""} · 执印启幕`, "turn");
          }
        }
      });
    }
  }

  function openHallModal() {
    if (!dlgHall) return;
    renderHallModal();
    if (!dlgHall.open) dlgHall.showModal();
  }

  document.getElementById("btn-launcher-hall")?.addEventListener("click", () => {
    AncientAudio.play("click");
    openHallModal();
  });
  document.getElementById("btn-chronicle-hall")?.addEventListener("click", () => {
    AncientAudio.play("click");
    dlgChronicle.close();
    openHallModal();
  });
  document.getElementById("btn-hall-close")?.addEventListener("click", () => dlgHall?.close());

  function renderAll() {
    if (!SNAP) return;
    renderHUD();
    renderIntelAlerts();
    renderPasses();
    renderFrontierOverlay();
    renderCities();
    if (!launcherEl.classList.contains("hidden")) renderLauncher();
    if (dlgHall && dlgHall.open) renderHallModal();
    if (dlgTreasury.open) renderTreasuryModal();
    if (dlgGenerals.open) renderGeneralsModal();
    if (dlgChronicle.open) renderChronicleModal();
    if (dlgGovernance.open) renderGovernanceModal();
    if (dlgPolitics.open) renderPoliticsModal();
    if (dlgStrategy.open) renderStrategyModal();
    if (dlgDrawer.open && activeDrawer) renderDrawerContent();
  }

  async function boot() {
    SNAP = await apiGet("/api/state");
    renderAll();
  }

  boot();
})();
