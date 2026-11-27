const renderTimeline = (() => {
  const get = id => document.getElementById(id);
  const slider = get("timeline-tick");
  const follow = get("timeline-follow");
  const signals = [
    ["energy", "Shared energy", 0, 100, "#83e5ff"],
    ["theta", "Lonk \u03b8", 0, 1, "#ffc480"],
    ["arousal", "Arousal", 0, 1, "#ffafd0"],
    ["valence", "Valence", -1, 1, "#83efba"],
    ["identity_drift", "Persona drift", 0, 1, "#ead891"],
    ["coherence", "Coherence", 0, 1, "#aebeff"],
    ["reservoir", "Reservoir", -1, 1, "#d8a6ff"]
  ];
  let selection = null;
  let lastAgent, lastSample, lastConnected;
  let currentFrames = [];
  let connected = false;

  function draw() {
    const recent = currentFrames.filter(row => row.kind === "world_tick" || row.kind === "start");
    const byTick = new Map(recent.map(row => [row.tick, row]));
    const rows = [...byTick.values()].slice(-60);
    const first = rows[0], latest = rows.at(-1);
    slider.disabled = rows.length < 2;
    const shiftNote = get("timeline-shift");
    const shifts = currentFrames.filter(row => row.kind === "paradigm_shift" && row.paradigm_shift);
    const shift = shifts.findLast(row => row.tick <= (selection ?? latest?.tick));
    shiftNote.hidden = !shift;
    if (shift) {
      const data = shift.paradigm_shift;
      const largest = Object.entries(data.will_delta)
        .sort(([, a], [, b]) => Math.abs(b) - Math.abs(a)).slice(0, 3);
      const changes = largest.map(([action, delta]) => action + " " + (delta >= 0 ? "+" : "") + delta.toFixed(2));
      shiftNote.textContent = "Paradigm shift at tick " + shift.tick + " | " +
        data.axioms_burned + " axioms cleared | " + changes.join(", ");
    }
    if (!latest) {
      get("timeline-status").textContent = connected ? "Waiting for world ticks" : "Waiting for live telemetry";
      get("timeline-signals").replaceChildren();
      get("timeline-context").textContent = "";
      get("timeline-events").replaceChildren();
      follow.disabled = true;
      return;
    }
    if (selection !== null) selection = Math.max(first.tick, Math.min(latest.tick, selection));
    const active = selection === null ? latest : rows.findLast(row => row.tick <= selection);
    slider.min = first.tick;
    slider.max = latest.tick;
    slider.value = active.tick;
    slider.setAttribute("aria-valuetext", "Tick " + active.tick);
    follow.disabled = selection === null;
    get("timeline-status").textContent =
      (connected ? (selection === null ? "Following latest" : "Inspecting tick " + active.tick) : "Disconnected") +
      " | Ticks " + first.tick + " to " + latest.tick;
    const x = tick => 4 + 192 * (tick - first.tick) / Math.max(1, latest.tick - first.tick);
    const shiftMarkers = shifts.filter(row => row.tick >= first.tick && row.tick <= latest.tick)
      .map(row => '<path d="M' + x(row.tick) + ' 4V41" stroke="#ffafd0" stroke-width="2"><title>Paradigm shift at tick ' +
        row.tick + '</title></path>').join("");
    const tiles = signals.map(([key, label, floor, ceiling, color]) => {
      const valid = rows.filter(row => Number.isFinite(row[key]));
      const low = Math.min(floor, ...valid.map(row => row[key]));
      const high = Math.max(ceiling, ...valid.map(row => row[key]));
      const y = value => 39 - 34 * (value - low) / (high - low);
      const points = valid.map(row => x(row.tick) + "," + y(row[key])).join(" ");
      const value = active[key];
      const tile = document.createElement("div");
      tile.className = "signal";
      tile.innerHTML = '<h3>' + label + '<strong>' +
        (Number.isFinite(value) ? value.toFixed(key === "energy" ? 2 : 4) : "&mdash;") +
        '</strong></h3><svg viewBox="0 0 200 50" preserveAspectRatio="none" role="img" aria-label="' +
        label + ' from ' + low.toFixed(2) + ' to ' + high.toFixed(2) + '">' +
        '<path d="M4 5H196 M4 22H196 M4 39H196" stroke="#294055"/>' +
        '<path d="M' + x(active.tick) + ' 4V41" stroke="#7892a5" stroke-dasharray="2 2"/>' +
        shiftMarkers + '<polyline points="' + points + '" fill="none" stroke="' + color + '" stroke-width="2" vector-effect="non-scaling-stroke"/>' +
        (Number.isFinite(value) ? '<circle cx="' + x(active.tick) + '" cy="' + y(value) + '" r="3" fill="' + color + '"/>' : "") +
        '</svg>';
      return tile;
    });
    get("timeline-signals").replaceChildren(...tiles);
    const atTick = currentFrames.filter(row => row.tick === active.tick);
    const context = atTick.at(-1) || active;
    get("timeline-context").textContent = [
      "Tick " + active.tick, context.room_id || "Unknown room", context.wiring || "Unknown wiring",
      "Action " + ((atTick.findLast(row => row.action_taken) || {}).action_taken || "none"),
      "Style " + (context.style || "none")
    ].join(" | ");
    const events = currentFrames.filter(row => row.tick <= active.tick && row.tick >= first.tick)
      .flatMap((row, i, visible) => {
        const prior = visible[i - 1];
        const changes = [];
        if (prior && row.room_id !== prior.room_id && row.room_id) changes.push("entered " + row.room_id);
        if (prior && row.wiring !== prior.wiring && row.wiring) changes.push("switched to " + row.wiring);
        if (row.kind === "action" && row.action_taken) changes.push(row.action_taken);
        if (row.kind === "chat" && row.style) changes.push("style " + row.style);
        return changes.map(change => "Tick " + row.tick + " | " + change);
      }).slice(-8).reverse();
    get("timeline-events").replaceChildren(...events.map(event => {
      const item = document.createElement("li");
      item.textContent = event;
      return item;
    }));
  }

  slider.addEventListener("input", () => { selection = Number(slider.value); draw(); });
  follow.addEventListener("click", () => { selection = null; draw(); });
  return (frames, agent, online) => {
    const sample = frames.at(-1)?.id;
    if (agent === lastAgent && sample === lastSample && online === lastConnected) return;
    if (agent !== lastAgent) selection = null;
    lastAgent = agent;
    lastSample = sample;
    lastConnected = online;
    currentFrames = frames;
    connected = online;
    draw();
  };
})();

