// Helio: the team's frame around the live views. Overview is the Command Centre's live 3D farm (index.html) and
// Dashboard its live dashboard (dashboard.html); both show the platform's events and the solar-agents agents at work.
// Helio has no agents or story of its own: without the platform behind the gateway it says the agents are offline.
import CSS from './helio.css';
import {mountRadialMenu,menuItems} from './radial-menu.js';
import {mountAgents,askAgent} from './agents.js';

import {STORIES,STORY_ORDER} from './story.js';
import {showStory,leaveStory,playAllStories} from './stories.js';

const $=id=>document.getElementById(id);
const boot=window.__boot||{step(){},done(){}};
const S={tab:"overview",story:STORY_ORDER[0],live:false};
const ORIGIN=location.origin==="null"?"*":location.origin;

const css=document.createElement("style");css.textContent=CSS;document.head.append(css);
document.body.insertAdjacentHTML("beforeend",`<section id="offline" hidden role="alert"><h1>The agents are offline</h1>
<p>Helio shows the farm and the solar-agents agents live, through the team gateway. Nothing is answering at <code>/health</code>.</p>
<p>Start the platform backend, solar-agents and <code>npm run gateway</code> (see RUN_WITH_BACKEND.md in vsf-command-centre), then open Helio from the gateway, for example <code>http://127.0.0.1:8080/helio.html</code>.</p>
<button type="button" id="retry" class="btn pri">Try again</button></section>`);

/* ---------- live views ---------- */
function syncFarmStory(f){
  f.contentDocument?.body?.classList.toggle("story",S.tab==="story");
}
function selectStory(id){
  S.story=id;
  S.tab="story";
  render();
}
function frame(id,src,title,style){
  if($(id))return $(id);
  const f=document.createElement("iframe");f.id=id;f.title=title;f.src=src;
  f.addEventListener("load",()=>{try{const st=f.contentDocument.createElement("style");st.textContent=style;f.contentDocument.head.append(st);bindMenuKeys(f.contentDocument);if(id==="tfarm")syncFarmStory(f)}catch{}});
  document.body.append(f);return f;
}
function render(){
  document.body.dataset.tab=S.tab;
  $("offline").hidden=S.live;
  if(!S.live)return;
  // Helio's Dashboard tab is the dashboard: hide the farm page's own shortcut to it
  const farm=frame("tfarm","index.html","Live 3D solar farm","#dashCard,#dashView,body.story #ctrl{display:none!important}");
  syncFarmStory(farm);
  if(S.tab==="story")showStory(S.story);else leaveStory();
  if(S.tab==="agents")mountAgents();
  if(S.tab==="dashboard"){
    const known=!!$("tdash"),f=frame("tdash","dashboard.html","Command Centre dashboard","");
    // the dashboard stops refreshing when its "3D farm" button closes it; tell it when it is shown again
    if(known)try{f.contentWindow.postMessage({type:"vsf:dashboard-open"},ORIGIN)}catch{}
  }
}
addEventListener("message",e=>{
  if(e.origin!==location.origin||!e.data)return;
  if(e.data.type==="vsf:dashboard-close"){go("overview")}
  // the dashboard's "Ask about this": open the Agents tab on that agent with the question in the box
  if(e.data.type==="vsf:ask-agent"&&S.live){go("agents");askAgent(String(e.data.agent),String(e.data.text||""))}
});
$("retry").addEventListener("click", () => location.reload());

function go(tab) {
  if (S.tab === tab) return;
  S.tab = tab;
  render();
}
document.addEventListener("click", e => {
  if (S.live && e.target.closest("#playAllStories")) playAllStories(selectStory);
});
const destinations = menuItems(go, STORY_ORDER.map((id,index) => ({
  id, label:"Story "+(index+1), description:STORIES[id].title,
  action:()=>selectStory(id), available:()=>S.live
})));
const bindMenuKeys = mountRadialMenu(destinations, () => S.tab === "story" ? S.story : S.tab);

/* ---------- start: is the platform behind this page? ---------- */
function checkLive(){
  if(!/^https?:$/.test(location.protocol))return Promise.resolve(false);
  const t=new Promise(r=>setTimeout(()=>r(null),1500));
  return Promise.race([fetch("/health",{cache:"no-store"}).then(r=>r.ok?r.json():null).catch(()=>null),t]).then(h=>!!(h&&h.playback));
}
boot.step(.6,"Connecting to the platform");
S.live=await checkLive();
document.body.classList.toggle("live",S.live);
boot.step(.9,S.live?"Waking the agents":"The agents are offline");
render();
requestAnimationFrame(()=>requestAnimationFrame(()=>boot.done()));
