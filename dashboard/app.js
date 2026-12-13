// Loads the data, draws the current page and carries out what's clicked.
import { $, html, show, iso, inDays, day, icon, options } from './ui.js';
import { NAV, NEXT, STEP, pages, sidebar, model, reader, application, history, shownJobs, interviewName } from './pages.js';

let m = null;                 // the data (see model in pages.js)
let drawerApp = null;         // the application open in the side panel, in full
let drawnDay = iso(new Date());
const S = { page: 'overview', more: false, tab: 'New', q: '', company: '', ctype: '', place: '', years: '', source: '', age: '', sort: 'newest', job: null, jobRows: STEP,
  view: 'table', aq: '', st: '', key: 'updated', dir: -1, appRows: STEP, cq: '', ct: '', rq: '', rc: '', skills: null, skillsFor: null, sk: '', sq: '', sg: '', sco: '', skill: '', news: false, firm: '', firms: false, month: iso(new Date()).slice(0, 7), details: new Map() };
const drawer = $('#drawer'), modal = $('#modal'), main = $('#main'), narrow = matchMedia('(max-width:860px)'), dark = matchMedia('(prefers-color-scheme:dark)');

// --------------------------------------------------------------- talking to the helper
const OFFLINE = 'Job Alert isn\'t running in the background, so nothing can be loaded or saved. Run "python3 job_alert.py install", then try again.';
async function call(path, body) {
  let res;
  try { res = await fetch('api/' + path, body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); }
  catch { throw Error(OFFLINE); }
  const data = await res.json().catch(() => ({ error: 'That didn\'t work. Refresh the page and try again.' }));
  if (!res.ok) throw Object.assign(Error(data.error), data);
  return data;
}
function take(data) { m = model(data); theme(); }
/** Saves a change, then redraws with what's really stored. Says so if it fails, and returns null. */
async function change(action, body, { quiet, keepDrawer } = {}) {
  try {
    const { result, data } = await call(action, body);
    if (['set_status', 'undo_status', 'edit_app', 'save_job', 'delete_app', 'note_job'].includes(action)) S.details.clear();
    take(data); draw();
    if (drawer.open && drawerApp && !keepDrawer) await openApp(drawerApp.id);
    return result;
  } catch (e) {
    if (quiet) throw e;
    toast(e.message); draw();   // puts a menu back to what's really saved
    if (drawer.open && drawerApp && !keepDrawer) renderDrawer();
    return null;
  }
}
async function refresh() {
  try { take(await call('data')); draw(); }
  catch (e) { if (!m) boot(e.message); }
}
function boot(message) {
  show($('#boot'), html`<b>Your dashboard couldn't open</b>${message}<button class="btn" data-do="retry">Try again</button>`);
}