﻿"use strict";
const $ = id => document.getElementById(id);
const TAU = Math.PI * 2, clamp = (v,a,b) => Math.min(b,Math.max(a,v));
const cfg = {
  closed:{drain:0,pump:0,beta:0,harm:3},
  drain:{drain:.45,pump:0,beta:0,harm:3},
  pump:{drain:.25,pump:.85,beta:0,harm:3},
  surge:{drain:.25,pump:.70,beta:.78,harm:9},
};
const model = {angle:0,energy:1,difference:0,playing:true,history:[],preset:cfg.closed};
let live = [], selectedFrames = [], connected = false, status = "Simulation", audio = null, audioEnabled = false;
let scene, camera, gl, orbit, fiberGroup, flagGroup, fibers, pole, flag, sphere;
const host = $("scene");

function line(count,color,opacity=1){
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.BufferAttribute(new Float32Array(count*3),3));
  const object=new THREE.Line(geometry,new THREE.LineBasicMaterial({color,transparent:opacity<1,opacity}));
  object.frustumCulled=false;
  return object;
}
function fit(){
  if(!gl)return;
  const box=host.getBoundingClientRect();
  camera.aspect=box.width/box.height;camera.updateProjectionMatrix();
  gl.setSize(box.width,box.height,false);
}
try{
  scene=new THREE.Scene();scene.background=new THREE.Color(0x06080d);
  camera=new THREE.PerspectiveCamera(47,1,.1,90);camera.position.set(4.1,3.0,4.4);
  gl=new THREE.WebGLRenderer({antialias:true});
  gl.setPixelRatio(Math.min(devicePixelRatio||1,2));
  host.appendChild(gl.domElement);
  orbit=new THREE.OrbitControls(camera,gl.domElement);orbit.enableDamping=true;orbit.minDistance=1.5;orbit.maxDistance=14;
  fiberGroup=new THREE.Group();flagGroup=new THREE.Group();scene.add(fiberGroup,flagGroup);
  fibers=Array.from({length:32},(_,i)=>{
    const item=line(97,new THREE.Color().setHSL(.47+i*.012,.93,.66),.84);
    fiberGroup.add(item);return item;
  });
  sphere=new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.SphereGeometry(1.25,24,14)),
    new THREE.LineBasicMaterial({color:0x3d5e77,transparent:true,opacity:.22}));
  pole=line(2,0xffc788);flag=line(4,0xff8eb4);
  flagGroup.add(sphere,pole,flag);
  fit();
  new ResizeObserver(fit).observe(host);
}catch{
  gl=null;
  $("scene-note").textContent="WebGL unavailable. The numeric and energy traces still work.";
}

