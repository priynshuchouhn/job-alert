// Small building blocks: safe templates, dates, icons and status marks.

export const $ = s => document.querySelector(s);

class Safe { constructor(s) { this.s = s; } toString() { return this.s; } }
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const put = v => v instanceof Safe ? v.s : Array.isArray(v) ? v.map(put).join('') : v === null || v === undefined || v === false ? '' : esc(v);
/** html`...` escapes everything put into it, except other html`...` pieces. */
export const html = (parts, ...values) => new Safe(parts.reduce((out, p, i) => out + put(values[i - 1]) + p));
export const show = (el, safe) => { if (!(safe instanceof Safe)) throw Error('Use html`...`'); el.innerHTML = safe.s; };
/** Only web links are ever put in an href. */
export const web = u => /^https?:\/\//i.test(u || '') ? u : '#';

// --- dates. Days are "2026-12-31", moments are "2026-12-31T09:30" (both local), timestamps are seconds.
export const toDate = v => typeof v === 'number' ? new Date(v * 1000) : new Date(v.length === 10 ? v + 'T00:00' : v);
const two = n => String(n).padStart(2, '0');
export const iso = d => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
export const inDays = n => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d); };
/** Whole days from today: -1 is yesterday. */
export const daysTo = v => { const d = toDate(v), t = new Date(); return Math.round((Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) - Date.UTC(t.getFullYear(), t.getMonth(), t.getDate())) / 864e5); };
export const day = v => { const d = toDate(v); return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', ...(d.getFullYear() !== new Date().getFullYear() && { year: 'numeric' }) }); };
export const clock = v => { const d = toDate(v); return `${two(d.getHours())}:${two(d.getMinutes())}`; };
export const rel = v => { const n = daysTo(v); return n === 0 ? 'Today' : n === -1 ? 'Yesterday' : n === 1 ? 'Tomorrow' : n < 0 && n > -7 ? `${-n} days ago` : day(v); };
export const low = v => rel(v).replace(/^[TY]/, c => c.toLowerCase());
export const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;

// --- pictures
const PATHS = {
  overview: 'M3 3h7v7H3zM14 3h7v4h-7zM14 11h7v10h-7zM3 14h7v7H3z', alerts: 'M4 13h4l2 3h4l2-3h4M4 13l2.5-8h11L20 13v6H4z',
  applications: 'M4 5h16M4 12h16M4 19h10', interviews: 'M4 5h16v11H9l-5 4z', calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  analytics: 'M4 20V10M10 20V4M16 20v-7M21 20H3', companies: 'M4 21V4h10v17M14 9h6v12M8 8h2M8 12h2M8 16h2M2 21h20',
  skills: 'M12 3l9 5-9 5-9-5zM3 12.500l9 5 9-5M3 17l9 5 9-5',
  referrals: 'M9 4a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7M3 20c0-3.500 2.500-5.500 6-5.500s6 2 6 5.500M16 4.500a3.500 3.500 0 0 1 0 6M17.500 14.800c2.200.7 3.500 2.500 3.500 5.200',
  followups: 'M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18', settings: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14M20 20l-4-4', menu: 'M4 7h16M4 12h16M4 17h16', x: 'M6 6l12 12M18 6 6 18',
  plus: 'M12 5v14M5 12h14', out: 'M8 16 17 7M9 7h8v8', save: 'M6 4h12v16l-6-4-6 4z', left: 'M15 5l-7 7 7 7', right: 'M9 5l7 7-7 7',
  hide: 'M4 4l16 16M9.5 5.4A10 10 0 0 1 12 5c5 0 8.5 4.5 9.500 7a14 14 0 0 1-2.600 3.800M6.500 7A14 14 0 0 0 2.500 12c1 2.500 4.500 7 9.500 7a9 9 0 0 0 4-1',
  doc: 'M6 3h8l4 4v14H6zM14 3v4h4', ok: 'M5 12l5 5 9-10', up: 'M12 19V5M6 11l6-6 6 6', down: 'M12 5v14M6 13l6 6 6-6', same: 'M6 12h12',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.400 1.400M17.600 17.600 19 19M19 5l-1.400 1.400M6.400 17.600 5 19',
};
export const icon = (n, size = 16) => new Safe(`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${PATHS[n]}"/></svg>`);

/** A ring that fills as an application moves forward, so a status never relies on colour alone. */
export const mark = (status, size = 14) => {
  const c = `var(--${status.toLowerCase()})`, fill = { Applied: .25, Assessment: .5, Interview: .75 }[status];
  const ring = `<circle cx="8" cy="8" r="6.2" fill="none" stroke="${c}" stroke-width="1.6"${status === 'Saved' ? ' stroke-dasharray="2.4 2.47"' : ''}/>`;
  const line = d => `<circle cx="8" cy="8" r="7" fill="${c}"/><path d="${d}" fill="none" stroke="var(--panel)" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>`;
  const inside = status === 'Offer' ? line('M5 8.2l2.1 2.1L11 6') : status === 'Rejected' ? line('M5.7 5.7l4.6 4.6M10.3 5.7l-4.6 4.6')
    : ring + (status === 'Withdrawn' ? `<path d="M5 8h6" stroke="${c}" stroke-width="1.6"/>` : fill ? `<circle cx="8" cy="8" r="2" fill="none" stroke="${c}" stroke-width="4" stroke-dasharray="${(fill * 12.566).toFixed(2)} 20" transform="rotate(-90 8 8)"/>` : '');
  return new Safe(`<svg width="${size}" height="${size}" viewBox="0 0 16 16" aria-hidden="true">${inside}</svg>`);
};
/** A company's types: ['Product', 'Startup'] as small badges. The word is always there, so color isn't the only clue. */
export const types = list => html`<span class="types">${list.map(t => html`<span class="type" data-type="${t}">${t}</span>`)}</span>`;
export const status = s => html`<span class="st">${mark(s)}${s}</span>`;
export const initials = (company, big) => {
  const letters = company.split(/\s+/).filter(w => /^[\p{L}\p{N}]/u.test(w)).map(w => [...w][0]).join('').slice(0, 2).toUpperCase() || '?';
  return html`<span class="mono ${big ? 'lg' : ''}" style="--h:${[...company].reduce((a, c) => (a * 31 + c.codePointAt(0)) >>> 0, 7) % 360}" aria-hidden="true">${letters}</span>`;
};
export const options = (list, chosen) => list.map(o => { const [v, label] = Array.isArray(o) ? o : [o, o]; return html`<option value="${v}" ${String(v) === String(chosen ?? '') ? html`selected` : ''}>${label}</option>`; });
export const empty = (title, text, action) => html`<div class="empty"><b>${title}</b>${text}${action ? html`<br>${action}` : ''}</div>`;
