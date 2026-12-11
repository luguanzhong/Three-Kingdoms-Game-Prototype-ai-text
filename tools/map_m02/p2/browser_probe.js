"use strict";
const {spawn}=require("node:child_process");
const {pathToFileURL}=require("node:url");
const {resolve}=require("node:path");
const {writeFileSync}=require("node:fs");

const out=resolve(process.argv[2]);
const temp=resolve(process.argv[3]);
const edge="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const browser=spawn(edge,["--headless=new","--no-first-run","--disable-gpu","--disable-background-networking",
  "--allow-file-access-from-files","--window-size=1290,900","--remote-debugging-port=0",
  "--user-data-dir="+temp,"about:blank"],{windowsHide:true,stdio:["ignore","ignore","pipe"]});
const wait=ms=>new Promise(r=>setTimeout(r,ms));
let pendingSocket;
async function main(){
  const endpoint=await new Promise((ok,fail)=>{
    const timer=setTimeout(()=>fail(Error("No local Edge CDP endpoint")),20000);
    browser.stderr.on("data",chunk=>{
      const m=chunk.toString().match(/DevTools listening on (ws:\/\/\S+)/);
      if(m){clearTimeout(timer);ok(m[1])}
    });
    browser.on("error",fail);
  });
  const connection=new WebSocket(endpoint);
  pendingSocket=connection;
  await new Promise((ok,fail)=>{connection.onopen=ok;connection.onerror=fail});
  let seq=0;
  const callbacks=new Map();
  connection.onmessage=e=>{
    const msg=JSON.parse(e.data);
    if(!msg.id||!callbacks.has(msg.id))return;
    const [ok,fail]=callbacks.get(msg.id);
    callbacks.delete(msg.id);
    if(msg.error)fail(msg.error);else ok(msg.result);
  };
  function send(method,params={},sessionId){
    const id=++seq;
    return new Promise((ok,fail)=>{
      callbacks.set(id,[ok,fail]);
      connection.send(JSON.stringify({id,method,params,sessionId}));
    });
  }
  const {targetId}=await send("Target.createTarget",{url:"about:blank"});
  const {sessionId}=await send("Target.attachToTarget",{targetId,flatten:true});
  const url=pathToFileURL(resolve(out,"preview/index.html")).href+"?selftest=1";
  await send("Page.navigate",{url},sessionId);
  const deadline=Date.now()+38000;
  let answer;
  while(Date.now()<deadline){
    const r=await send("Runtime.evaluate",{
      expression:"({status:document.body?.dataset?.p2test,samples:document.body?.dataset?.samples})",
      returnByValue:true},sessionId);
    answer=r.result.value;
    if(answer?.status)break;
    await wait(250);
  }
  if(answer?.status!=="PASS")throw Error(JSON.stringify(answer));
  const frames=JSON.parse(answer.samples),scenarios={};
  for(const zone of ["A","B"]){
    const all=frames.filter(x=>x.zone===zone),warm=all.slice(-8);
    const sorted=warm.map(x=>x.ms).sort((a,b)=>a-b);
    scenarios[zone]={first_overview_ms:all[0].ms,first_overview_tiles:all[0].tiles,
      first_detail_ms:all[1].ms,first_detail_tiles:all[1].tiles,warm_frames:8,
      warm_median_ms:(sorted[3]+sorted[4])/2,warm_p95_ms:sorted[7]};
  }
  const image=await send("Page.captureScreenshot",{format:"png"},sessionId);
  writeFileSync(resolve(temp,"preview-tested.png"),Buffer.from(image.data,"base64"));
  writeFileSync(resolve(out,"browser-validation.json"),JSON.stringify({
    status:"PASS",measurement:"Edge headless real clock via local CDP; local image load and Canvas API submissions, not compositor or Tk",
    scenarios,samples:frames},null,2)+"\n");
  process.stdout.write(JSON.stringify(scenarios)+"\n");
  await send("Target.closeTarget",{targetId});
}
main().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{
  if(pendingSocket)pendingSocket.close();
  browser.kill();
});