function geometry(theta,beta,energy,harm){
  if(!gl)return;
  const scale=Math.sqrt(clamp(energy,.045,1.65));
  const eta=Math.atanh(clamp(beta,0,.9));
  const boost=Math.exp(eta/2);
  const p=Math.PI/5.5;
  const a=Math.cos(p)*boost,b=Math.sin(p)/boost;
  const normal=a*a+b*b, r=1.25*(.35+.65*scale);
  const direction=new THREE.Vector3(2*a*b*Math.cos(theta)/normal,(a*a-b*b)/normal,2*a*b*Math.sin(theta)/normal);
  const tip=direction.clone().multiplyScalar(r);
  const tangent=new THREE.Vector3(-Math.sin(theta),0,Math.cos(theta));
  // The signed half-angle is drawn as an overlay, while the flagpole is sign invariant.
  const lateral=tangent.clone().multiplyScalar(Math.cos(theta/2))
    .addScaledVector(direction.clone().cross(tangent),Math.sin(theta/2));
  const wing=tip.clone().addScaledVector(lateral,.55*scale);
  pole.geometry.attributes.position.setXYZ(1,...tip.toArray());
  pole.geometry.attributes.position.needsUpdate=true;
  const edge=flag.geometry.attributes.position;
  edge.setXYZ(0,...tip.clone().multiplyScalar(.55).toArray());
  edge.setXYZ(1,...tip.toArray());edge.setXYZ(2,...wing.toArray());edge.setXYZ(3,...tip.clone().multiplyScalar(.55).toArray());
  edge.needsUpdate=true;flag.material.color.setHex(Math.cos(theta/2)>=0?0xff8eb4:0xc29bff);
  sphere.scale.setScalar(r/1.25);
  for(let i=0;i<fibers.length;i++){
    const alpha=i<16?Math.PI/5.2:Math.PI/3.1;
    let u=Math.cos(alpha)*boost,v=Math.sin(alpha)/boost;
    const norm=Math.hypot(u,v);u/=norm;v/=norm;
    const phase0=TAU*(i%16)/16+(i>=16?Math.PI/16:0);
    const points=fibers[i].geometry.attributes.position;
    for(let j=0;j<points.count;j++){
      const s=TAU*j/(points.count-1), q=s-theta/2, z=s+theta/2+phase0;
      const den=1-v*Math.sin(z);
      points.setXYZ(j,u*Math.cos(q)*scale/den,v*Math.cos(z)*scale/den,u*Math.sin(q)*scale/den);
    }
    points.needsUpdate=true;
    fibers[i].material.opacity=.65+.28*Math.cos(harm*phase0+theta);
  }
  flagGroup.visible=$("view").value!=="fibers";fiberGroup.visible=$("view").value!=="flag";
  orbit.update();gl.render(scene,camera);
}

