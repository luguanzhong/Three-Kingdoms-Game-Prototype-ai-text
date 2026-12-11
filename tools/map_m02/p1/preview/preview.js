"use strict";

const canvas = document.querySelector("#map");
const context = canvas.getContext("2d");
const details = document.querySelector("#details");
const position = document.querySelector("#position");
const statusLine = document.querySelector("#status");
const controls = Array.from(document.querySelectorAll('input[type="checkbox"]'));
const visible = new Set(controls.filter(input => input.checked).map(input => input.value));
const palette = {
  rivers: "#155a78", surfaces: "#67b5d0", classic_lines: "#ad6029",
  classic_lakes: "#bd8558", questions: "#a12d59"
};
const entityNames = {
  "lake-system-dongting":"洞庭湖连通常年水体",
  "lake-datong":"大通湖", "lake-honghu":"洪湖", "river-xiang":"湘江",
  "river-zi":"资水", "river-yuan":"沅江", "river-li":"澧水", "river-yangtze":"长江相关河段"
};
const classLabels = {
  "connected_lake_system_water":"多个湖区及河流扩展水域",
  "independent_lake_candidate":"独立湖面候选",
  "river_surface_candidate":"河流水面候选",
  "unclassified_permanent_water":"常年水体，身份待核"
};
const issueLabels = {
  identity_corridor_gap_native_reach:"原生河段通过拓扑相连，名称归属待核",
  overlapping_name_proposals:"同一河段有多个名称候选",
  lake_subregion_boundaries_unconfirmed:"东、南、西洞庭湖的水面分界待核",
  downstream_location_unconfirmed:"下游位置未确认",
  source_outlet:"模型源数据的出水端"
};
const state = { x: 0, y: 0, scale: 480, w: 1, h: 1 };
const tileCache = new Map();
const tileRequests = new Map();
let index;
let visibleTiles = [];
let drawRevision = 0;
let drag;

window.receiveP1Tile = ([level, key, groups]) => {
  const entry = level + "/" + key;
  tileCache.set(entry, groups);
  if (tileCache.size > 250) tileCache.delete(tileCache.keys().next().value);
};

function requestTile(level, key) {
  const entry = level + "/" + key;
  if (tileCache.has(entry)) {
    const groups = tileCache.get(entry);
    tileCache.delete(entry);
    tileCache.set(entry, groups);
    return Promise.resolve(groups);
  }
  if (tileRequests.has(entry)) return tileRequests.get(entry);
  const request = new Promise((resolve, reject) => {
    const tag = document.createElement("script");
    tag.src = "tiles/" + entry + ".js";
    tag.onload = () => {
      tag.remove();
      const groups = tileCache.get(entry);
      if (groups) resolve(groups);
      else reject(new Error("图块无数据 " + entry));
    };
    tag.onerror = () => { tag.remove(); reject(new Error("无法读取图块 " + entry)); };
    document.head.append(tag);
  }).finally(() => tileRequests.delete(entry));
  tileRequests.set(entry, request);
  return request;
}

function viewportTiles() {
  const level = state.scale >= 170 ? "overview" : "fine";
  const {grid_m: side, tiles} = index.levels[level];
  const [left,bottom] = screenToWorld(0,state.h);
  const [right,top] = screenToWorld(state.w,0);
  const keys = [];
  for (let x = Math.floor(left/side); x <= Math.floor(right/side); x++) {
    for (let y = Math.floor(bottom/side); y <= Math.floor(top/side); y++) {
      const key = x + "_" + y;
      if (tiles[key]) keys.push(key);
    }
  }
  return {level, keys};
}

function screenToWorld(x,y) {
  return [state.x + (x-state.w/2)*state.scale, state.y - (y-state.h/2)*state.scale];
}

function worldToScreen(x,y) {
  return [(x-state.x)/state.scale+state.w/2,(state.y-y)/state.scale+state.h/2];
}

function lonLat(x,y) {
  const p = index.projection;
  const radius = Math.hypot(x,p.origin-y);
  const angle = Math.atan2(x,p.origin-y);
  const latitude = 2*Math.atan((p.f/radius)**(1/p.n))-Math.PI/2;
  return [p.central+angle/p.n*180/Math.PI,latitude*180/Math.PI];
}

function projected(lon,lat) {
  const p = index.projection;
  const scale = p.f / Math.tan(Math.PI/4+lat*Math.PI/360)**p.n;
  const angle = p.n*(lon-p.central)*Math.PI/180;
  return [scale*Math.sin(angle),p.origin-scale*Math.cos(angle)];
}

function drawPath(coords) {
  context.moveTo(...worldToScreen(coords[0],coords[1]));
  for(let i=2;i<coords.length;i+=2) {
    context.lineTo(...worldToScreen(coords[i],coords[i+1]));
  }
}

