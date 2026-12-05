// The recordings annotate selected messages with comparisons available at that moment.
export function evidenceFigure(chart, esc) {
  if (!chart?.rows?.length || !(chart.scale > 0)) return '';
  const fmt = new Intl.NumberFormat('en', {maximumFractionDigits: 1});
  const rows = chart.rows.map(({label, value, approx, muted}) => {
    const measured = Number.isFinite(value);
    const width = measured ? Math.min(100, Math.max(0, value / chart.scale * 100)) : 0;
    const amount = measured ? (approx ? '≈' : '') + fmt.format(value) + esc(chart.unit) : 'Awaiting readings';
    return `<div class="ev-row"><div><span>${esc(label)}</span><b>${amount}</b></div>
      <div class="ev-track${measured ? '' : ' pending'}" aria-hidden="true"><i class="${muted ? 'reference' : ''}" style="width:${width}%"></i></div></div>`;
  }).join('');
  const check = chart.check;
  const verification = check ? `<div class="ev-check"><span>${esc(check.done)} of ${esc(check.total)} qualifying readings</span><div aria-hidden="true">${Array.from({length: check.total}, (_, i) => `<i class="${i < check.done ? 'observed' : ''}"></i>`).join('')}</div></div>` : '';
  return `<figure class="st-evidence"><figcaption>${esc(chart.title)}</figcaption>${rows}${verification}<p>${esc(chart.note)}</p></figure>`;
}