function readouts(values){
  const node=$("metrics");
  node.replaceChildren(...Object.entries(values).flatMap(([key,value])=>{
    const name=document.createElement("span"),actual=document.createElement("b");
    name.textContent=key;actual.textContent=value;return [name,actual];
  }));
}
function chartSetup(id){
  const canvas=$(id),box=canvas.getBoundingClientRect(),d=Math.min(devicePixelRatio||1,2);
  if(canvas.width!==Math.round(box.width*d)||canvas.height!==Math.round(box.height*d)){
    canvas.width=Math.round(box.width*d);canvas.height=Math.round(box.height*d);
  }
  const ctx=canvas.getContext("2d");ctx.setTransform(d,0,0,d,0,0);
  ctx.clearRect(0,0,box.width,box.height);
  return {ctx,w:box.width,h:box.height};
}
function plot(id,data,mode,maxEnergy){
  const {ctx,w,h}=chartSetup(id),pad=27;
  const mid=mode==="phase",maxDelta=Math.max(maxEnergy*.03,...data.map(p=>Math.abs(p.delta)));
  ctx.strokeStyle="#294055";ctx.lineWidth=1;
  for(let i=0;i<4;i++){
    const y=10+i*(h-28)/3;ctx.beginPath();ctx.moveTo(pad,y);ctx.lineTo(w-8,y);ctx.stroke();
  }
  ctx.font="10px monospace";ctx.fillStyle="#93afc2";
  ctx.fillText(mid?"ΔE":"E",7,15);ctx.fillText(mid?"E":"sample",w-47,h-4);
  const x=(p,i)=>pad+(mid?clamp(p.energy/maxEnergy,0,1):i/Math.max(data.length-1,1))*(w-pad-10);
  const y=p=>10+(1-(mid?.5+.48*clamp(p.delta/maxDelta,-1,1):clamp(p.energy/maxEnergy,0,1)))*(h-28);
  data.forEach((point,i)=>{
    ctx.strokeStyle=ctx.fillStyle=point.kind==="fork_decision"?"#ffd479":point.kind==="chat"?"#ffafd0":"#83e5ff";
    if(i){ctx.beginPath();ctx.moveTo(x(data[i-1],i-1),y(data[i-1]));ctx.lineTo(x(point,i),y(point));ctx.stroke()}
    ctx.beginPath();ctx.arc(x(point,i),y(point),point.highConflict?6:point.kind==="fork_decision"?4:i===data.length-1?3:1.4,0,TAU);ctx.fill();
  });
}

let followingActive = true;
let selectedAgent = "";

function selectFrames(){
  const agents = new Map(live.map(row => [row.agent_id || "solo", row]));
  const ordered = [...agents].sort(([, a], [, b]) => Number(b.alive !== false) - Number(a.alive !== false));
  const menu = $("agent");
  const choices = [["", "Follow a living Lonk"], ...ordered.map(([id, row]) => [
    id, (row.agent_name || "Jarvis") + (row.alive === false ? " (history)" : "")
  ])];
  const existing = [...menu.options].map(option => [option.value, option.textContent]);
  if (JSON.stringify(choices) !== JSON.stringify(existing)) {
    menu.replaceChildren(...choices.map(([id, label]) => new Option(label, id)));
  }
  if (!agents.has(selectedAgent)) followingActive = true;
  if (followingActive && agents.get(selectedAgent)?.alive !== true) {
    selectedAgent = ordered.find(([, row]) => row.alive !== false)?.[0] || ordered.at(-1)?.[0] || "";
  }
  menu.value = followingActive ? "" : selectedAgent;
  selectedFrames = live.filter(row => (row.agent_id || "solo") === selectedAgent);
  $("agent-control").hidden = $("source").value !== "live" || agents.size < 2;
}