function renderGrid() {
  context.fillStyle="#f3f5ed";
  context.fillRect(0,0,state.w,state.h);
  const spacing = state.scale>=240 ? 50000 : state.scale>=75 ? 20000 : 5000;
  const [left,bottom] = screenToWorld(0,state.h);
  const [right,top] = screenToWorld(state.w,0);
  context.beginPath();
  context.strokeStyle="#dce6df";
  context.lineWidth=1;
  for(let x=Math.ceil(left/spacing)*spacing;x<right;x+=spacing) {
    const [sx]=worldToScreen(x,0);
    context.moveTo(sx,0);context.lineTo(sx,state.h);
  }
  for(let y=Math.ceil(bottom/spacing)*spacing;y<top;y+=spacing) {
    const sy=worldToScreen(0,y)[1];
    context.moveTo(0,sy);context.lineTo(state.w,sy);
  }
  context.stroke();
}

function paint(groups) {
  renderGrid();
  const layers = ["surfaces","classic_lakes","rivers","classic_lines","questions"];
  for(const layer of layers) {
    if(!visible.has(layer)) continue;
    context.fillStyle=palette[layer];
    context.strokeStyle=palette[layer];
    context.lineCap="round";
    for(const tile of groups) {
      for(const [id,geometry] of (tile[layer] || [])) {
        context.beginPath();
        if(layer==="questions") {
          context.arc(...worldToScreen(geometry[0],geometry[1]),4.5,0,2*Math.PI);
          context.fill();
        } else if(layer==="surfaces" || layer==="classic_lakes") {
          for(const ring of geometry) {
            drawPath(ring);
            context.closePath();
          }
          context.globalAlpha=layer==="surfaces" ? .68 : .32;
          context.fill("evenodd");
          context.globalAlpha=1;
        } else {
          const named=index.catalog[id].candidate_river_id;
          context.lineWidth=layer==="classic_lines" ? 1.5 : named ? 1.55 : .68;
          context.globalAlpha=layer==="classic_lines" || named ? .92 : .50;
          drawPath(geometry);
          context.stroke();
          context.globalAlpha=1;
        }
      }
    }
  }
  const namedPlaces=[["常德",111.69,29.05],["益阳",112.35,28.56],["长沙",112.97,28.20],
                     ["岳阳",113.13,29.37],["荆州",112.24,30.34]];
  context.font="12px Microsoft YaHei, sans-serif";
  context.textAlign="center";
  for(const [label,lon,lat] of namedPlaces) {
    const [x,y]=worldToScreen(...projected(lon,lat));
    if(x<15||y<20||x>state.w-15||y>state.h-36) continue;
    context.strokeStyle="#f3f5ed";context.lineWidth=3;
    context.fillStyle="#3b544f";context.strokeText(label,x,y-5);context.fillText(label,x,y-5);
    context.beginPath();context.arc(x,y,2,0,2*Math.PI);context.fill();
  }
  const metres=state.scale<90 ? 5000 : state.scale<380 ? 15000 : 30000;
  const length=metres/state.scale;
  const y=state.h-19;
  context.fillStyle="#244654";context.fillRect(22,y,length,3);
  context.fillText((metres/1000)+" km",22+length/2,y-6);
}

async function draw() {
  if(!index) return;
  const revision=++drawRevision;
  const {level,keys}=viewportTiles();
  try {
    const content=await Promise.all(keys.map(key=>requestTile(level,key)));
    if(revision!==drawRevision) return;
    visibleTiles=content;
    paint(content);
    statusLine.textContent=(level==="fine"?"局部细节":"全景简化")+" · "+keys.length+" 块";
  } catch(error) {
    if(revision===drawRevision) statusLine.textContent=error.message;
  }
}

function resetView() {
  const [w,s,e,n]=index.bounds;
  state.x=(w+e)/2;state.y=(s+n)/2;
  state.scale=Math.max((e-w)/(state.w*.94),(n-s)/(state.h*.91));
  return draw();
}

function zoom(factor,x=state.w/2,y=state.h/2) {
  const [oldX,oldY]=screenToWorld(x,y);
  state.scale=Math.min(1500,Math.max(12,state.scale*factor));
  const [newX,newY]=screenToWorld(x,y);
  state.x+=oldX-newX;state.y+=oldY-newY;
  return draw();
}

function distanceToLine(points,x,y) {
  let best=Infinity;
  for(let i=2;i<points.length;i+=2) {
    const sx=points[i-2],sy=points[i-1],dx=points[i]-sx,dy=points[i+1]-sy;
    const t=Math.max(0,Math.min(1,((x-sx)*dx+(y-sy)*dy)/(dx*dx+dy*dy||1)));
    best=Math.min(best,Math.hypot(x-sx-t*dx,y-sy-t*dy));
  }
  return best;
}

function containsRings(rings,x,y) {
  let inside=false;
  for(const ring of rings) {
    for(let i=0,j=ring.length-2;i<ring.length;j=i,i+=2) {
      const xi=ring[i],yi=ring[i+1],xj=ring[j],yj=ring[j+1];
      if((yi>y)!==(yj>y) && x<(xj-xi)*(y-yi)/(yj-yi)+xi) inside=!inside;
    }
  }
  return inside;
}

