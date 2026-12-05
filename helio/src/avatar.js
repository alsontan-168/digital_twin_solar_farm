// Clay avatars, copied from vsf-command-centre/src/shared/avatar.js so Helio's Agents tab shows the same faces as the
// Command Centre. Keep the two in step if the art changes.
const hx=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const mix=(h,t,k)=>{const a=hx(h),b=hx(t);return '#'+a.map((v,i)=>Math.round(v+(b[i]-v)*k).toString(16).padStart(2,'0')).join('')};
const lt=(h,k)=>mix(h,'#ffffff',k),dk=(h,k)=>mix(h,'#000000',k);
let uid=0;
export const CAST={pe:{skin:'#f2c9a2',shirt:'#1aa3c4',hair:'short',hc:'#2a2420',glasses:1},ops:{skin:'#b0734b',shirt:'#f08a24',hair:'hardhat',hc:'#ffc23d',mus:1,vest:1},mgr:{skin:'#e3ad86',shirt:'#7c5ce0',hair:'hijab',hc:'#9b7cf0'}};
const grad=(id,b)=>`<radialGradient id="${id}" cx="35%" cy="28%" r="80%"><stop offset="0" stop-color="${lt(b,.35)}"/><stop offset=".55" stop-color="${b}"/><stop offset="1" stop-color="${dk(b,.28)}"/></radialGradient>`;
export function clay(k){const c=CAST[k],p='a'+(uid++),F=n=>`url(#${p+n})`;
 let d=grad(p+'sk',c.skin)+grad(p+'sh',c.shirt)+grad(p+'hc',c.hc)+grad(p+'ns',dk(c.skin,.06)),s='';
 if(c.hair==='hijab')s+=`<path d="M38 96C38 46 66 26 100 26S162 46 162 96C162 130 156 150 150 166H50C44 150 38 130 38 96Z" fill="${F('hc')}"/>`;
 s+=`<path d="M26 228C26 172 56 150 100 150S174 172 174 228Z" fill="${F('sh')}"/>`;
 if(c.vest)s+=`<path d="M48 228C48 186 60 166 80 160L92 228ZM152 228C152 186 140 166 120 160L108 228Z" fill="#ffd23d"/>`;
 if(c.hair==='hijab')s+=`<path d="M52 140C60 168 80 180 100 180S140 168 148 140C150 160 146 176 136 186C120 196 80 196 64 186C54 176 50 160 52 140Z" fill="${F('hc')}"/>`;
 else s+=`<path d="M86 138h28v22c0 6-28 6-28 0Z" fill="${dk(c.skin,.12)}"/><circle cx="50" cy="100" r="11" fill="${F('sk')}"/><circle cx="150" cy="100" r="11" fill="${F('sk')}"/>`;
 s+=c.hair==='hijab'?`<ellipse cx="100" cy="100" rx="43" ry="47" fill="${F('sk')}"/>`:`<ellipse cx="100" cy="96" rx="50" ry="54" fill="${F('sk')}"/>`;
 if(c.hair==='short')s+=`<path d="M48 92C44 52 70 36 100 36S156 52 152 92C146 74 128 64 104 66C86 60 62 70 48 92Z" fill="${F('hc')}"/>`;
 if(c.hair==='hijab')s+=`<path d="M56 86C64 58 84 48 100 48S136 58 144 86C130 72 116 66 100 66S70 72 56 86Z" fill="${dk(c.hc,.1)}"/>`;
 if(c.hair==='hardhat')s+=`<path d="M46 74C46 38 72 22 100 22S154 38 154 74Z" fill="${F('hc')}"/><rect x="94" y="22" width="12" height="52" rx="6" fill="${lt(c.hc,.25)}"/><ellipse cx="100" cy="76" rx="62" ry="10" fill="${dk(c.hc,.12)}"/>`;
 const ey=c.hair==='hijab'?102:100;
 s+=`<path d="M72 ${ey-17}q10-6 20 0M108 ${ey-17}q10-6 20 0" stroke="#2a2226" stroke-width="4.5" fill="none" stroke-linecap="round"/><ellipse cx="82" cy="${ey}" rx="6.5" ry="8.5" fill="#22202a"/><ellipse cx="118" cy="${ey}" rx="6.5" ry="8.5" fill="#22202a"/><circle cx="84.5" cy="${ey-3}" r="2.2" fill="#fff"/><circle cx="120.5" cy="${ey-3}" r="2.2" fill="#fff"/>`;
 if(c.glasses)s+=`<g fill="rgba(255,255,255,.12)" stroke="#1d2030" stroke-width="3.5"><rect x="66" y="${ey-13}" width="31" height="25" rx="10"/><rect x="103" y="${ey-13}" width="31" height="25" rx="10"/></g>`;
 s+=`<ellipse cx="100" cy="${ey+15}" rx="10" ry="8" fill="${F('ns')}"/><ellipse cx="70" cy="${ey+20}" rx="9" ry="5" fill="#ff7d8a" opacity=".28"/><ellipse cx="130" cy="${ey+20}" rx="9" ry="5" fill="#ff7d8a" opacity=".28"/>`;
 if(c.mus)s+=`<path d="M80 ${ey+26}q20-12 40 0q-6 8-20 4q-14 4-20-4Z" fill="#2a1f1a"/>`;
 s+=`<path d="M86 ${ey+30}q14 12 28 0" stroke="#4a2420" stroke-width="4" fill="none" stroke-linecap="round"/><ellipse cx="78" cy="58" rx="16" ry="9" fill="#fff" opacity=".18" transform="rotate(-25 78 60)"/>`;
 return `<svg viewBox="0 0 200 236" aria-hidden="true"><defs>${d}</defs>${s}</svg>`}