let lastMap = "";
async function poll(){
  if($("source").value!=="live")return;
  try{
    if(location.hostname!=="127.0.0.1")throw new Error("offline");
    const response=await fetch("/live",{cache:"no-store"});
    if(!response.ok)throw new Error("offline");
    live=await response.json();connected=true;selectFrames();
  }catch{connected=false}
  try{
    const response=await fetch("/map",{cache:"no-store"});
    if(!response.ok)throw new Error("map unavailable");
    const rooms=await response.json();
    $("world-map").hidden=!connected||!rooms.length;
    const snapshot=JSON.stringify(rooms);
    if(snapshot===lastMap)return;
    lastMap=snapshot;
    const index=new Map(rooms.map((room,i)=>[room.name,i+1]));
    const cards=rooms.map((room,i)=>{
      const card=document.createElement("article");card.className="signal";
      const title=document.createElement("h3");title.textContent=`[${i+1}] ${room.name}`;
      const occupants=document.createElement("strong");occupants.textContent=room.lonks.join(", ")||"Empty";
      const paths=document.createElement("p");paths.textContent="Paths: "+(room.paths.map(name=>index.has(name)?`[${index.get(name)}]`:name).join(", ")||"None");
      card.append(title,occupants,paths);
      if(room.items.length){
        const items=document.createElement("p");items.textContent="Ground: "+room.items.join(", ");card.append(items);
      }
      return card;
    });
    $("map-rooms").replaceChildren(...cards);
  }catch{$("world-map").hidden=true}
}
function show(){
  const liveMode=$("source").value==="live";
  if(!liveMode)$("world-map").hidden=true;
  $("timeline").hidden = !liveMode;
  if (liveMode) renderTimeline(selectedFrames, selectedAgent, connected);
  for(const id of ["preset","angle","play"])$(id).disabled=liveMode;
  $("readout-title").textContent=liveMode?"Measured Jarvis state":"Simulated state";
  $("energy-title").textContent=liveMode?"XEMBRA energy by event":"Simulated norm over time";
  $("phase-title").textContent=liveMode?"XEMBRA energy vs. change per event":"Simulated norm phase portrait";
  $("encoding").textContent=liveMode?"θ and reservoir drive the geometry. These are visual mappings.":"Closed norm, drain, or restoring drive with harmonic forcing.";
  if(liveMode && !connected){
    status="Waiting for /scope in Jarvis";
    readouts({Connection:"Offline"});
  }else if(liveMode && selectedFrames.length){
    const sample=selectedFrames.at(-1);
    status=(sample.alive === false ? "History · " : "Live · ")+(sample.agent_name||"Jarvis")+" · sample "+sample.id+" · "+sample.kind.replace("_"," ")+" · tick "+sample.tick;
    readouts({Wiring:sample.wiring,Room:sample.room_id||"unknown",Action:sample.action_taken||"none","Shared energy":sample.energy.toFixed(2),"Lonk θ":sample.theta.toFixed(4),
      "Arousal":sample.arousal.toFixed(4),"Valence":sample.valence.toFixed(4),
      "Persona drift":sample.identity_drift.toFixed(4),Coherence:sample.coherence.toFixed(4),
      Reservoir:sample.reservoir.toFixed(4),Style:sample.style||"—"});
    const trace=selectedFrames.filter(item=>["start","chat","world_tick","fork_decision"].includes(item.kind))
      .map(item=>({energy:item.energy,kind:item.kind,delta:item.delta_energy??0,highConflict:item.high_conflict}));
    plot("energy",trace,"energy",100);plot("phase",trace,"phase",100);
  }else if(!liveMode){
    status="Simulation";
    readouts({Rotation:model.angle.toFixed(1)+"°","Half angle":(model.angle/2).toFixed(1)+"°",
      Norm:model.energy.toFixed(3),"dE/dt":model.difference.toFixed(3),Boost:model.preset.beta.toFixed(2),
      Harmonic:$("harm").value});
    plot("energy",model.history,"energy",1.65);plot("phase",model.history,"phase",1.65);
  }else{status="Connected · waiting for a sample";readouts({Connection:"Ready"})}
  if($("status").textContent!==status)$("status").textContent=status;
}