function lookup(x,y) {
  const [wx,wy]=screenToWorld(x,y);
  let best,radius=state.scale*7;
  for(const layer of ["questions","rivers","classic_lines","surfaces","classic_lakes"]) {
    if(!visible.has(layer)) continue;
    for(const tile of visibleTiles) {
      for(const [id,g] of (tile[layer] || [])) {
        if(layer==="surfaces" || layer==="classic_lakes") {
          if(containsRings(g,wx,wy) && !best) best=id;
          continue;
        }
        const distance=layer==="questions" ? Math.hypot(wx-g[0],wy-g[1]) : distanceToLine(g,wx,wy);
        if(distance<radius) { radius=distance;best=id; }
      }
    }
    if(best) break;
  }
  if(!best) { details.textContent="此处没有可查询的可见地物。";return; }
  const row=index.catalog[best];
  let label="R1 fine · Natural Earth";
  if(row.reach_id) {
    const names=(row.candidate_river_id||"").split("|").map(id=>entityNames[id]).filter(Boolean);
    label=(names.join(" / ")||"未命名模型河段")+" · FAO AQUASTAT 2026\n"+
       (row.trace_class==="model_trace_across_permanent_water"?"模型线跨常年水体":"源模型中心线")+
       "\n模型平均流量 "+row.mean_discharge.toFixed(2)+" m³/s";
  } else if(row.surface_id) {
    label=(entityNames[row.entity_id]||"常年水体")+" · ESA 2021\n"+
       classLabels[row.semantic_kind]+"\n完整观测组件 "+row.area_km2.toFixed(2)+" km²";
  } else if(row.reason) {
    label="待核 · "+(issueLabels[row.reason]||"地物身份");
  }
  details.textContent=label+"\n"+best;
  return best;
}

function resize(reset=false) {
  const rect=canvas.getBoundingClientRect();
  const ratio=Math.min(window.devicePixelRatio||1,2);
  state.w=rect.width;state.h=rect.height;
  canvas.width=Math.round(rect.width*ratio);canvas.height=Math.round(rect.height*ratio);
  context.setTransform(ratio,0,0,ratio,0,0);
  return reset ? resetView() : draw();
}

controls.forEach(input=>input.addEventListener("change",()=>{
  if(input.checked) visible.add(input.value);
  else visible.delete(input.value);
  return draw();
}));
document.querySelector("#home").addEventListener("click",resetView);
document.querySelector("#lake").addEventListener("click",()=>{
  [state.x,state.y]=projected(112.57,29.10);state.scale=165;return draw();
});
document.querySelector("#frame-in").addEventListener("click",()=>zoom(.73));
document.querySelector("#frame-out").addEventListener("click",()=>zoom(1.37));
canvas.addEventListener("wheel",event=>{
  event.preventDefault();zoom(event.deltaY>0?1.22:.82,event.offsetX,event.offsetY);
},{passive:false});
canvas.addEventListener("pointerdown",event=>{
  canvas.setPointerCapture(event.pointerId);
  drag={x:event.clientX,y:event.clientY,cx:state.x,cy:state.y,moved:false};
});
canvas.addEventListener("pointermove",event=>{
  if(index) {
    const [lon,lat]=lonLat(...screenToWorld(event.offsetX,event.offsetY));
    position.textContent=lon.toFixed(4)+"°E  "+lat.toFixed(4)+"°N";
  }
  if(!drag) return;
  const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
  if(Math.hypot(dx,dy)>3) drag.moved=true;
  if(!drag.moved) return;
  state.x=drag.cx-dx*state.scale;state.y=drag.cy+dy*state.scale;draw();
});
canvas.addEventListener("pointerup",event=>{
  if(drag && !drag.moved) lookup(event.offsetX,event.offsetY);
  drag=null;
});
canvas.addEventListener("pointercancel",()=>{drag=null;});

window.receiveP1Index=async (manifest)=>{
  index=manifest;
  await resize(true);
  window.addEventListener("resize",()=>resize());
  if(new URLSearchParams(location.search).has("selftest")) {
    try {
      if(!visibleTiles.length) throw new Error("没有可见图块");
      const original=state.scale;
      await zoom(.18);
      if(state.scale>=original||viewportTiles().level!=="fine") throw new Error("缩放失败");
      [state.x,state.y]=projected(112.57,29.10);state.scale=140;
      await draw();
      const row=visibleTiles.flatMap(tile=>tile.rivers||[]).find(([,g])=>{
        const [x,y]=worldToScreen(g[0],g[1]);return x>10&&x<state.w-10&&y>10&&y<state.h-10;
      });
      if(!row || !lookup(...worldToScreen(row[1][0],row[1][1]))) throw new Error("查询失败");
      document.querySelector('input[value="rivers"]').click();
      await draw();
      if(visible.has("rivers")) throw new Error("开关失败");
      const x=state.x;
      state.x+=2000;await draw();
      if(state.x===x||!visibleTiles.length) throw new Error("平移失败");
      document.body.dataset.p1Test="PASS zoom pan toggle query tiles";
    } catch(error) {
      document.body.dataset.p1Test="FAIL "+error.message;
    }
  }
};
