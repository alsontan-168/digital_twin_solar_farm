// The agent card's profile section: what solar-agents says this agent is (its SOUL), its skills (playbooks),
// its tools, what it has learned (memory) and what it is doing now. Everything comes from GET /agent/profile/<role>.
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const H4 = (t) => `<h4 style="margin:16px 0 8px;font-size:12px;color:var(--mute)">${t}</h4>`;
const chip = (t) => `<code style="padding:4px 8px;border-radius:7px;background:rgba(255,255,255,.07);font:12px 'JetBrains Mono',monospace">${esc(t)}</code>`;

// SOUL.md without its title line, as paragraphs
const paragraphs = (text) => String(text || '').split(/\n\s*\n/).map((p) => p.trim()).filter((p) => p && !/^#\s/.test(p));
// a playbook's name: its first "# Title" line, else its id
const skillName = (doc) => { const m = /^#\s+(.+)$/m.exec(doc.text || ''); return m ? m[1].trim() : doc.id; };

// a verified outcome the agent learned: what was done where, what happened, and how sure the cause is
const factText = (f) => `${String(f.action || 'action').replace(/_/g, ' ')} on ${f.asset_id || '?'}: ${f.result || '?'} (cause ${f.cause_status || '?'}${f.case_id ? `, ${f.case_id}` : ''})`;

export function profileHTML(p) {
  const soul = paragraphs(p.soul && p.soul.text);
  const skills = p.playbooks || [], tools = p.tools || [], facts = ((p.memory && p.memory.facts) || []).filter((f) => f.status !== 'retracted');
  const task = p.current_task;
  return H4('Who I am') + (soul.length ? soul.map((t) => `<p style="margin:0 0 8px;font-size:13px;line-height:1.5">${esc(t)}</p>`).join('') : '<p class="empty">No SOUL.md.</p>')
    + (task ? H4('Working on') + `<p style="margin:0;font-size:13px">${esc(task.kind)} · ${esc(task.state)}</p>` : '')
    + H4('Skills') + (skills.length ? `<div style="display:flex;flex-wrap:wrap;gap:6px">${skills.map((d) => chip(`${skillName(d)}${skillName(d) !== d.id ? ` (${d.id})` : ''}`)).join('')}</div>` : '<p class="empty">No skills.</p>')
    + H4('Tools') + (tools.length ? `<div style="display:flex;flex-wrap:wrap;gap:6px">${tools.map(chip).join('')}</div>` : '<p class="empty">No tools.</p>')
    + H4('Memory') + (facts.length ? `<ul style="margin:0;padding-left:18px;font-size:13px">${facts.map((f) => `<li>${esc(factText(f))}</li>`).join('')}</ul>` : '<p class="empty">Nothing learned yet.</p>');
}
