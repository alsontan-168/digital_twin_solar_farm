import samples from './inv09-samples.json';
import css from './inv09-story.css' with {type:'text'};

// A deterministic case replay. The same time drives geometry, camera and sample selection.
export function mountInv09({ THREE, scene, renderer, camera, controls, panels, panelInfo,
  stringPanels, robot, parkX, clean, dust, placeZone, zone, homePosition, homeTarget, pick }) {
  const start = 625, wash = 632, complete = 645, end = 670;
  const ids = Array.from({length:6}, (_,i) => 'INV-09.PV' + String(i+7).padStart(2,'0'));
  const indices = ids.flatMap(id => stringPanels[id]);
  const bounds = new THREE.Box3().setFromPoints(indices.map(i => panelInfo[i].pos));
  const center = bounds.getCenter(new THREE.Vector3());
  const right = bounds.max.x + .55, left = bounds.min.x - .55;
  const stages = [
    [start,'Detection','All six strings measured below 85% of baseline for six consecutive samples.'],
    [wash,'Cleaning','Inspection confirmed soiling. R-09 leaves its dock and brushes the six strings in turn.'],
    [complete,'Verification','Cleaning is complete. All six strings must reach 90% of baseline for six consecutive samples.'],
    [end,'Closure','All six strings met the recovery threshold for six consecutive samples. The incident is closed.'],
  ];
  document.body.classList.add('inv09-mode');
  const style=document.createElement('style');style.textContent=css;document.head.append(style);
  const ui=document.createElement('section');ui.id='inv09-story';ui.setAttribute('aria-label','INV-09 soiling and recovery replay');
  ui.innerHTML=`<header><div><small>HELIO / INCIDENT REPLAY</small><h1>INV-09 <span>Soiling response</span></h1></div><time></time></header>
    <div class="story-note" aria-live="polite"></div>
    <nav aria-label="Jump to replay stage"></nav>
    <div class="story-evidence"><div class="story-label"><span>String current / % of baseline</span><span data-sampled></span></div><div class="story-strings"></div></div>
    <div class="story-read" aria-live="polite"></div>
    <div class="story-actions"><button data-play>Play</button><input type="range" min="625" max="670" step=".02" aria-label="Replay time"><select aria-label="Playback speed"><option value="30">30×</option><option selected value="90">90×</option><option value="180">180×</option></select><button data-view>Farm view</button></div>`;
  document.body.append(ui);
  const q=s=>ui.querySelector(s);
  const marker=document.createElement('span');marker.className='story-marker';document.body.append(marker);
  const steps=stages.map(([m,label])=>{const b=document.createElement('button');b.textContent=label;b.onclick=()=>seek(m);q('nav').append(b);return b;});
  const strings=ids.map((id,i)=>{const b=document.createElement('button');b.innerHTML='<small>'+id.slice(-4)+'</small><strong></strong><span></span>';b.onclick=()=>select(i);q('.story-strings').append(b);return b;});
  const timeLabel=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(Math.floor(m%60)).padStart(2,'0');
  const slider=q('input'), btn=q('[data-play]');
  let minute=start, playing=false, selected=0, follow=true, wide=false, stage=-1, lastSample=-1, at=performance.now();
  const tint=new THREE.Color(), target=new THREE.Vector3(), eye=new THREE.Vector3(), mark=new THREE.Vector3();
  const stripe=new THREE.MeshBasicMaterial({color:0x382b20});
  for(let j=0;j<6;j++){
    const rib=new THREE.Mesh(new THREE.BoxGeometry(.028,3.55,.024),stripe);
    const theta=j*Math.PI/3;rib.position.set(.113*Math.cos(theta),0,.113*Math.sin(theta));
    robot.userData.brush.add(rib);
  }
  const edge=new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1,1,1)),new THREE.LineBasicMaterial({color:0xffe09a}));
  scene.add(edge);
  function setCameraMode(isWide){wide=isWide;follow=true;q('[data-view]').textContent=wide?'Focus INV-09':'Farm view';}
  function select(i){
    selected=i;strings.forEach((b,j)=>b.setAttribute('aria-pressed',String(j===i)));
    const b=new THREE.Box3().setFromPoints(stringPanels[ids[i]].map(k=>panelInfo[k].pos));
    b.getCenter(edge.position);edge.scale.set(b.max.x-b.min.x+1.02,.92,3.65);
    lastSample=-1;draw(0);
  }
  function play(on){playing=on;at=performance.now();btn.textContent=on?'Pause':minute>=end?'Replay':'Play';btn.setAttribute('aria-pressed',String(on));}
  function seek(m){minute=m;play(false);setCameraMode(false);draw(1);}
  function draw(dt){
    const phase=minute>=end?3:minute>=complete?2:minute>=wash?1:0;
    const sampleIndex=Math.min(samples.length-1,Math.floor((minute-600)/5));
    const s=samples[sampleIndex];
    if(phase!==stage){
      stage=phase;steps.forEach((b,j)=>b.setAttribute('aria-current',j===phase?'step':'false'));
      q('.story-note').textContent=stages[phase][2];
    }
    if(sampleIndex!==lastSample){
      lastSample=sampleIndex;
      strings.forEach((b,i)=>{b.querySelector('strong').textContent=s.amps[i].toFixed(2)+' A';b.querySelector('span').textContent=(100*s.ratios[i]).toFixed(1)+'%';});
      q('[data-sampled]').textContent='Sample at '+timeLabel(s.minute);
      q('.story-read').textContent=phase<2?'Affected strings: PV07–PV12 (6 of 6)':'Recovery: '+s.verified+' of 6 samples at or above 90%';
    }
    q('time').textContent=timeLabel(minute)+' MYT';slider.value=minute;
    const progress=Math.max(0,Math.min(1,(minute-wash)/(complete-wash)));
    const approach=Math.min(1,progress/.19),sweep=Math.max(0,(progress-.19)/.81);
    const back=Math.min(1,Math.max(0,(minute-complete)/3));
    const x=phase===0?parkX:minute<complete?parkX+(right-parkX)*approach+(left-right)*sweep:left+(parkX-left)*back;
    robot.position.x=x;robot.userData.brush.rotation.y=progress*170;
    for(const i of indices){
      const cleaned=minute>=complete?1:progress<=.19?0:THREE.MathUtils.clamp((panelInfo[i].pos.x-x+.48)/.96,0,1);
      tint.copy(dust).lerp(clean,cleaned);panels.setColorAt(i,tint);
    }
    panels.instanceColor.needsUpdate=true;
    zone.children[0].material.color.setHex(phase>=2?0x55c893:0xffbb49);
    const onRobot=phase===1;
    if(follow){
      if(wide){target.copy(homeTarget);eye.copy(homePosition);}
      else{
        target.copy(onRobot?robot.position:center);
        const narrow=window.innerWidth<720;
        eye.set(onRobot?4:1,onRobot?6:12,onRobot?9:18).multiplyScalar(narrow?1.4:1).add(target);
        // Leave the telemetry panel clear of the row in portrait and landscape.
        if(!narrow){target.x-=2.5;eye.x-=2.5;}
      }
      const a=matchMedia('(prefers-reduced-motion: reduce)').matches?1:1-Math.exp(-dt*4);
      camera.position.lerp(eye,a);controls.target.lerp(target,a);
    }
    mark.copy(onRobot?robot.position:edge.position);mark.y+=onRobot?.8:.85;mark.project(camera);
    marker.textContent=onRobot?'R-09 · Cleaning':ids[selected];
    marker.hidden=mark.z>1||mark.z< -1||Math.abs(mark.x)>.95||Math.abs(mark.y)>.93;
    marker.style.left=(mark.x*.5+.5)*100+'%';marker.style.top=(.5-mark.y*.5)*100+'%';
  }
  btn.onclick=()=>{if(minute>=end){minute=start;setCameraMode(false);}play(!playing);draw(0);};
  slider.oninput=()=>seek(Number(slider.value));q('[data-view]').onclick=()=>setCameraMode(!wide);
  controls.addEventListener('start',()=>{follow=false;q('[data-view]').textContent='Focus INV-09';wide=true;});
  let down;
  const canvas=renderer.domElement;
  canvas.addEventListener('pointerdown',e=>{down=[e.clientX,e.clientY];},true);
  canvas.addEventListener('pointerup',e=>{
    if(!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>5)return;
    const hit=pick(e);const i=ids.indexOf(hit?.string);if(i>=0)select(i);
    e.stopImmediatePropagation();
  },true);
  placeZone(ids);select(0);play(false);
  document.addEventListener('visibilitychange',()=>{at=performance.now();});
  return function update(dt){
    const now=performance.now();
    if(playing&&!document.hidden){minute=Math.min(end,minute+(now-at)/60000*Number(q('select').value));if(minute>=end)play(false);}
    at=now;draw(dt);
  };
}