// --------------------------------------------------------------- drawing
function theme() {
  const t = m.settings.theme; document.documentElement.dataset.theme = t === 'auto' ? (dark.matches ? 'dark' : 'light') : t;
}
/** Redraws the page in place: keeps the scroll position, the focus and anything half typed. */
function draw(top) {
  if (!m) return;
  $('#boot').hidden = true; $('.app').hidden = $('.top').hidden = false; drawnDay = iso(new Date());
  if (S.page === 'alerts') { const list = shownJobs(m, S); if (!list.some(j => j.id === S.job)) S.job = list[0]?.id ?? null; }
  const el = document.activeElement, typing = main.contains(el) && el.id && 'value' in el ? { id: el.id, value: el.value, at: el.type === 'search' || el.type === 'text' || el.tagName === 'TEXTAREA' ? el.selectionStart : null } : null;
  const scroll = ['#main', '.list', '.board', '#read'].map(s => [s, $(s)?.scrollTop, $(s)?.scrollLeft]), picked = main.contains(el) && el.dataset?.pick;
  show($('#side'), sidebar(m, S)); show(main, pages[S.page](m, S));
  const name = NAV.find(x => x?.[0] === S.page)[1]; $('#topname').textContent = name; document.title = `${name} - Job Alert`;
  if (top) { main.scrollTop = 0; scrollTo(0, 0); }
  else scroll.forEach(([s, y, x]) => { const e = $(s); if (e && !(s === '#read' && S.job !== S.read)) { e.scrollTop = y || 0; e.scrollLeft = x || 0; } });
  S.read = S.job;
  if (typing) { const e = document.getElementById(typing.id); if (e) { if (e.tagName !== 'SELECT' && e.type !== 'checkbox' && !e.dataset.search) e.value = typing.value; e.focus({ preventScroll: true }); if (typing.at !== null) e.setSelectionRange(typing.at, typing.at); } }
  else if (picked) $(`[data-pick="${picked}"]`)?.focus({ preventScroll: true });
  if (S.page === 'alerts' && S.job && !narrow.matches) details(S.job);
  if (S.page === 'skills' || S.page === 'analytics') loadSkills();
}
/** The ranking, loaded when its page opens and again after each check. */
async function loadSkills() {
  const now = String(m.last_check); if (S.skillsFor === now) return;
  S.skillsFor = now;
  let data; try { data = await call('skills'); } catch (e) { data = { error: e.message }; }
  if (data.error && S.skills && !S.skills.error) return;   // an older ranking is better than none
  S.skills = data; if (S.sco && !data.jobs?.some(j => j.c === S.sco)) S.sco = '';
  if (S.page === 'skills' || S.page === 'analytics') draw();
}
/** The long parts of a job, loaded the first time it's opened. */
async function details(id) {
  if (S.details.has(id) && !S.details.get(id).error) return;
  if (S.loading === id) return;
  S.loading = id;
  try { S.details.set(id, await call('job/' + id)); } catch (e) { S.details.set(id, { error: e.message }); }
  S.loading = null;
  if (S.page === 'alerts' && S.job === id && $('#read')) show($('#read'), reader(m, S, m.job(id)));
  if (drawer.open && !drawerApp && S.job === id) jobDrawer(id);
}
const inner = d => d.querySelector('.inner');
function jobDrawer(id) {   // small screens: a job opens over the list
  drawerApp = null;
  show(inner(drawer), html`<div style="padding:8px 12px 0;display:flex;justify-content:flex-end"><button class="btn bare ico" data-do="close" aria-label="Close">${icon('x')}</button></div><div class="read" style="padding-top:0">${reader(m, S, m.job(id))}</div>`);
  if (!drawer.open) drawer.showModal();
  details(id);
}
function renderDrawer() { const y = drawer.querySelector('.db')?.scrollTop; show(inner(drawer), application(m, drawerApp)); if (y) drawer.querySelector('.db').scrollTop = y; }
async function openApp(id) {
  try { drawerApp = await call('app/' + id); } catch (e) { drawerApp = null; if (drawer.open) drawer.close(); return toast(e.message); }
  if (!m.app(drawerApp.id)) return refresh();
  renderDrawer(); if (!drawer.open) drawer.showModal();
}
function go(page, { st, keep } = {}) {
  if (st !== undefined) { S.st = st; if (st) S.view = 'table'; }
  if (location.hash === '#' + page) draw(!keep); else location.hash = page;
}
function route() {
  const p = location.hash.slice(1); S.page = pages[p] ? p : 'overview'; S.skillsFor = null;
  $('#side').classList.remove('open'); $('[data-do=menu]').setAttribute('aria-expanded', false);
  if (drawer.open) drawer.close();
  draw(true);
}

// --------------------------------------------------------------- messages and forms
let timer;
const host = () => modal.open ? modal : drawer.open ? drawer : document.body;
function toast(message, buttons = [], stay) {
  const t = $('#toast'); if (t.matches(':popover-open')) t.hidePopover();
  host().append(t);   // only what's inside an open dialog can be clicked
  show(t, html`<span class="tx">${message}</span>${buttons.map((b, i) => html`<button data-toast="${i}">${b[0]}</button>`)}${(stay || !buttons.length) && html`<button data-toast="x" aria-label="Dismiss">${icon('x', 14)}</button>`}`);
  t.onclick = e => { const b = e.target.closest('[data-toast]'); if (!b) return; e.stopPropagation(); hideToast(); buttons[b.dataset.toast]?.[1](); };
  t.showPopover(); clearTimeout(timer); if (!stay) timer = setTimeout(hideToast, 7000);
}
function hideToast() { const t = $('#toast'); if (t.matches(':popover-open')) t.hidePopover(); document.body.append(t); }
for (const d of [drawer, modal]) {
  d.addEventListener('close', () => { if (d.contains($('#toast'))) { const t = $('#toast'), on = t.matches(':popover-open'); host().append(t); if (on) try { t.showPopover(); } catch { /* closed meanwhile */ } } if (d === drawer) { drawerApp = null; draw(); } });
  d.addEventListener('click', e => { if (e.target === d) d.close(); });
}
/** A form in a dialog. save(values) throws to keep it open and show why. */
function form({ title, fields, button = 'Save', danger, note, extra, wide, save }) {
  show(inner(modal), html`<form novalidate><h2>${title}</h2>${note && html`<p class="mute">${note}</p>`}<div class="grid">${fields.map(f => html`<label class="${f.half ? 'half' : ''}">${f.label}${f.type === 'select' ? html`<select class="pick" name="${f.name}">${options(f.options, f.value)}</select>` : f.type === 'textarea' ? html`<textarea name="${f.name}" placeholder="${f.hint || ''}">${f.value || ''}</textarea>` : html`<input class="field" name="${f.name}" type="${f.type || 'text'}" value="${f.value ?? ''}" placeholder="${f.hint || ''}" autocomplete="off">`}</label>`)}</div><p class="err" role="alert"></p><div class="end">${extra && html`<button type="button" class="btn warn" data-extra style="margin-right:auto">${extra[0]}</button>`}<button type="button" class="btn" data-do="close">Cancel</button><button class="btn ${danger ? 'danger' : 'pri'}">${button}</button></div></form>`);
  modal.classList.toggle('wide', !!wide);
  const f = modal.querySelector('form'), submit = f.querySelector('.end button:last-child'), err = f.querySelector('.err');
  f.onsubmit = async e => {
    e.preventDefault(); e.stopPropagation(); submit.disabled = true; submit.textContent = 'Working...'; err.textContent = '';
    try { await save(Object.fromEntries(new FormData(f))); if (modal.open && modal.contains(f)) modal.close(); }
    catch (x) { if (x.existing) { modal.close(); toast(x.message, [['Open it', () => openApp(x.existing)]]); } else err.textContent = x.message; }
    submit.disabled = false; submit.textContent = button;
  };
  if (extra) f.querySelector('[data-extra]').onclick = () => { modal.close(); extra[1](); };
  fields.forEach(x => x.suggest && suggest(f, f.elements[x.name], x.suggest));
  if (!modal.open) modal.showModal();
  f.querySelector('input,select,textarea')?.focus();
}
/** Turns a text box into one that searches a list. What's typed is kept even if it isn't on the list.
 *  from(): { names, removable: name => bool, remove: async name => {} } */
