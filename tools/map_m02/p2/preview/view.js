"use strict";
window.P2DATA={};
const c=document.querySelector("#canvas"), g=c.getContext("2d");
const status=document.querySelector("#status"), coords=document.querySelector("#coordinates");
const lines=document.querySelector("#rivers"), reviews=document.querySelector("#reviews");
const cache=new Map();
const names={A:"荆楚—洞庭湖",B:"汉中—秦岭"};
const view={zone:"A",x:0,y:0,scale:1,w:0,h:0};
let revision=0, drag=null;
const samples=[];
const data=()=>window.P2DATA[view.zone];
function sx(x){return (x-view.x)/view.scale+view.w/2}
function sy(y){return (y-view.y)/view.scale+view.h/2}
function world(x,y){return [view.x+(x-view.w/2)*view.scale,view.y+(y-view.h/2)*view.scale]}
function load(path){
  if(cache.has(path)){const p=cache.get(path);cache.delete(path);cache.set(path,p);return p}
  const p=new Promise((resolve,reject)=>{
    const image=new Image();image.onload=()=>resolve(image);image.onerror=()=>reject(Error("无法读取本地图块 "+path));image.src=path;
  }).catch(error=>{cache.delete(path);throw error});
  cache.set(path,p);
  if(cache.size>250)cache.delete(cache.keys().next().value);
  return p;
}
async function paint(){
  const start=performance.now(), serial=++revision, d=data();
  const factor=Math.min(32,Math.max(1,2**Math.round(Math.log2(view.scale))));
  const unit=256*factor, [wx,wy]=world(0,0), [ex,ey]=world(view.w,view.h);
  const listed=new Set(d.tiles[String(factor)]), shown=[];
  for(let x=Math.floor(wx/unit);x<=Math.floor(ex/unit);x++)for(let y=Math.floor(wy/unit);y<=Math.floor(ey/unit);y++){
    const key=x+"_"+y;
    if(listed.has(key))shown.push([x,y,load("tiles/"+view.zone+"/"+factor+"/"+key+".png")]);
  }
  try{
    const imgs=await Promise.all(shown.map(p=>p[2]));
    if(serial!==revision)return null;
    g.fillStyle="#edf3f2";g.fillRect(0,0,view.w,view.h);
    imgs.forEach((im,i)=>{const [x,y]=shown[i];g.drawImage(im,sx(x*unit),sy(y*unit),unit/view.scale,unit/view.scale)});
    if(lines.checked){
      g.strokeStyle="#24678c";g.lineWidth=1.05;g.beginPath();
      for(const l of d.lines)l.forEach(([x,y],i)=>g[i?"lineTo":"moveTo"](sx((x-d.left)/30),sy((d.top-y)/30)));
      g.stroke();
    }
    if(reviews.checked){
      g.font="11px Microsoft YaHei, sans-serif";
      for(const [x,y,n] of d.review){
        const a=sx((x-d.left)/30),b=sy((d.top-y)/30);
        if(a<0||a>view.w||b<0||b>view.h)continue;
        g.fillStyle="#c94554";g.beginPath();g.arc(a,b,3.8,0,2*Math.PI);g.fill();
        if(view.scale<3){g.fillStyle="#702332";g.fillText(n,a+6,b-3)}
      }
    }
    const step=view.scale>5?15000:view.scale>2?7500:3000;
    g.fillStyle="#234756";g.fillRect(19,view.h-20,step/(30*view.scale),3);
    g.font="12px sans-serif";g.fillText(step/1000+" km",19,view.h-24);
    status.textContent=shown.length+" 块 · 显示格网 "+factor*30+" m";
    const result={zone:view.zone,factor,tiles:shown.length,ms:performance.now()-start};
    samples.push(result);
    return result;
  }catch(e){if(serial===revision)status.textContent=e.message;return null}
}
function resize(){
  const rect=c.getBoundingClientRect();view.w=rect.width;view.h=rect.height;
  const px=Math.min(devicePixelRatio||1,2);c.width=Math.round(rect.width*px);c.height=Math.round(rect.height*px);
  g.setTransform(px,0,0,px,0,0);
}
function home(zone=view.zone){
  view.zone=zone;
  const d=data();
  view.x=d.width/2;view.y=d.height/2;view.scale=Math.max(d.width/(view.w*.92),d.height/(view.h*.92));
  document.querySelector("#zone-title").textContent=names[zone];
  for(const id of ["a","b"]) document.getElementById(id).setAttribute("aria-pressed",String(id.toUpperCase()===zone));
  document.querySelector("#terrain").href=zone+"-terrain.png";
  document.querySelector("#review").href=zone+"-review.png";
  return paint();
}
function zoom(r,x=view.w/2,y=view.h/2){
  const [px,py]=world(x,y);view.scale=Math.max(.5,Math.min(36,view.scale*r));
  const [qx,qy]=world(x,y);view.x+=px-qx;view.y+=py-qy;return paint();
}
for(const id of ["a","b"]) document.getElementById(id).onclick=()=>home(id.toUpperCase());
document.querySelector("#home").onclick=()=>home();
document.querySelector("#plus").onclick=()=>zoom(.72);
document.querySelector("#minus").onclick=()=>zoom(1.38);
lines.onchange=reviews.onchange=paint;
c.addEventListener("wheel",e=>{e.preventDefault();zoom(e.deltaY<0?.8:1.26,e.offsetX,e.offsetY)},{passive:false});
c.onpointerdown=e=>{c.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,view.x,view.y]};
c.onpointermove=e=>{
  const [x,y]=world(e.offsetX,e.offsetY),d=data();
  coords.textContent="UTM "+(view.zone==="A"?"49N":"48N")+" · "+Math.round(d.left+x*30)+" E / "+Math.round(d.top-y*30)+" N";
  if(drag){view.x=drag[2]-(e.clientX-drag[0])*view.scale;view.y=drag[3]-(e.clientY-drag[1])*view.scale;paint()}
};
c.onpointerup=c.onpointercancel=()=>{drag=null};
window.addEventListener("resize",()=>{resize();paint()});
window.addEventListener("load",async()=>{
  resize();
  await home("A");
  if(!new URLSearchParams(location.search).has("selftest"))return;
  try{
    for(const zone of ["A","B"]){
      const overview=await home(zone);
      const detail=await zoom(.19);
      if(!overview?.tiles||!detail?.tiles||detail.factor>=overview.factor)throw Error("多级读取失败");
      const old=view.x;view.x+=200;
      if(!(await paint())?.tiles||view.x===old)throw Error("平移失败");
      lines.click();const after=await paint();
      if(!after?.tiles||lines.checked)throw Error("开关失败");
      lines.checked=true;
      for(let i=0;i<8;i++) await paint();
    }
    document.body.dataset.p2test="PASS";
    document.body.dataset.samples=JSON.stringify(samples);
  }catch(e){document.body.dataset.p2test="FAIL "+e.message}
});