function updateSim(dt){
  if(!model.playing)return;
  model.angle=(model.angle+54*dt)%720;$("angle").value=model.angle;
  const {drain,pump}=model.preset,theta=model.angle*Math.PI/180;
  function slope(e){
    const error=1-e;
    return -drain*e+pump*error*Math.tanh(3.2*Math.abs(error))+
      pump*.21*Math.cos(Number($("harm").value)*theta);
  }
  const e=model.energy,k1=slope(e),k2=slope(e+dt*k1/2),k3=slope(e+dt*k2/2),k4=slope(e+dt*k3);
  model.energy=clamp(e+dt*(k1+2*k2+2*k3+k4)/6,.045,1.65);
  model.difference=dt?(model.energy-e)/dt:0;
}
$("source").addEventListener("change",()=>{selectFrames();poll().then(show);show()});
$("agent").addEventListener("change", () => {
  selectedAgent = $("agent").value;
  followingActive = !selectedAgent;
  selectFrames();
  show();
});
$("preset").addEventListener("change",()=>{
  model.preset=cfg[$("preset").value];$("harm").value=model.preset.harm;
  model.energy=1;model.difference=0;model.history=[];show();
});
$("angle").addEventListener("input",()=>{
  model.angle=Number($("angle").value);model.playing=false;$("play").textContent="Play simulation";show();
});
$("play").addEventListener("click",()=>{model.playing=!model.playing;$("play").textContent=model.playing?"Pause simulation":"Play simulation"});
$("audio").addEventListener("click",async()=>{
  try{
    if(!audio){
      const ac=new AudioContext(),gain=ac.createGain();
      gain.gain.value=0;gain.connect(ac.destination);
      const voices=[0,1,2].map(()=>{
        const osc=ac.createOscillator(),mix=ac.createGain();
        mix.gain.value=.28;osc.connect(mix).connect(gain);osc.start();return osc;
      });
      audio={ac,gain,voices};
    }
    await audio.ac.resume();audioEnabled=!audioEnabled;
    audio.gain.gain.setTargetAtTime(audioEnabled?.05:0,audio.ac.currentTime,.08);
    $("audio").setAttribute("aria-pressed",audioEnabled);
    $("audio").textContent=audioEnabled?"Mute audio":"Enable audio";
  }catch{$("audio").textContent="Audio unavailable"}
});
let prior=performance.now(),lastRead=0;
function animate(now){
  const dt=clamp((now-prior)/1000,0,.05);prior=now;
  const liveMode=$("source").value==="live";
  if(!liveMode)updateSim(dt);
  if(now-lastRead>=100){
    lastRead=now;
    if(!liveMode&&model.playing){
      model.history.push({energy:model.energy,delta:model.difference});
      if(model.history.length>160)model.history.shift();
    }
    show();
  }
  const sample=liveMode&&connected?selectedFrames.at(-1):null;
  const degrees=sample?sample.geometry.theta_deg:liveMode?0:model.angle;
  const energy=sample?sample.geometry.energy_scale:liveMode?1:model.energy;
  const beta=sample?sample.geometry.beta:liveMode?0:model.preset.beta;
  const harm=Number($("harm").value);
  geometry(degrees*Math.PI/180,beta,energy,harm);
  if(audio&&audioEnabled){
    const base=108*(1+.5*beta)*(.65+.35*Math.sqrt(clamp(energy,.045,1.65)));
    audio.voices.forEach((voice,i)=>voice.frequency.setTargetAtTime(base*[1,Math.max(1,harm/2),2][i],audio.ac.currentTime,.06));
  }
  requestAnimationFrame(animate);
}
if(location.hostname==="127.0.0.1")$("source").value="live";
setInterval(poll,400);
poll().then(show);show();requestAnimationFrame(animate);