function suggest(f, input, from) {
  const list = document.createElement('div'), same = (a, b) => a.toLowerCase() === b.toLowerCase();
  let typed = false, on = -1;
  Object.assign(list, { id: `list-${input.name}`, className: 'sug', popover: 'manual' }); list.setAttribute('role', 'listbox'); list.setAttribute('aria-label', 'Companies');
  f.append(list);
  for (const [k, v] of Object.entries({ role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': list.id })) input.setAttribute(k, v);
  const opts = () => [...list.querySelectorAll('[role=option]')], isOpen = () => list.matches(':popover-open');
  const mark = i => { const o = opts(); on = i === null || !o.length ? -1 : (i + o.length) % o.length; o.forEach((x, n) => x.setAttribute('aria-selected', n === on)); if (o[on]) { input.setAttribute('aria-activedescendant', o[on].id); o[on].scrollIntoView({ block: 'nearest' }); } else input.removeAttribute('aria-activedescendant'); };
  const close = () => { if (isOpen()) list.hidePopover(); on = -1; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
  const place = () => { const r = input.getBoundingClientRect(), below = innerHeight - r.bottom - 12, up = below < 180 && r.top > below; Object.assign(list.style, { left: `${r.left}px`, width: `${r.width}px`, maxHeight: `${Math.min(260, up ? r.top - 12 : below)}px`, top: up ? 'auto' : `${r.bottom + 4}px`, bottom: up ? `${innerHeight - r.top + 4}px` : 'auto' }); };
  const draw = () => {
    const { names, removable } = from(), text = input.value.trim(), q = typed ? text.toLowerCase() : '', starts = n => n.toLowerCase().startsWith(q);
    const hits = names.filter(n => n.toLowerCase().includes(q)).sort((a, b) => starts(b) - starts(a) || a.localeCompare(b)), add = text && !names.some(n => same(n, text));
    if (!hits.length && !add) return close();
    show(list, html`${hits.map((n, i) => html`<div role="option" id="${list.id}-${i}" data-name="${n}"><span class="trunc">${n}</span>${removable(n) && html`<button type="button" tabindex="-1" data-forget="${n}" aria-label="Remove ${n} from this list" title="Remove from this list">${icon('x', 12)}</button>`}</div>`)}${add && html`<div role="option" id="${list.id}-add" class="add" data-name="${text}">${icon('plus', 13)}<span class="trunc">Add "${text}"</span></div>`}`);
    if (!isOpen()) list.showPopover();
    input.setAttribute('aria-expanded', 'true'); place(); list.scrollTop = 0;
    const now = hits.findIndex(n => same(n, text));   // nothing is highlighted until there's something to match
    mark(!text ? null : now >= 0 ? now : hits.length && typed ? 0 : hits.length);
  };
  const pick = o => { input.value = o.dataset.name; typed = false; close(); };
  input.addEventListener('input', () => { typed = true; draw(); });
  input.addEventListener('focus', () => { typed = false; draw(); });
  input.addEventListener('click', () => { if (!isOpen()) draw(); });
  input.addEventListener('blur', () => { const n = from().names.find(x => same(x, input.value.trim())); if (n) input.value = n; close(); });
  input.addEventListener('keydown', e => {
    if (e.isComposing) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!isOpen()) draw(); else mark(on < 0 && e.key === 'ArrowUp' ? -1 : on + (e.key === 'ArrowDown' ? 1 : -1)); }
    else if (e.key === 'Enter' && isOpen()) { e.preventDefault(); const o = opts()[on]; if (o) pick(o); else close(); }
    else if (e.key === 'Escape' && isOpen()) { e.preventDefault(); e.stopPropagation(); close(); }
  });
  list.addEventListener('mousedown', e => { if (e.target.closest('[role=option]')) e.preventDefault(); });   // keeps the cursor in the box
  list.addEventListener('click', async e => {
    e.stopPropagation();
    const x = e.target.closest('[data-forget]'), o = e.target.closest('[role=option]');
    if (x) { try { await from().remove(x.dataset.forget); if (same(input.value.trim(), x.dataset.forget)) input.value = ''; if (document.activeElement === input) draw(); } catch (err) { f.querySelector('.err').textContent = err.message; } } else if (o) pick(o);
  });
  f.addEventListener('scroll', () => isOpen() && place()); modal.addEventListener('close', close, { once: true });
}
/** Every company to choose from: watched, in the alerts, and typed in before. */
function companyList() {
  const known = new Map();
  for (const n of [...m.companies.map(c => c.name), ...m.jobs.map(j => j.company), ...m.saved_companies]) if (!known.has(n.toLowerCase())) known.set(n.toLowerCase(), n);
  const found = new Set([...m.companies.map(c => c.name), ...m.jobs.map(j => j.company)].map(n => n.toLowerCase()));
  return { names: [...known.values()], removable: n => !found.has(n.toLowerCase()) && !m.peopleAt(n).length, remove: n => must('forget_company', { name: n }) };
}
const must = (action, body) => change(action, body, { quiet: true });
const appList = () => [...m.apps].sort((a, b) => a.company.localeCompare(b.company)).map(a => [a.id, `${a.company}, ${a.title}`]);

const addApp = () => form({ title: 'Add application', button: 'Add application', note: 'People, dates and notes can be added after.',
  fields: [{ name: 'url', label: 'Job link', type: 'url', hint: 'https://' }, { name: 'company', label: 'Company', half: 1 }, { name: 'title', label: 'Position', half: 1 },
    { name: 'status', label: 'Status', type: 'select', options: m.choices.statuses, value: 'Applied', half: 1 }, { name: 'applied', label: 'Applied on', type: 'date', value: iso(new Date()), half: 1 }],
  save: async v => { const r = await must('add_app', v); go('applications', { st: '', keep: true }); toast(`${v.company} added.`, [['Open it', () => openApp(r.id)]]); } });

function interviewForm(i, app) {
  const a = i && m.app(i.app_id), soon = new Date(); soon.setDate(soon.getDate() + 1);
  form({ title: i ? `${interviewName(i)}, ${a.company}` : 'Schedule interview', button: i ? 'Save' : 'Schedule', wide: true,
    fields: [...(i ? [] : [{ name: 'app', label: 'Application', type: 'select', options: appList(), value: app }]),
      { name: 'round', label: 'Round', hint: 'Round 1, system design...', value: i?.round, half: 1 }, { name: 'kind', label: 'Type', type: 'select', options: m.choices.kinds, value: i?.kind || 'Technical', half: 1 },
      { name: 'starts', label: 'Starts', type: 'datetime-local', value: i?.starts || iso(soon) + 'T11:00', half: 1 }, { name: 'minutes', label: 'Minutes', type: 'number', value: i?.minutes || 60, half: 1 },
      { name: 'mode', label: 'Where', type: 'select', options: m.choices.modes, value: i?.mode || 'Online', half: 1 }, { name: 'link', label: 'Meeting link', type: 'url', hint: 'https://', value: i?.link, half: 1 },
      { name: 'interviewer', label: 'Interviewer', hint: 'Name and role', value: i?.interviewer }, { name: 'prep', label: 'Preparation notes', type: 'textarea', value: i?.prep },
      ...(i ? [{ name: 'outcome', label: 'Outcome', type: 'select', options: m.choices.outcomes.map(o => [o, o || 'Not added yet']), value: i.outcome }, { name: 'feedback', label: 'Feedback', type: 'textarea', hint: 'What they asked, what to do better', value: i.feedback }] : [])],
    extra: i && ['Delete', () => confirmThen('Delete this interview?', 'Its notes and feedback go too.', 'Delete interview', () => must('delete_interview', { id: i.id }), 'Interview deleted.')],
    save: async v => { const r = await must('save_interview', { ...v, app: Number(v.app), ...(i && { id: i.id }) }); toast(i ? 'Interview saved.' : r.moved ? 'Interview scheduled, and the application moved to Interview.' : 'Interview scheduled.'); } });
}
const followupForm = (f, app) => form({ title: f ? `Follow-up, ${m.app(f.app_id).company}` : 'Add follow-up', button: f ? 'Save' : 'Add follow-up',
  fields: [...(f ? [] : [{ name: 'app', label: 'Application', type: 'select', options: appList(), value: app }]), { name: 'due', label: 'Date', type: 'date', value: f?.due || inDays(m.settings.follow_up_days || 7) }, { name: 'note', label: 'Note', type: 'textarea', hint: 'Who to message, what to say', value: f?.note }],
  extra: f && ['Delete', async () => { if (await change('delete_followup', { id: f.id })) toast('Follow-up deleted.'); }],
  save: async v => { await must('save_followup', { ...v, app: Number(v.app), ...(f && { id: f.id }) }); toast(f ? 'Follow-up saved.' : `Follow-up set for ${day(v.due)}.`); } });
function personForm(p, { company, job } = {}) {
  const about = [['', 'No particular job'], ...m.jobs.filter(j => !j.hidden || j.id === (p?.job_id || job)).map(j => [j.id, `${j.company}, ${j.title}`])];
  form({ title: p ? p.name : 'Add person', button: p ? 'Save' : 'Add person', wide: true, note: !p && 'Copy the link from their LinkedIn profile.',
    fields: [{ name: 'profile', label: 'LinkedIn profile', type: 'url', hint: 'https://www.linkedin.com/in/...', value: p?.profile },
      { name: 'name', label: 'Name', hint: p ? '' : 'Taken from the link if it can be', value: p?.name, half: 1 }, { name: 'company', label: 'Company', hint: 'Search or add a company', value: p?.company || company, half: 1, suggest: companyList },
      { name: 'role', label: 'Their job', hint: 'Software Engineer, recruiter...', value: p?.role, half: 1 }, { name: 'city', label: 'City', value: p?.city, half: 1 },
      { name: 'job_id', label: 'Job you want a referral for', type: 'select', options: about, value: p?.job_id || job || '' },
      { name: 'stage', label: 'Stage', type: 'select', options: m.choices.stages, value: p?.stage || 'To connect', half: 1 }, { name: 'due', label: 'Follow up on', type: 'date', value: p?.due, half: 1 },
      { name: 'notes', label: 'Notes', type: 'textarea', hint: 'How you know them, what you said', value: p?.notes }],
    extra: p && ['Delete', () => confirmThen(`Delete ${p.name}?`, 'They\'re removed from your list, with your notes about them.', 'Delete', async () => { await must('delete_person', { id: p.id }); redrawJob(); }, `${p.name} deleted.`)],
    save: async v => {
      const name = v.company.trim(), fresh = !companyList().names.some(n => n.toLowerCase() === name.toLowerCase());
      const r = await must('save_person', { ...v, ...(p && { id: p.id }) }); redrawJob();
      toast(`${p ? 'Saved.' : `${r.name} added to your referrals.`}${fresh ? ` ${name} is on your company list for next time.` : ''}`,
        fresh ? [['Check it for jobs too', () => companyForm(name)]] : p || S.page === 'referrals' ? [] : [['See the list', () => go('referrals')]]);
    } });
}
const redrawJob = () => { if (drawer.open && !drawerApp && S.job) jobDrawer(S.job); };
async function movePerson(id, stage) {
  const p = m.person(id), r = await change('move_person', { id: p.id, stage }); if (!r) return;
  redrawJob();
  const next = r.due ? ` Follow-up set for ${day(r.due)}.` : stage === 'Connected' ? ' You can ask for a referral now.' : '';
  toast(`${p.name} moved to "${stage}".${next}`, [['Undo', async () => { if (await change('move_person', { id: p.id, stage: r.was.stage, undo: r.was })) redrawJob(); }]]);
}
function askMoved(id) {   // their profile has just opened in a new tab
  const p = m.person(id), ask = { 'To connect': `Did you send ${p.name} a request?`, 'Request sent': `Did ${p.name} accept?`, Connected: `Did you ask ${p.name} for a referral?` }[p.stage];
  if (ask) toast(ask, [['Yes', () => movePerson(id, NEXT[p.stage][0])]], true);
}
const companyForm = name => form({ title: 'Add company', button: 'Add company', note: 'For a company that isn\'t built in, paste a link to any job on its careers site.',
  fields: [{ name: 'name', label: 'Company', value: name }, { name: 'url', label: 'Job link (optional)', type: 'url', hint: 'https://' }, { name: 'type', label: 'Type', type: 'select', options: [['', 'Pick one if you know it'], ...m.all_types] }],
  save: async v => { const r = await must('add_company', v); toast(r.readable ? `Watching ${r.name} from the next check.` : `${r.name} added, but its careers site can't be checked automatically.`); } });
const confirmThen = (title, note, button, run, done, danger = true) => form({ title, note, button, danger, fields: [], save: async () => { await run(); toast(done); } });

// --------------------------------------------------------------- what the buttons do
const readyResume = j => j?.resume?.status === 'ready' ? j.resume.name : '';
const afterJob = () => { const l = shownJobs(m, S), i = l.findIndex(j => j.id === S.job); return (l[i + 1] || l[i - 1])?.id ?? null; };
async function saveJob(id, status = 'Saved') {
  const j = m.job(id), next = S.page === 'alerts' && S.job === id ? afterJob() : S.job, was = S.tab;
  const r = await change('save_job', { job: id, status, resume: readyResume(j) }); if (!r) return;
  if (S.page === 'alerts' && was === 'New') { S.job = next; draw(); }
  if (drawer.open && !drawerApp) jobDrawer(id);
  toast(status === 'Saved' ? `Saved ${j.title}.` : applied(r.id), [['Undo', () => r.created ? change('delete_app', { id: r.id }) : change('undo_status', { event: r.event })]]);
}
const applied = id => { const a = m.app(id); return a.next_followup ? `${a.company} marked as applied. Follow-up set for ${day(a.next_followup)}.` : `${a.company} marked as applied.`; };
async function hideJob(id) {
  const hidden = !m.job(id).hidden, next = S.page === 'alerts' && S.job === id && S.tab !== 'All' ? afterJob() : S.job;
  if (!await change('hide_job', { job: id, hidden })) return;
  S.job = next; draw(); if (drawer.open && !drawerApp) drawer.close();
  toast(hidden ? 'Marked as not relevant.' : 'Back in your alerts.', [['Undo', () => change('hide_job', { job: id, hidden: !hidden })]]);
}
async function setStatus(id, status) {
  const a = m.app(id); if (a.status === status) return;
  const r = await change('set_status', { id, status, resume: a.job_id ? readyResume(m.job(a.job_id)) : '' });
  if (r?.event) toast(status === 'Applied' ? applied(id) : `${a.company} moved to ${status}.`, [['Undo', () => change('undo_status', { event: r.event })]]);
}
function askApplied(id) {   // the job page has just opened in a new tab
  const a = m.appOf(m.job(id)); if (a && a.status !== 'Saved') return;
  toast(`Did you apply to ${m.job(id).company}?`, [['Yes, mark as applied', () => saveJob(id, 'Applied')]], true);
}
const reopen = id => { if (drawer.open && !drawerApp) jobDrawer(id); };
/** Said before a resume is replaced or deleted, as it may be the one a company has. */
const sentNote = id => { const a = m.appOf(m.job(id)); return a && a.status !== 'Saved' ? ` You've marked this job as ${a.status.toLowerCase()}, so keep a copy if you sent this one.` : ''; };
const rewriteResume = id => confirmThen('Write this resume again?', `It takes a minute or two and uses your OpenRouter credit. Your current one stays until the new one is ready, then moves to the Deleted folder in Job Alert Resumes. Changes you made in Word aren't carried over.${sentNote(id)}`, 'Regenerate',
  async () => { await must('make_resume', { job: id, replace: m.job(id).resume?.made }); reopen(id); }, 'Writing a new resume. It takes a minute or two.', false);
const deleteResume = id => form({ title: 'Delete this resume?', note: `The PDF and Word files move to the Deleted folder in Job Alert Resumes.${sentNote(id)}`, button: 'Delete resume', danger: true, fields: [],
  save: async () => { await must('delete_resume', { job: id }); reopen(id); toast('Resume deleted.', [['Undo', async () => { if (await change('restore_resume', { job: id })) reopen(id); }]]); } });
async function makeResume(id) { if (await change('make_resume', { job: id })) { if (drawer.open && !drawerApp) jobDrawer(id); toast('Writing your resume. It takes a minute or two.'); } }
async function editApp(el) {
  const key = el.dataset.edit, id = drawerApp.id;
  if ((drawerApp[key] || '') === el.value) return;
  try { await change('edit_app', { id, fields: { [key]: el.value } }, { quiet: true, keepDrawer: true }); el.removeAttribute('aria-invalid'); }
  catch (e) { el.setAttribute('aria-invalid', true); return toast(e.message); }
  const x = await call('app/' + id).catch(() => null);   // only the history is redrawn, so typing in the next box isn't interrupted
  if (x && drawerApp?.id === id) { drawerApp = x; if (el.tagName !== 'TEXTAREA') el.value = x[key] || ''; show($('#history'), history(x)); toast('Saved.'); }
}

const DO = {
  menu: b => b.setAttribute('aria-expanded', $('#side').classList.toggle('open')),
  theme: () => change('set_setting', { name: 'theme', value: document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark' }),
  close: b => b.closest('dialog').close(), retry: () => { show($('#boot'), html`<span class="spin"></span>Loading your dashboard`); refresh(); },
  'toggle-more': () => { S.more = !S.more; draw(); }, board: () => { S.view = 'board'; go('applications', { st: '' }); },
  'add-app': addApp, 'add-company': () => companyForm(), 'add-interview': b => interviewForm(null, b.dataset.for), 'add-followup': b => followupForm(null, b.dataset.for),
  'toggle-firms': () => { S.firms = !S.firms; draw(); }, 'toggle-news': () => { S.news = !S.news; draw(); }, 'reload-skills': () => { S.skills = S.skillsFor = null; draw(); }, 'clear-skills': () => { S.sk = S.sq = S.sg = S.sco = ''; draw(); },
  'add-person': b => personForm(null, { company: b.dataset.company, job: b.dataset.about }), 'clear-people': () => { S.rq = S.rc = ''; draw(); },
  'clear-companies': () => { S.cq = S.ct = ''; draw(); }, 'clear-jobs': () => { Object.assign(S, { q: '', company: '', ctype: '', place: '', years: '', source: '', age: '', tab: 'All' }); draw(); }, 'clear-apps': () => { S.aq = S.st = ''; draw(); },
};
const find = (list, id) => m[list].find(x => x.id === Number(id));
/** data-<name>="value" on a button runs the matching line here. */
const CLICK = {
  do: (v, b) => DO[v](b), go: (v, b) => go(v, b.dataset.st === undefined ? {} : { st: b.dataset.st }), save: v => saveJob(v), hide: v => hideJob(v), resume: v => makeResume(v), rewrite: v => rewriteResume(v), unresume: v => deleteResume(v), apply: v => setTimeout(askApplied, 300, v),
  job: v => { const j = m.job(v); Object.assign(S, { tab: j.hidden || m.appOf(j) ? 'All' : 'New', job: v, q: '', company: '', ctype: '', place: '', years: '', source: '', age: '' }); go('alerts'); if (narrow.matches) setTimeout(jobDrawer, 50, v); },
  pick: v => { S.job = v; if (S.details.get(v)?.error) S.details.delete(v); draw(); if (narrow.matches) jobDrawer(v); },
  person: v => personForm(m.person(v)), step: (v, b) => movePerson(v, b.dataset.to), profile: v => setTimeout(askMoved, 300, v),
  sktab: v => { S.sk = v; draw(true); }, skill: v => { S.skill = S.skill === v ? '' : v; draw(); document.querySelector(`button[data-skill="${CSS.escape(v)}"]`)?.focus({ preventScroll: true }); },
  firm: v => { S.firm = S.firm === v ? '' : v; draw(); document.querySelector(`button[data-firm="${CSS.escape(v)}"]`)?.focus({ preventScroll: true }); },
  app: v => openApp(v), interview: v => interviewForm(find('interviews', v)), followup: v => followupForm(find('followups', v)),
  done: async v => { const f = find('followups', v); if (await change('finish_followup', { id: f.id, done: true })) toast(`Follow-up with ${m.app(f.app_id).company} done.`, [['Undo', () => change('finish_followup', { id: f.id, done: false })], ['Set the next one', () => followupForm(null, f.app_id)]]); },
  tab: v => { S.tab = v; S.jobRows = STEP; draw(true); }, view: v => { S.view = v; draw(true); }, more: v => { S[v] += STEP; draw(); },
  sort: v => { S.dir = S.key === v ? -S.dir : ['applied', 'updated'].includes(v) ? -1 : 1; S.key = v; draw(); },
  month: v => { const d = new Date(S.month + '-01T00:00'); S.month = iso(v === '0' ? new Date() : new Date(d.getFullYear(), d.getMonth() + Number(v), 1)).slice(0, 7); draw(); },
  unwatch: v => confirmThen(`Stop watching ${v}?`, 'You won\'t get new jobs from it. Jobs and applications you already have stay.', 'Stop watching', () => must('remove_company', { name: v }), `Stopped watching ${v}.`),
  remove: v => { const a = m.app(v); confirmThen(`Remove ${a.company} from the tracker?`, 'Its history, interviews and follow-ups are deleted for good. The job stays in your alerts.', 'Remove', async () => { drawer.close(); await must('delete_app', { id: a.id }); }, `${a.company} removed.`); },
};
document.addEventListener('click', e => {
  if (e.target.closest('select,input,textarea,label')) return;
  const b = e.target.closest('button,a,tr[data-app],tr[data-skill],tr[data-firm]'); if (!b) return;
  const k = Object.keys(b.dataset).find(k => CLICK[k]); if (k) CLICK[k](b.dataset[k], b);
});
document.addEventListener('change', async e => {
  const el = e.target, d = el.dataset;
  if (d.status) setStatus(Number(d.status), el.value);
  else if (d.set) { S[d.set] = el.value; S.jobRows = S.appRows = STEP; draw(); }
  else if (d.edit) editApp(el);
  else if (d.note) { const n = el.value, id = d.note; if (await change('note_job', { job: id, notes: n })) { if (drawer.open && !drawerApp) jobDrawer(id); toast('Note saved.'); } }
  else if (d.setting) { if (await change('set_setting', { name: d.setting, value: d.setting === 'theme' ? el.value : Number(el.value) })) toast('Saved.'); }
});
document.addEventListener('input', e => { const k = e.target.dataset.search; if (k) { S[k] = e.target.value; S.jobRows = S.appRows = STEP; draw(); } });
document.addEventListener('submit', async e => {
  if (e.target.id !== 'profile') return; e.preventDefault();
  const f = e.target, v = Object.fromEntries(new FormData(f));
  try { await must('set_profile', { ...v, desktop: 'desktop' in v }); toast('Saved. The next check uses it.'); } catch (x) { (($('#profile') || f).querySelector('.err')).textContent = x.message; }
});
// Dragging between the columns of the board. The same change can be made from the status menu, without a mouse.
let drag = null;
const lanes = over => document.querySelectorAll('.lane').forEach(l => l.classList.toggle('over', l === over));
document.addEventListener('dragstart', e => { const t = e.target.closest?.('.tile'); if (t) { drag = Number(t.dataset.app); t.classList.add('drag'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', t.dataset.app); } });
document.addEventListener('dragover', e => { if (!drag) return; const l = e.target.closest?.('.lane'); lanes(l); if (l) e.preventDefault(); });
document.addEventListener('drop', e => { const l = e.target.closest?.('.lane'); if (l && drag) { e.preventDefault(); setStatus(drag, l.dataset.lane); } });
document.addEventListener('dragend', () => { drag = null; lanes(null); document.querySelectorAll('.drag').forEach(t => t.classList.remove('drag')); });
document.addEventListener('keydown', e => {
  if (S.page !== 'alerts' || !m || e.metaKey || e.ctrlKey || e.altKey || e.target.matches?.('input,select,textarea') || $('dialog[open]')) return;
  const list = shownJobs(m, S), i = list.findIndex(j => j.id === S.job), k = e.key.toLowerCase(); if (i < 0) return;
  if (k === 'j' || k === 'k') { const j = list[i + (k === 'j' ? 1 : -1)]; if (!j) return; S.job = j.id; if (list.indexOf(j) >= S.jobRows) S.jobRows += STEP; draw(); const b = $(`[data-pick="${j.id}"]`); b.focus({ preventScroll: true }); b.scrollIntoView({ block: 'nearest' }); }
  else if (k === 's' && !m.appOf(list[i])) saveJob(S.job); else if (k === 'x' && !m.appOf(list[i])) hideJob(S.job); else if (k === 'o') $('#read [data-apply]').click();
});

// --------------------------------------------------------------- staying up to date
/** New jobs, resumes being written, or the date changing. Never while something is being typed or dragged. */
const busy = () => document.hidden || drag || modal.open || document.activeElement?.matches?.('input,textarea,select');
setInterval(async () => {
  if (!m || busy()) return;
  const writing = m.jobs.some(j => j.resume?.status === 'working');
  if (!writing && Date.now() - last < 60000 && drawnDay === iso(new Date())) return;
  last = Date.now(); await refresh();
  if (writing && drawer.open) drawerApp ? renderDrawer() : S.job && jobDrawer(S.job);
}, 3000);
let last = Date.now();
narrow.addEventListener('change', () => m && S.page === 'alerts' && draw());   // a widened window shows the job beside the list
document.addEventListener('visibilitychange', () => { if (!document.hidden && m && !busy()) { last = Date.now(); refresh(); } });
dark.addEventListener('change', () => m && theme());
addEventListener('hashchange', route);
show($('[data-do=menu]'), icon('menu'));
await refresh(); route();
