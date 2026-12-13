// What each page looks like. Nothing here changes data: app.js does that.
import { html, web, toDate, iso, daysTo, day, clock, rel, low, plural, icon, mark, status, types, initials, options, empty } from './ui.js';

export const LANES = ['Saved', 'Applied', 'Assessment', 'Interview', 'Offer', 'Rejected'];
export const NAV = [['overview', 'Overview'], ['alerts', 'Job alerts'], ['applications', 'Applications'], ['referrals', 'Referrals'], ['interviews', 'Interviews'], ['calendar', 'Calendar'], ['analytics', 'Analytics'], ['skills', 'Skills'],
  null, ['companies', 'Companies'], ['followups', 'Follow-ups'], ['settings', 'Settings']];
const STEP = 100, ENOUGH = 10;   // rows shown at a time; how many it takes before a rate means something

/** The view of the data every page works from. */
export function model(data) {
  const apps = new Map(data.apps.map(a => [a.id, a])), byJob = new Map(data.apps.filter(a => a.job_id).map(a => [a.job_id, a]));
  const now = iso(new Date()) + 'T' + clock(Date.now() / 1000);
  const m = { ...data, app: id => apps.get(Number(id)), appOf: j => byJob.get(j.id), job: id => data.jobs.find(j => j.id === id),
    by: s => data.apps.filter(a => a.status === s), fresh: data.jobs.filter(j => !j.hidden && !byJob.has(j.id)) };
  const closed = id => ['Rejected', 'Withdrawn'].includes(m.app(id)?.status);
  m.coming = data.interviews.filter(i => i.outcome !== 'Cancelled' && i.starts >= now);
  m.past = data.interviews.filter(i => !m.coming.includes(i)).reverse();
  m.open = data.followups.filter(f => !f.done && !closed(f.app_id));
  m.due = m.open.filter(f => daysTo(f.due) <= 0);
  m.deadlines = data.apps.filter(a => a.deadline && a.status === 'Assessment').sort((a, b) => a.deadline < b.deadline ? -1 : 1);
  m.typesOf = company => data.company_types[company] || [];
  m.person = id => data.contacts.find(p => p.id === Number(id));
  m.peopleAt = company => data.contacts.filter(p => p.company.toLowerCase() === company.toLowerCase());
  return m;
}

const years = j => j.min_years === null ? 'Experience not stated' : `${j.min_years}+ years`;
const statusPick = (a, box) => html`<span class="stsel ${box ? 'box' : ''}">${mark(a.status)}<select data-status="${a.id}" aria-label="Status of ${a.title} at ${a.company}">${options(['Saved', 'Applied', 'Assessment', 'Interview', 'Offer', 'Rejected', 'Withdrawn'], a.status)}</select></span>`;
const filter = (S, key, label, values) => html`<select class="pick ${S[key] ? 'on' : ''}" id="f-${key}" data-set="${key}" aria-label="${label}">${options([['', label], ...values], S[key])}</select>`;
const ofType = (m, company, type) => !type || (type === 'none' ? !m.typesOf(company).length : m.typesOf(company).includes(type));
/** Product, Service or Startup, with how many of these rows each one has. */
const typeFilter = (m, S, key, names) => { const n = t => names.filter(c => ofType(m, c, t)).length; return filter(S, key, 'Company type', [...m.all_types.map(t => [t, `${t} (${n(t)})`]), ...(n('none') ? [['none', `Not set (${n('none')})`]] : [])]); };
const search = (S, key, text) => html`<div class="search">${icon('search', 14)}<input class="field" id="s-${key}" type="search" data-search="${key}" placeholder="${text}" aria-label="${text}" value="${S[key]}"></div>`;
const moreRows = (S, key, total) => total > S[key] && html`<div class="more"><button class="btn" data-more="${key}">Show ${Math.min(STEP, total - S[key])} more</button></div>`;
const interviewName = i => i.round || `${i.kind} interview`;

export function sidebar(m, S) {
  const count = { alerts: m.fresh.length, applications: m.apps.length, interviews: m.coming.length, followups: m.due.length, referrals: m.contacts.filter(p => p.due && daysTo(p.due) <= 0).length };
  return html`<div class="brand">${mark('Interview', 18)}Job Alert</div><h3 style="padding-top:0">Workspace</h3>
    ${NAV.map(x => x ? html`<a class="nav" href="#${x[0]}" style="text-decoration:none" ${S.page === x[0] ? html`aria-current="page"` : ''}>${icon(x[0])}${x[1]}${count[x[0]] ? html`<b class="num">${count[x[0]]}</b>` : ''}</a>` : html`<h3>Management</h3>`)}
    <div class="foot"><span>${m.last_check ? `Last check ${daysTo(m.last_check) ? low(m.last_check) + ', ' : ''}${clock(m.last_check)}` : 'No checks yet'}</span><button class="btn" data-do="theme">${icon('sun', 14)}Switch theme</button></div>`;
}

/** Things with a date on them: late first, then the next week. */
function nextUp(m) {
  return [
    ...m.open.map(f => ({ at: f.due, app: m.app(f.app_id), what: m.app(f.app_id).status === 'Offer' ? 'Follow up on the offer' : 'Follow up', sub: f.note, done: f.id })),
    ...m.deadlines.map(a => ({ at: a.deadline, app: a, what: 'Assessment due' })),
    ...m.contacts.filter(p => p.due).map(p => ({ at: p.due, person: p, company: p.company, what: p.stage === 'Request sent' ? `See if ${p.name} accepted` : `Follow up with ${p.name}`, sub: p.role || p.stage })),
    ...m.coming.map(i => ({ at: i.starts, app: m.app(i.app_id), what: interviewName(i), sub: `${i.minutes} min, ${i.mode.toLowerCase()}` })),
  ].filter(x => daysTo(x.at) <= 7).sort((a, b) => a.at < b.at ? -1 : 1);
}

const jobRow = j => html`<li>${initials(j.company)}<div class="tx"><button class="trunc" data-job="${j.id}">${j.title}</button><p class="trunc">${j.company}, ${j.location || 'location not shown'}, ${years(j).toLowerCase()}${j.match && j.match[0].length + j.match[1].length ? html`, ${j.match[0].length} of ${j.match[0].length + j.match[1].length} skills` : ''}</p></div>
  <span class="mute num hide-s" style="font-size:12.5px">${rel(j.found)}</span><span class="acts"><button class="btn bare ico" data-hide="${j.id}" aria-label="Not relevant: ${j.title}" title="Not relevant">${icon('hide')}</button><button class="btn" data-save="${j.id}">Save</button></span></li>`;

const EVENT_MARK = { interview: 'Interview', followup: 'Applied', followup_done: 'Applied' };
const eventMark = e => mark(e.status || EVENT_MARK[e.kind] || 'Saved');

/** One opening: opens the saved alert if there is one, otherwise the company's page. */
const opening = (m, j) => html`<li>${j.id && m.job(j.id) ? html`<button class="linkish" data-job="${j.id}">${j.t}</button>` : html`<a href="${web(j.u)}" target="_blank" rel="noopener noreferrer">${j.t}${icon('out', 12)}</a>`}<p>${j.c}${j.l && `, ${j.l}`}, posted ${low(j.p)}</p></li>`;

/** Companies by how many openings matched the student's search, most first. Equal numbers share a place. */
export function rankCompanies(m, x) {
  const since = Date.now() / 1000 - x.days * 86400, week = Date.now() / 1000 - 7 * 86400, all = new Map(x.jobs.map(j => [j.u, j]));
  // An alert whose description couldn't be read isn't among the jobs counted for skills.
  for (const j of m.jobs) { const p = j.posted || j.found; if (p >= since && !all.has(j.url)) all.set(j.url, { id: j.id, t: j.title, c: j.company, l: j.location, u: j.url, p }); }
  const by = new Map();
  for (const j of all.values()) by.set(j.c, [...(by.get(j.c) || []), j]);
  const rows = [...by].map(([name, jobs]) => ({ name, jobs: jobs.sort((a, b) => b.p - a.p), fresh: jobs.filter(j => j.p >= week).length, sent: m.apps.filter(a => a.applied && a.company.toLowerCase() === name.toLowerCase()).length }))
    .sort((a, b) => b.jobs.length - a.jobs.length || b.fresh - a.fresh || a.name.localeCompare(b.name));
  rows.forEach((r, i) => { r.rank = i && rows[i - 1].jobs.length === r.jobs.length ? rows[i - 1].rank : i + 1; });
  return { rows, total: all.size };
}
const TOP = 10;
function openings(m, S) {
  const x = S.skills, card = body => html`<section class="card group"><header><h2>Companies by openings</h2></header>${body}</section>`;
  if (!x) return card(html`<p class="mute st pad"><span class="spin"></span>Counting openings</p>`);
  if (x.error) return card(empty('The openings couldn\'t be counted', x.error, html`<button class="btn" data-do="reload-skills">Try again</button>`));
  const { rows, total } = rankCompanies(m, x), most = rows[0]?.jobs.length, unread = m.companies.filter(c => c.state !== 'ok').length;
  if (!rows.length) return card(empty('No openings to rank yet', 'Jobs that match your search are counted here as the checks find them.'));
  return html`<section class="card group"><header><div><h2>Companies by openings</h2><p class="hint">${plural(total, 'job')} matching your search at ${plural(rows.length, 'company', 'companies')}, posted in the last ${x.days} days</p></div>${rows.length > TOP && html`<button class="btn bare" data-do="toggle-firms">${S.firms ? 'Show less' : `Show all ${rows.length}`}</button>`}</header>
    <table class="sk firms"><thead><tr><th class="num">#</th><th>Company</th><th>Openings</th><th>This week</th><th class="hide-s">Newest</th><th class="hide-s">You applied</th></tr></thead><tbody>${(S.firms ? rows : rows.slice(0, TOP)).map(r => { const open = S.firm === r.name; return html`<tr data-firm="${r.name}"><td class="num mute">${r.rank}</td><td><button class="linkish" data-firm="${r.name}" aria-expanded="${open}">${r.name}</button></td><td><div class="share"><span class="track"><i style="width:${r.jobs.length / most * 100}%"></i></span><span class="num">${r.jobs.length}</span></div></td><td class="num">${r.fresh || html`<span class="mute">0</span>`}</td><td class="mute hide-s">${day(r.jobs[0].p)}</td><td class="num hide-s">${r.sent || html`<span class="mute">0</span>`}</td></tr>
      ${open && html`<tr class="plain jobs"><td colspan="6"><ul>${r.jobs.map(j => opening(m, j))}</ul></td></tr>`}`; })}</tbody></table>
    <p class="hint pad">Some of these may have closed since.${unread > 0 && ` ${unread} of the ${m.companies.length} companies you watch can't be checked automatically right now, so their openings aren't all counted.`}</p></section>`;
}

export const pages = {
  overview(m, S) {
    const list = nextUp(m), late = list.filter(x => daysTo(x.at) < 0).length, today = list.filter(x => daysTo(x.at) === 0).length;
    const most = Math.max(1, ...LANES.map(s => m.by(s).length));
    const stats = [[m.jobs.length, 'Jobs discovered', 'alerts'], [m.by('Saved').length, 'Saved', 'applications', 'Saved'], [m.analytics.sent, 'Applications sent', 'applications'],
      [m.by('Assessment').length, 'Assessments pending', 'applications', 'Assessment'], [m.coming.length, 'Interviews scheduled', 'interviews'], [m.analytics.offers, 'Offers', 'applications', 'Offer'], [m.by('Rejected').length, 'Rejections', 'applications', 'Rejected']];
    const summary = [m.fresh.length ? `${plural(m.fresh.length, 'new job')} to look at` : 'No new jobs to look at', late && `${late} overdue`, today && `${today} due today`].filter(Boolean).join(', ');
    return html`<div class="page"><div class="head"><div><h1>Overview</h1><p>${new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })}. ${summary}.</p></div><button class="btn" data-do="add-app">${icon('plus', 14)}Add application</button></div>
    <div class="card stats">${stats.map(([n, label, page, st]) => html`<button data-go="${page}" data-st="${st || ''}"><span class="n num">${n}</span><span class="l">${label}</span></button>`)}</div>
    <div class="cols"><div class="stack">
      <section class="card"><header><h2>Next up</h2>${list.length > 5 && html`<button class="btn bare" data-do="toggle-more">${S.more ? 'Show less' : `${list.length - 5} more this week`}</button>`}</header>
        ${list.length ? html`<ul class="rows">${(S.more ? list : list.slice(0, 5)).map(x => { const d = daysTo(x.at); return html`<li><span class="when ${d < 0 ? 'late' : ''}"><b>${d < 0 ? `${plural(-d, 'day')} late` : rel(x.at)}</b>${x.at.length > 10 ? clock(x.at) : d < 0 ? day(x.at) : ''}</span>${initials(x.company || x.app.company)}<div class="tx">${x.person ? html`<button class="trunc" data-person="${x.person.id}">${x.what}</button>` : html`<button class="trunc" data-app="${x.app.id}">${x.what}</button>`}<p class="trunc">${x.company || x.app.company}, ${x.sub || x.app.title}</p></div>${x.done && d <= 0 ? html`<span class="acts"><button class="btn keep" data-done="${x.done}">Done</button></span>` : ''}</li>`; })}</ul>`
        : empty('Nothing due this week', 'Interviews, assessment deadlines and follow-ups show up here.')}</section>
      <section class="card"><header><h2>New job alerts</h2>${m.fresh.length > 0 && html`<button class="btn bare" data-go="alerts">View all ${m.fresh.length}</button>`}</header>
        ${m.fresh.length ? html`<ul class="rows">${m.fresh.slice(0, 5).map(jobRow)}</ul>` : empty('You\'re caught up', 'New matching jobs appear here after each check.')}</section></div>
    <div class="stack"><section class="card"><header><h2>Pipeline</h2><button class="btn bare" data-do="board">Open board</button></header><div class="pipe">${LANES.map(s => html`<button data-go="applications" data-st="${s}">${status(s)}<span class="track">${m.by(s).length > 0 && html`<i style="--c:var(--${s.toLowerCase()});width:${m.by(s).length / most * 100}%"></i>`}</span><span class="num">${m.by(s).length}</span></button>`)}</div></section>
      <section class="card"><header><h2>Recent activity</h2></header>${m.events.length ? html`<ul class="feed">${m.events.slice(0, 7).map(e => html`<li>${eventMark(e)}<span>${e.text}, <span class="mute">${m.app(e.app_id)?.company}</span></span><time>${rel(e.at)}</time></li>`)}</ul>` : empty('No activity yet', 'Save a job to get started.')}</section></div></div></div>`;
  },

  alerts(m, S) {
    const list = shownJobs(m, S), tabs = ['New', 'Saved', 'Applied', 'Not relevant', 'All'], unique = f => [...new Set(m.jobs.flatMap(f))].filter(Boolean).sort((a, b) => a.localeCompare(b)).map(v => [v, v]);
    let heading = '';
    return html`<div class="page full"><div class="head" style="margin-bottom:16px"><div><h1>Job alerts</h1></div><div class="keys"><span><kbd>J</kbd><kbd>K</kbd> move</span><span><kbd>S</kbd> save</span><span><kbd>X</kbd> not relevant</span><span><kbd>O</kbd> open</span></div></div>
    <div class="bar"><div class="seg" role="group" aria-label="Show">${tabs.map(t => html`<button data-tab="${t}" aria-pressed="${S.tab === t}">${t}<span class="num">${m.jobs.filter(j => inTab(m, j, t)).length}</span></button>`)}</div></div>
    <div class="bar">${search(S, 'q', 'Search title or company')}${filter(S, 'company', 'Company', unique(j => [j.company]))}${typeFilter(m, S, 'ctype', m.jobs.map(j => j.company))}${filter(S, 'place', 'Location', unique(places))}${filter(S, 'years', 'Experience', [['1', 'Up to 1 year'], ['2', 'Up to 2 years'], ['3', 'Up to 3 years'], ['5', 'Up to 5 years'], ['none', 'Not stated']])}${filter(S, 'source', 'Source', unique(j => [j.source]))}${filter(S, 'age', 'Found', [['0', 'Today'], ['2', 'Last 3 days'], ['6', 'Last 7 days'], ['29', 'Last 30 days']])}
      <select class="pick" id="f-sort" data-set="sort" aria-label="Sort" style="margin-left:auto">${options([['newest', 'Newest first'], ['oldest', 'Oldest first'], ['company', 'Company A to Z'], ...(m.jobs.some(j => j.match) ? [['match', 'Best skills match']] : [])], S.sort)}</select></div>
    ${list.length ? html`<div class="split"><div class="list">${list.slice(0, S.jobRows).map(j => { const d = rel(j.found), a = m.appOf(j), head = ['newest', 'oldest'].includes(S.sort) && d !== heading ? html`<div class="day">${heading = d}</div>` : ''; return html`${head}<button class="job" data-pick="${j.id}" ${j.id === S.job ? html`aria-current="true"` : ''}>${initials(j.company)}<span style="min-width:0"><span class="r1"><span class="trunc" style="color:var(--ink2)">${j.company}</span><time class="num">${daysTo(j.found) < -1 ? day(j.found) : clock(j.found)}</time></span><span class="ti">${j.title}</span><span class="me"><span>${j.location || 'Location not shown'}</span><span>${years(j)}</span>${m.typesOf(j.company).length > 0 && types(m.typesOf(j.company))}${j.match && j.match[0].length + j.match[1].length ? html`<span class="num">${j.match[0].length} of ${j.match[0].length + j.match[1].length} skills</span>` : ''}${a && status(a.status)}</span></span></button>`; })}${moreRows(S, 'jobRows', list.length)}</div>
      <article class="read" id="read">${reader(m, S, m.job(S.job))}</article></div>`
    : html`<div class="card">${m.jobs.length === 0 ? empty('No job alerts yet', 'Jobs that match your search appear here as soon as a check finds them.', html`<button class="btn" data-go="companies">Choose companies</button>`)
      : S.tab === 'New' && !filtered(S) ? empty('You\'re caught up', 'Every job found so far is saved or sorted. New ones appear here after each check.', html`<button class="btn" data-tab="All">Show all jobs</button>`)
      : empty('No jobs match', 'Try another tab or clear the filters.', html`<button class="btn" data-do="clear-jobs">Clear filters</button>`)}</div>`}</div>`;
  },

  applications(m, S) {
    const board = S.view === 'board', text = S.aq.toLowerCase();
    const list = m.apps.filter(a => (board || !S.st || a.status === S.st) && `${a.company} ${a.title}`.toLowerCase().includes(text));
    const by = { company: a => a.company.toLowerCase(), title: a => a.title.toLowerCase(), status: a => LANES.concat('Withdrawn').indexOf(a.status), applied: a => a.applied || '', next: a => a.next_followup || (S.dir > 0 ? '9' : ''), updated: a => a.updated }[S.key];
    list.sort((a, b) => (by(a) > by(b) ? 1 : by(a) < by(b) ? -1 : 0) * S.dir);
    const th = (key, label, cls = '') => html`<th class="${cls}" ${S.key === key ? html`aria-sort="${S.dir > 0 ? 'ascending' : 'descending'}"` : ''}><button data-sort="${key}">${label}${S.key === key && html`<span aria-hidden="true">${S.dir > 0 ? '↑' : '↓'}</span>`}</button></th>`;
    return html`<div class="page ${board ? 'full' : ''}"><div class="head" style="margin-bottom:16px"><div><h1>Applications</h1></div><button class="btn pri" data-do="add-app">${icon('plus', 14)}Add application</button></div>
    ${m.apps.length === 0 ? html`<div class="card">${empty('No applications yet', 'Save a job from your alerts, or add one you found somewhere else.', html`<button class="btn" data-go="alerts">Look at job alerts</button>`)}</div>` : html`
    <div class="bar"><div class="seg" role="group" aria-label="View"><button data-view="table" aria-pressed="${!board}">Table</button><button data-view="board" aria-pressed="${board}">Board</button></div>${search(S, 'aq', 'Search company or position')}${!board && filter(S, 'st', 'Any status', LANES.concat('Withdrawn').map(s => [s, s]))}</div>
    ${board ? html`<div class="board">${LANES.map(s => { const c = list.filter(a => a.status === s); return html`<section class="lane" data-lane="${s}" aria-label="${s}"><header>${status(s)}<span class="num">${c.length}</span></header>${c.map(a => html`<button class="tile" draggable="true" data-app="${a.id}"><span class="co">${initials(a.company)}<span class="trunc">${a.company}</span></span><strong>${a.title}</strong><small>${tileNote(m, a)}</small></button>`)}</section>`; })}</div>`
    : list.length ? html`<div class="card"><table><thead><tr>${th('company', 'Company')}${th('title', 'Position', 'hide-s')}${th('status', 'Status')}${th('applied', 'Applied', 'hide-s')}${th('next', 'Next follow-up', 'hide-s')}${th('updated', 'Updated', 'hide-s')}</tr></thead><tbody>${list.slice(0, S.appRows).map(a => html`<tr data-app="${a.id}"><td><div class="co">${initials(a.company)}<div style="min-width:0"><button class="linkish" data-app="${a.id}">${a.company}</button><small class="show-s mute" style="font-size:12.5px">${a.title}</small></div></div></td><td class="hide-s">${a.title}</td><td>${statusPick(a)}</td><td class="num hide-s">${a.applied ? day(a.applied) : html`<span class="mute">Not yet</span>`}</td><td class="num hide-s">${a.next_followup ? daysTo(a.next_followup) < 0 ? html`<span class="late">${day(a.next_followup)}, overdue</span>` : rel(a.next_followup) : html`<span class="mute">None</span>`}</td><td class="num mute hide-s">${rel(a.updated)}</td></tr>`)}</tbody></table>${moreRows(S, 'appRows', list.length)}</div>`
    : html`<div class="card">${empty('No applications match', 'Clear the search or pick another status.', html`<button class="btn" data-do="clear-apps">Clear</button>`)}</div>`}`}</div>`;
  },

  interviews(m) {
    const row = i => { const a = m.app(i.app_id), past = m.past.includes(i); return html`<li><span class="when" style="width:88px"><b>${rel(i.starts)}</b>${clock(i.starts)}, ${i.minutes} min</span>${initials(a.company)}<div class="tx"><button class="trunc" data-interview="${i.id}">${interviewName(i)}</button><p class="trunc">${a.company}, ${a.title}. ${i.kind}, ${i.mode.toLowerCase()}${i.interviewer ? `, with ${i.interviewer}` : ''}</p></div>
      ${past ? i.outcome ? html`<span class="mute">${i.outcome}</span>` : html`<span class="acts"><button class="btn keep" data-interview="${i.id}">Add outcome</button></span>` : i.link ? html`<span class="acts"><a class="btn keep" href="${web(i.link)}" target="_blank" rel="noopener noreferrer">Join${icon('out', 13)}</a></span>` : ''}</li>`; };
    const block = (title, list, none) => html`<section class="group"><h2>${title}<span class="num">${list.length}</span></h2><div class="card">${list.length ? html`<ul class="rows">${list.map(row)}</ul>` : none}</div></section>`;
    const add = html`<button class="btn pri" data-do="add-interview">${icon('plus', 14)}Schedule interview</button>`;
    return html`<div class="page"><div class="head"><div><h1>Interviews</h1></div>${m.apps.length > 0 && add}</div>
      ${m.apps.length === 0 ? html`<div class="card">${empty('No applications yet', 'Interviews belong to an application, so add that first.', html`<button class="btn" data-do="add-app">Add application</button>`)}</div>`
      : html`${block('Coming up', m.coming, empty('Nothing scheduled', 'Add an interview as soon as you get a date. It also shows on your calendar.'))}${m.past.length > 0 && block('Past', m.past)}`}</div>`;
  },

  calendar(m, S) {
    const first = toDate(S.month + '-01'), start = new Date(first); start.setDate(1 - (first.getDay() + 6) % 7);
    const items = [
      ...m.interviews.map(i => ({ at: i.starts, app: i.app_id, text: interviewName(i), mark: 'Interview', off: i.outcome === 'Cancelled' })),
      ...m.apps.filter(a => a.deadline).map(a => ({ at: a.deadline, app: a.id, text: 'Assessment due', mark: 'Assessment', off: a.status !== 'Assessment' })),
      ...m.followups.filter(f => f.done || m.open.includes(f)).map(f => ({ at: f.due, app: f.app_id, text: 'Follow up', mark: 'Applied', off: !!f.done })),
    ].sort((a, b) => a.at < b.at ? -1 : 1);
    const on = d => items.filter(x => x.at.slice(0, 10) === d), today = iso(new Date());
    const event = x => html`<button class="ev ${x.off ? 'off' : ''}" data-app="${x.app}" title="${x.text}, ${m.app(x.app).company}">${mark(x.mark, 12)}<span class="trunc">${x.at.length > 10 ? clock(x.at) + ' ' : ''}${m.app(x.app).company}<span class="sr">, ${x.text}</span></span></button>`;
    const weeks = Math.ceil(((first.getDay() + 6) % 7 + new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()) / 7);
    const days = Array.from({ length: weeks * 7 }, (_, i) => { const d = new Date(start); d.setDate(d.getDate() + i); return d; }), listed = items.filter(x => x.at.startsWith(S.month));
    return html`<div class="page"><div class="head calh"><div><h1>${first.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })}</h1></div><div class="acts"><button class="btn" data-month="0">Today</button><button class="btn ico" data-month="-1" aria-label="Previous month">${icon('left')}</button><button class="btn ico" data-month="1" aria-label="Next month">${icon('right')}</button></div></div>
      <div class="card cal">${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(d => html`<div class="dow">${d}</div>`)}${days.map(d => { const k = iso(d), list = on(k); return html`<div class="cell ${d.getMonth() !== first.getMonth() ? 'out' : ''} ${k === today ? 'now' : ''}"><span class="dn num">${d.getDate()}</span>${list.slice(0, 4).map(event)}${list.length > 4 && html`<span class="hint">${list.length - 4} more</span>`}</div>`; })}</div>
      <div class="agenda card">${listed.length ? html`<ul class="rows">${listed.map(x => html`<li><span class="when"><b>${day(x.at)}</b>${x.at.length > 10 && clock(x.at)}</span>${mark(x.mark)}<div class="tx"><button class="trunc" data-app="${x.app}">${x.text}</button><p class="trunc">${m.app(x.app).company}</p></div></li>`)}</ul>` : empty('Nothing this month', 'Interviews, deadlines and follow-ups show up here.')}</div>
      <p class="hint" style="margin-top:12px;display:flex;gap:16px;flex-wrap:wrap"><span class="st">${mark('Interview')}Interview</span><span class="st">${mark('Assessment')}Assessment deadline</span><span class="st">${mark('Applied')}Follow-up</span></p></div>`;
  },

  followups(m) {
    const late = m.open.filter(f => daysTo(f.due) < 0), today = m.open.filter(f => daysTo(f.due) === 0), later = m.open.filter(f => daysTo(f.due) > 0), done = m.followups.filter(f => f.done).sort((a, b) => b.done - a.done);
    const row = f => { const a = m.app(f.app_id), d = daysTo(f.due); return html`<li><span class="when ${d < 0 && !f.done ? 'late' : ''}"><b>${f.done ? day(f.done) : d < 0 ? `${plural(-d, 'day')} late` : rel(f.due)}</b>${!f.done && d < 0 && day(f.due)}</span>${initials(a.company)}<div class="tx"><button class="trunc" data-app="${a.id}">${a.company}</button><p class="trunc">${f.note || `${a.title}, ${a.status.toLowerCase()}`}</p></div><span class="acts">${f.done ? '' : html`<button class="btn bare" data-followup="${f.id}">Edit</button><button class="btn keep" data-done="${f.id}">Done</button>`}</span></li>`; };
    const block = (title, list) => list.length > 0 && html`<section class="group"><h2>${title}<span class="num">${list.length}</span></h2><div class="card"><ul class="rows">${list.map(row)}</ul></div></section>`;
    return html`<div class="page"><div class="head"><div><h1>Follow-ups</h1><p>${m.settings.follow_up_days ? `One is set ${plural(m.settings.follow_up_days, 'day')} after you apply.` : 'You set these yourself.'} <a href="#settings">Change</a></p></div>${m.apps.length > 0 && html`<button class="btn pri" data-do="add-followup">${icon('plus', 14)}Add follow-up</button>`}</div>
      ${m.open.length === 0 && html`<div class="card group">${empty('No follow-ups waiting', m.apps.length ? 'Add one to any application you want to chase.' : 'Follow-ups belong to an application. Save or add one first.')}</div>`}
      ${block('Overdue', late)}${block('Today', today)}${block('Coming up', later)}${block('Done', done.slice(0, 50))}</div>`;
  },

  analytics(m, S) {
    const x = m.analytics;
    if (!x.sent) return html`<div class="page"><div class="head"><div><h1>Analytics</h1></div></div><div class="card">${empty('Nothing to measure yet', `${plural(m.jobs.length, 'job')} found so far. Once you mark applications as applied, you'll see how they're doing here.`, html`<button class="btn" data-go="alerts">Look at job alerts</button>`)}</div><div style="margin-top:var(--s5)">${openings(m, S)}</div></div>`;
    const rate = (n, of, label, sub) => html`<div><small>${label}</small>${of >= ENOUGH ? html`<b class="num">${Math.round(n / of * 100)}%</b>` : html`<b class="thin">Too early to say</b>`}<small>${sub}${of < ENOUGH && `. Shown as a rate from ${ENOUGH}`}</small></div>`;
    const top = Math.max(1, ...x.weeks.map(w => w.sent));
    const bars = (rows, of = Math.max(1, ...rows.map(r => r[1]))) => html`<div class="hb">${rows.map(([label, n]) => html`<span title="${typeof label === 'string' ? label : ''}">${label}</span><span class="track">${n > 0 && html`<i style="width:${n / of * 100}%"></i>`}</span><span class="num">${n}</span>`)}</div>`;
    const others = x.companies.slice(8).reduce((t, c) => t + c[1], 0);
    return html`<div class="page"><div class="head"><div><h1>Analytics</h1><p>${plural(m.jobs.length, 'job')} discovered, ${m.apps.length} in your tracker, ${plural(x.sent, 'application')} sent.</p></div></div>
      <div class="card rates">${rate(x.replied, x.sent, 'Response rate', `${x.replied} of ${x.sent} replied`)}${rate(x.interviews, x.sent, 'Applied to interview', `${x.interviews} of ${x.sent}`)}${rate(x.offers, x.interviews, 'Interview to offer', `${x.offers} of ${x.interviews}`)}${rate(x.rejected, x.sent, 'Rejection rate', `${x.rejected} of ${x.sent}`)}
        <div><small>Time to hear back</small>${x.reply_count ? html`<b class="num">${plural(Math.round(x.reply_days), 'day')}</b><small>Middle value of ${plural(x.reply_count, 'reply', 'replies')}</small>` : html`<b class="thin">No replies yet</b><small>Counted from the day you applied</small>`}</div></div>
      ${openings(m, S)}
      <div class="two-up"><section class="card wide"><header><h2>Applications sent each week</h2></header><div class="pad"><div class="bars">${x.weeks.map(w => html`<div title="Week of ${day(w.start)}: ${w.sent} sent"><span class="num">${w.sent || ''}</span><i style="height:${w.sent / top * 84}%"></i></div>`)}</div><div class="xl num">${x.weeks.map((w, i) => html`<span class="${i % 2 ? 'hide-s' : ''}">${day(w.start)}</span>`)}</div></div></section>
      <section class="card"><header><h2>How far applications got</h2></header><div class="pad">${bars([['Sent', x.sent], ['Replied', x.replied], ['Interview', x.interviews], ['Offer', x.offers]])}</div></section>
      <section class="card"><header><h2>Where they stand now</h2></header><div class="pad">${bars(LANES.slice(1).concat('Withdrawn').map(s => [status(s), m.by(s).length]))}</div></section>
      <section class="card wide"><header><h2>Applications by company</h2></header><div class="pad">${bars([...x.companies.slice(0, 8), ...(others ? [['Other companies', others]] : [])])}</div></section></div></div>`;
  },

  referrals(m, S) {
    const text = S.rq.trim().toLowerCase(), list = m.contacts.filter(p => `${p.name} ${p.company} ${p.role} ${p.city}`.toLowerCase().includes(text) && (!S.rc || p.company === S.rc));
    const now = list.filter(p => p.due && daysTo(p.due) <= 0).sort((a, b) => a.due < b.due ? -1 : 1), rest = list.filter(p => !now.includes(p));
    const row = p => { const job = p.job_id && m.job(p.job_id), late = p.due && daysTo(p.due) < 0; return html`<li>${initials(p.company)}<div class="tx"><button class="trunc" data-person="${p.id}">${p.name}</button><p class="trunc">${[p.role, p.company, p.city].filter(Boolean).join(', ')}${job && `. For ${job.title}`}</p>
      <p class="trunc">${p.stage === 'To connect' ? `Added ${low(p.added)}` : `${p.stage} ${low(p.moved)}`}${p.due && html`, <span class="${late ? 'late' : ''}">${late ? `follow-up was due ${day(p.due)}` : `follow up ${low(p.due)}`}</span>`}</p></div>
      <span class="acts">${p.profile && html`<a class="btn bare keep" href="${web(p.profile)}" target="_blank" rel="noopener noreferrer" data-profile="${p.id}" aria-label="Open ${p.name}'s profile">Profile${icon('out', 13)}</a>`}${NEXT[p.stage] && html`<button class="btn keep" data-step="${p.id}" data-to="${NEXT[p.stage][0]}">${NEXT[p.stage][1]}</button>`}</span></li>`; };
    const block = (title, l) => l.length > 0 && html`<section class="group"><h2>${title}<span class="num">${l.length}</span></h2><div class="card"><ul class="rows ppl">${l.map(row)}</ul></div></section>`, at = (...s) => rest.filter(p => s.includes(p.stage));
    const companies = [...new Set(m.contacts.map(p => p.company))].sort((a, b) => a.localeCompare(b)).map(c => [c, c]);
    return html`<div class="page"><div class="head"><div><h1>Referrals</h1><p>People to connect with and ask. You send every message yourself, on LinkedIn.</p></div><button class="btn pri" data-do="add-person">${icon('plus', 14)}Add person</button></div>
      ${m.contacts.length === 0 ? html`<div class="card">${empty('Nobody on your list yet', 'Open a job and use its LinkedIn searches to find people there. Then save the ones you want to connect with.', html`<button class="btn" data-go="alerts">Look at job alerts</button>`)}</div>` : html`
      <div class="bar">${search(S, 'rq', 'Search people')}${companies.length > 1 && filter(S, 'rc', 'Company', companies)}</div>
      ${block('Follow up now', now)}${block('Ready to ask', at('Connected'))}${block('To connect', at('To connect'))}${block('Waiting for them to accept', at('Request sent'))}${block('Asked for a referral', at('Asked'))}${block('Finished', at('Referred', 'No luck'))}
      ${!list.length && html`<div class="card">${empty('Nobody matches', 'Clear the search or pick another company.', html`<button class="btn" data-do="clear-people">Clear</button>`)}</div>`}`}</div>`;
  },

  skills(m, S) {
    const x = S.skills, head = text => html`<div class="head"><div><h1>Skills</h1>${text && html`<p>${text}</p>`}</div></div>`;
    if (!x) return html`<div class="page">${head()}<p class="mute st"><span class="spin"></span>Counting the skills in your jobs</p></div>`;
    if (x.error) return html`<div class="page">${head()}<div class="card">${empty('Your skills couldn\'t be loaded', x.error, html`<button class="btn" data-do="reload-skills">Try again</button>`)}</div></div>`;
    if (!x.jobs.length) return html`<div class="page">${head()}<div class="card">${empty('No skills to rank yet', 'They\'re counted from jobs that match your search. The next check adds them.')}</div></div>`;
    const companies = l => [...new Set(l.map(i => x.jobs[i].c))], total = x.jobs.filter(j => !S.sco || j.c === S.sco).length;
    let rows = x.skills.map(s => ({ ...s, j: S.sco ? s.j.filter(i => x.jobs[i].c === S.sco) : s.j })).filter(s => s.j.length);
    if (S.sco) rows = rows.sort((a, b) => b.j.length - a.j.length || a.r - b.r).map((s, i) => ({ ...s, r: i + 1 }));
    rows = rows.filter(s => (!S.sg || s.g === S.sg) && s.n.toLowerCase().includes(S.sq.trim().toLowerCase()));
    const tabs = [['', 'All', () => true], ['have', 'You have', s => s.have === true], ['missing', 'Missing', s => s.have === false]], list = rows.filter(tabs.find(t => t[0] === S.sk)[2]);
    const top = x.skills.filter(s => s.have !== null).slice(0, 20), trend = x.before && !S.sco, cols = 5 + !!trend + x.background;
    const moved = s => {
      if (s.o === null) return 'New';
      const n = Math.abs(s.o - s.r), way = s.o > s.r ? 'up' : s.o < s.r ? 'down' : 'same', words = n ? `${way === 'up' ? 'Up' : 'Down'} ${plural(n, 'place')}` : 'No change';
      return html`<span class="mv ${way}" title="${words}">${icon(way, 14)}${n > 0 && html`<span aria-hidden="true">${n}</span>`}<span class="sr">${words}</span></span>`;
    };
    const big = companies(x.jobs.map((_, i) => i)).map(c => [c, x.jobs.filter(j => j.c === c).length]).sort((a, b) => b[1] - a[1]);
    const what = n => ({ first: 'is now number 1', top: `moved into the top ${x.top}, at number ${n.rank}`, new: `is new, at number ${n.rank}` })[n.kind];
    return html`<div class="page">${head(`What ${plural(x.jobs.length, 'matching job')} at ${plural(big.length, 'company', 'companies')} ask for, from the last ${x.days} days.${x.background && top.length ? ` You have ${top.filter(s => s.have).length} of the top ${top.length} technical skills.` : ''}`)}
      ${x.news.length > 0 && html`<section class="card group"><header><h2>New this week</h2>${x.news.length > 4 && html`<button class="btn bare" data-do="toggle-news">${S.news ? 'Show less' : `${x.news.length - 4} more`}</button>`}</header><ul class="feed">${(S.news ? x.news : x.news.slice(0, 4)).map(n => html`<li><span><b>${n.skill}</b> ${what(n)}${n.was ? ` (was ${n.was})` : ''}, <span class="mute">${plural(n.jobs, 'job')}</span></span><time>${day(n.day)}</time></li>`)}</ul></section>`}
      <div class="bar">${x.background && html`<div class="seg" role="group" aria-label="Show">${tabs.map(([k, label, f]) => html`<button data-sktab="${k}" aria-pressed="${S.sk === k}">${label}<span class="num">${rows.filter(f).length}</span></button>`)}</div>`}${search(S, 'sq', 'Search skills')}${filter(S, 'sg', 'Type', [...new Set(x.skills.map(s => s.g))].sort().map(g => [g, g]))}${filter(S, 'sco', 'Company', big.map(([c, n]) => [c, `${c} (${n})`]).sort((a, b) => a[0].localeCompare(b[0])))}</div>
      <div class="card">${list.length ? html`<table class="sk"><thead><tr><th class="num">#</th><th>Skill</th><th class="hide-s">Type</th><th>Jobs asking for it</th><th class="hide-s">Companies</th>${trend && html`<th class="hide-s">Since ${x.before}</th>`}${x.background && html`<th>You</th>`}</tr></thead><tbody>${list.map(s => { const open = S.skill === s.n, pct = Math.round(s.j.length / total * 100); return html`<tr data-skill="${s.n}"><td class="num mute">${s.r}</td><td><button class="linkish" data-skill="${s.n}" aria-expanded="${open}">${s.n}</button></td><td class="mute hide-s">${s.g}</td><td><div class="share"><span class="track"><i style="width:${pct}%"></i></span><span class="num">${pct}% <span class="mute hide-s">${plural(s.j.length, 'job')}</span></span></div></td><td class="num hide-s">${companies(s.j).length}</td>${trend && html`<td class="num hide-s">${moved(s)}</td>`}${x.background && html`<td>${s.have === null ? '' : s.have ? html`<span class="st">${icon('ok', 13)}Have</span>` : html`<span class="mute">Missing</span>`}</td>`}</tr>
        ${open && html`<tr class="plain jobs"><td colspan="${cols}"><ul>${s.j.map(i => opening(m, x.jobs[i]))}</ul></td></tr>`}`; })}</tbody></table>`
      : empty('No skills match', S.sk === 'missing' && !S.sq && !S.sg && !S.sco ? 'Your background covers every technical skill these jobs name.' : 'Clear the search or the filters.', html`<button class="btn" data-do="clear-skills">Show all skills</button>`)}</div>
      <p class="hint" style="margin-top:12px">${S.sco ? `Ranked by how many ${S.sco} jobs name each skill.` : html`Ranked by how many jobs and how many companies name each skill, counted equally.${big[0][1] / x.jobs.length > .4 && ` ${big[0][0]} posted ${big[0][1]} of these ${x.jobs.length} jobs, so it weighs heavily here.`}`} ${x.background ? 'Practices such as testing and code reviews aren\'t compared with your background. "Missing" means it isn\'t in the background you saved for resumes.' : 'Save your background with "python3 job_alert.py resume setup" to see which ones you have.'}</p></div>`;
  },

  companies(m, S) {
    const list = m.companies.filter(c => c.name.toLowerCase().includes(S.cq.trim().toLowerCase()) && ofType(m, c.name, S.ct)).sort((a, b) => a.name.localeCompare(b.name)), count = (l, n) => l.filter(x => x.company === n).length;
    return html`<div class="page"><div class="head"><div><h1>Companies</h1><p>${plural(m.companies.length, 'company', 'companies')} checked every ${m.check_minutes} minutes.</p></div><button class="btn pri" data-do="add-company">${icon('plus', 14)}Add company</button></div>
      <div class="bar">${search(S, 'cq', 'Search companies')}${typeFilter(m, S, 'ct', m.companies.map(c => c.name))}${list.length < m.companies.length ? html`<span class="mute num" style="align-self:center">${list.length} of ${m.companies.length}</span>` : ''}</div>
      <div class="card">${list.length ? html`<table class="cos"><thead><tr><th>Company</th><th>Type</th><th class="hide-s">Job site</th><th class="hide-s">Checks</th><th class="hide-s">Jobs found</th><th class="hide-s">Applications</th><th><span class="sr">Actions</span></th></tr></thead><tbody>${list.map(c => html`<tr class="plain"><td><div class="co">${initials(c.name)}${c.url ? html`<a href="${web(c.url)}" target="_blank" rel="noopener noreferrer" style="color:inherit;font-weight:550">${c.name}</a>` : html`<b style="font-weight:550">${c.name}</b>`}</div></td><td>${m.typesOf(c.name).length ? types(m.typesOf(c.name)) : html`<span class="mute">Not set</span>`}</td><td class="hide-s mute">${c.source || 'Not readable'}</td><td class="hide-s">${{ ok: 'Working', stale: html`<span class="late" title="The careers site is refusing automatic checks. Use its own job alerts.">Not read for a day</span>`, links: html`<span class="mute">Links only</span>` }[c.state]}</td><td class="num hide-s">${count(m.jobs, c.name) || html`<span class="mute">0</span>`}</td><td class="num hide-s">${count(m.apps, c.name) || html`<span class="mute">0</span>`}</td><td style="text-align:right"><button class="btn bare" data-unwatch="${c.name}" aria-label="Stop watching ${c.name}">Stop watching</button></td></tr>`)}</tbody></table>`
      : m.companies.length ? empty('No companies match', S.ct ? 'Clear the search or pick another type.' : 'Check the spelling, or add it.', S.ct ? html`<button class="btn" data-do="clear-companies">Clear</button>` : html`<button class="btn" data-do="add-company">Add company</button>`) : empty('You\'re not watching any companies', 'Add the ones you\'d like to work at.')}</div></div>`;
  },

  settings(m) {
    const p = m.profile;
    return html`<div class="page" style="max-width:900px"><div class="head"><div><h1>Settings</h1></div></div>
      <section class="set"><div><h2>Job search</h2><p>Used from the next check. Jobs already found stay.</p></div><form id="profile"><label>Roles or keywords<input class="field" name="roles" id="p-roles" value="${p.roles}" required></label><label>Experience<select class="pick" name="level" id="p-level">${options(m.levels, p.level)}</select></label><label>Cities<input class="field" name="locations" id="p-loc" value="${p.locations}"><span class="hint">"india" means anywhere in India. "anywhere" turns this off.</span></label><label>College<input class="field" name="college" id="p-col" value="${p.college}"><span class="hint">Used only for LinkedIn alumni searches.</span></label><label class="chk"><input type="checkbox" name="desktop" id="p-desk" ${p.desktop ? html`checked` : ''}>Show a desktop alert for new jobs</label><p class="err" role="alert"></p><button class="btn pri">Save changes</button></form></section>
      <section class="set"><div><h2>Follow-ups</h2></div><div class="fs"><label>After I mark a job as applied<select class="pick" id="p-fu" data-setting="follow_up_days">${options([[0, 'Don\'t set a follow-up'], ...[...new Set([3, 5, 7, 10, 14, m.settings.follow_up_days])].filter(Boolean).sort((a, b) => a - b).map(n => [n, `Set one for ${plural(n, 'day')} later`])], m.settings.follow_up_days)}</select></label></div></section>
      <section class="set"><div><h2>Appearance</h2></div><div class="fs"><label>Theme<select class="pick" id="p-th" data-setting="theme">${options([['auto', 'Match this computer'], ['light', 'Light'], ['dark', 'Dark']], m.settings.theme)}</select></label></div></section>
      <section class="set"><div><h2>Your data</h2><p>Everything stays on this computer.</p></div><div class="fs"><p>Saved in <code>${m.folder}</code>, with a daily backup beside it.</p><a class="btn" href="api/applications.csv" download>Download applications (CSV)</a></div></section></div>`;
  },
};

const tileNote = (m, a) => {
  const i = m.coming.find(i => i.app_id === a.id);
  return a.status === 'Interview' && i ? `${interviewName(i)}, ${low(i.starts)} ${clock(i.starts)}` : a.status === 'Assessment' && a.deadline ? daysTo(a.deadline) < 0 ? html`<span class="late">Was due ${day(a.deadline)}</span>` : `Due ${low(a.deadline)}`
    : a.next_followup ? daysTo(a.next_followup) < 0 ? html`<span class="late">Follow-up overdue</span>` : `Follow up ${low(a.next_followup)}` : a.applied ? `Applied ${day(a.applied)}` : `Saved ${low(a.saved)}`;
};
const places = j => (j.location || '').split(/\s*[|;]\s*/);
const filtered = S => S.q || S.company || S.ctype || S.place || S.years || S.source || S.age;
const inTab = (m, j, t) => { const a = m.appOf(j); return t === 'All' || (t === 'Not relevant' ? !!j.hidden && !a : t === 'New' ? !j.hidden && !a : t === 'Saved' ? a?.status === 'Saved' : !!a?.applied); };
export function shownJobs(m, S) {
  const q = S.q.toLowerCase(), match = j => j.match && j.match[0].length + j.match[1].length ? j.match[0].length / (j.match[0].length + j.match[1].length) : -1;
  return m.jobs.filter(j => inTab(m, j, S.tab) && `${j.company} ${j.title}`.toLowerCase().includes(q) && (!S.company || j.company === S.company) && ofType(m, j.company, S.ctype) && (!S.place || places(j).includes(S.place))
    && (!S.years || (S.years === 'none' ? j.min_years === null : j.min_years !== null && j.min_years <= +S.years)) && (!S.source || j.source === S.source) && (!S.age || -daysTo(j.found) <= +S.age))
    .sort({ newest: (a, b) => b.found - a.found, oldest: (a, b) => a.found - b.found, company: (a, b) => a.company.localeCompare(b.company) || b.found - a.found, match: (a, b) => match(b) - match(a) || b.found - a.found }[S.sort]);
}

function resumeButtons(m, j) {
  const r = j.resume;
  if (r?.status === 'ready') return html``;   // it has its own section, see resumeFiles
  if (r?.status === 'working') return html`<button class="btn" disabled><span class="spin"></span>Writing your resume</button>`;
  return m.resumes_on && !!j.has_description && html`<button class="btn" data-resume="${j.id}" title="Takes a minute or two and uses your OpenRouter credit">${icon('doc', 14)}${r ? 'Try the resume again' : 'Generate resume'}</button>`;
}

const resumeFailed = j => j.resume?.status === 'failed' && html`<p class="err" style="margin:-12px 0 18px">No resume yet: ${j.resume.error}.</p>`;
const resumeFiles = (m, j) => j.resume?.status === 'ready' && html`<section class="sec"><h2>Your resume</h2><div class="files"><a class="btn" href="file/${j.id}.pdf" target="_blank">${icon('doc', 14)}Open PDF</a>${j.resume.docx && html`<a class="btn" href="file/${j.id}.docx">Edit in Word</a>`}${m.resumes_on && !!j.has_description && html`<button class="btn" data-rewrite="${j.id}">Regenerate</button>`}<button class="btn bare" data-unresume="${j.id}">Delete</button></div>
  <p class="mute">Written ${day(iso(new Date(j.resume.made * 1000)))}, ${clock(j.resume.made)}.</p>${j.resume.error && html`<p class="err">A new one couldn't be written: ${j.resume.error}. This one is unchanged.</p>`}${j.resume.notes?.length > 0 && html`<p>Check before you send it:</p><ul class="checks">${j.resume.notes.map(n => html`<li>${n}</li>`)}</ul>`}</section>`;

/** What usually comes after each stage, and the button that says it happened. */
export const NEXT = { 'To connect': ['Request sent', 'Mark as sent'], 'Request sent': ['Connected', 'They accepted'], Connected: ['Asked', 'I\'ve asked'], Asked: ['Referred', 'They referred me'] };

/** People at this company: the ones already saved, and searches to find more. */
const referrals = (m, company, links, job) => html`<section class="sec"><div class="sech"><h2>Referrals at ${company}</h2><button class="btn bare" data-do="add-person" data-company="${company}" data-about="${job || ''}">${icon('plus', 13)}Add person</button></div>
  ${m.peopleAt(company).length > 0 && html`<ul class="mini" style="margin-bottom:12px">${m.peopleAt(company).map(p => html`<li><div><button class="linkish" data-person="${p.id}">${p.name}</button><p>${[p.stage, p.role, p.city].filter(Boolean).join(', ')}</p></div>${p.profile && html`<a class="btn" href="${web(p.profile)}" target="_blank" rel="noopener noreferrer" data-profile="${p.id}" aria-label="Open ${p.name}'s profile">Profile${icon('out', 13)}</a>`}</li>`)}</ul>`}
  ${links?.length > 0 && html`<p class="hint" style="margin-bottom:6px">Find people on LinkedIn, then save the ones you want to ask.</p><div class="files">${links.map(([label, url]) => html`<a class="btn" href="${web(url)}" target="_blank" rel="noopener noreferrer">${label}</a>`)}</div>`}</section>`;

/** One job in full. S.details holds the long parts once they've loaded. */
export function reader(m, S, j) {
  if (!j) return html``;
  const a = m.appOf(j), more = S.details.get(j.id), [have, miss] = j.match || [[], []], open = !a || a.status === 'Saved';
  return html`<div class="hd">${initials(j.company, true)}<div style="min-width:0"><h1 style="display:block">${j.title}</h1><p style="color:var(--ink2);margin-top:2px">${j.company}</p></div></div>
    <div class="acts"><a class="btn ${open ? 'pri' : ''}" href="${web(j.url)}" target="_blank" rel="noopener noreferrer" data-apply="${j.id}">${open ? 'Apply' : 'Job page'}${icon('out', 13)}</a>${a ? statusPick(a, true) : html`<button class="btn" data-save="${j.id}">${icon('save', 14)}Save</button>`}${resumeButtons(m, j)}${a ? html`<button class="btn bare" data-app="${a.id}">Open in tracker</button>` : html`<button class="btn bare" data-hide="${j.id}">${j.hidden ? 'Show again' : html`${icon('hide', 14)}Not relevant`}</button>`}</div>
    ${resumeFailed(j)}
    ${resumeFiles(m, j)}
    <dl class="facts"><div><dt>Location</dt><dd>${j.location || 'Not shown'}</dd></div><div><dt>Experience</dt><dd>${j.min_years === null ? 'Not stated' : years(j)}</dd></div><div><dt>Found</dt><dd>${rel(j.found)}, ${clock(j.found)}</dd></div><div><dt>Source</dt><dd>${j.source || 'Careers site'}</dd></div><div><dt>Company type</dt><dd>${m.typesOf(j.company).length ? types(m.typesOf(j.company)) : 'Not set'}</dd></div></dl>
    ${have.length + miss.length > 0 && html`<section class="sec"><h2>You have ${have.length} of the ${have.length + miss.length} skills it names</h2><ul class="skills">${have.map(s => html`<li>${icon('ok', 12)}${s}</li>`)}${miss.map(s => html`<li class="no">${s}<span class="sr"> (not in your background)</span></li>`)}</ul></section>`}
    ${!more ? html`<p class="sec mute st"><span class="spin"></span>Loading the description</p>` : more.error ? html`<p class="sec err">${more.error} <button class="btn" data-pick="${j.id}">Try again</button></p>` : html`
    ${referrals(m, j.company, more.people, j.id)}
    <section class="sec"><h2>Your notes</h2><textarea id="n-${j.id}" data-note="${j.id}" aria-label="Your notes" placeholder="Why it fits, who to ask, anything to remember">${more.notes}</textarea></section>
    <section class="sec"><h2>Job description</h2>${more.description ? html`<div class="prose">${more.description}</div>` : html`<p class="mute">It wasn't saved for this job. Open the job page to read it.</p>`}</section>`}`;
}

/** Everything about one application. x is the full record. */
export function application(m, x) {
  const a = m.app(x.id), job = x.job_id && m.job(x.job_id), meets = m.interviews.filter(i => i.app_id === x.id), chase = m.followups.filter(f => f.app_id === x.id);
  const field = (label, key, hint, type = 'text') => html`<dt>${label}</dt><dd><input id="e-${key}" type="${type}" data-edit="${key}" value="${x[key] || ''}" placeholder="${hint}" aria-label="${label}"></dd>`;
  return html`<div class="dh">${initials(x.company, true)}<div><h2>${x.title}</h2><p class="mute">${x.company}${x.location && `, ${x.location}`}</p></div><button class="btn bare ico" data-do="close" aria-label="Close">${icon('x')}</button></div>
  <div class="db"><div class="acts" style="flex-wrap:wrap">${statusPick(a, true)}${x.url && html`<a class="btn" href="${web(x.url)}" target="_blank" rel="noopener noreferrer" ${a.status === 'Saved' && job ? html`data-apply="${job.id}"` : ''}>${a.status === 'Saved' ? 'Apply' : 'Job page'}${icon('out', 13)}</a>`}${job && resumeButtons(m, job)}</div>
  ${job && resumeFailed(job)}${job && resumeFiles(m, job)}
  <section class="sec"><div class="sech"><h2>Interviews</h2><button class="btn bare" data-do="add-interview" data-for="${x.id}">${icon('plus', 13)}Schedule</button></div>${meets.length ? html`<ul class="mini">${meets.map(i => html`<li>${mark('Interview', 16)}<div><button class="linkish" data-interview="${i.id}">${interviewName(i)}</button><p>${rel(i.starts)}, ${clock(i.starts)}, ${i.minutes} min, ${i.mode.toLowerCase()}${i.outcome && `. ${i.outcome}`}</p></div>${i.link && html`<a class="btn" href="${web(i.link)}" target="_blank" rel="noopener noreferrer">Join</a>`}</li>`)}</ul>` : html`<p class="mute">None yet.</p>`}</section>
  <section class="sec"><div class="sech"><h2>Follow-ups</h2><button class="btn bare" data-do="add-followup" data-for="${x.id}">${icon('plus', 13)}Add</button></div>${chase.length ? html`<ul class="mini">${chase.map(f => html`<li><div><button class="linkish" data-followup="${f.id}">${f.done ? `Done ${low(f.done)}` : html`<span class="${daysTo(f.due) < 0 ? 'late' : ''}">${rel(f.due)}</span>`}</button>${f.note && html`<p>${f.note}</p>`}</div>${!f.done && html`<button class="btn" data-done="${f.id}">Done</button>`}</li>`)}</ul>` : html`<p class="mute">None yet.</p>`}</section>
  ${referrals(m, x.company, x.people, x.job_id)}
  <section class="sec"><h2>Notes</h2><textarea id="e-notes" data-edit="notes" aria-label="Notes" placeholder="Anything worth remembering before you talk to them">${x.notes}</textarea></section>
  <section class="sec"><h2>Details</h2><dl class="kv">${field('Company', 'company', 'Required')}${field('Position', 'title', 'Required')}${x.applied ? field('Applied on', 'applied', '', 'date') : ''}${field('Assessment due', 'deadline', '', 'datetime-local')}${field('Resume used', 'resume', 'File name or version')}${field('Salary', 'salary', 'Add range')}${field('Employment', 'employment', 'Full-time, contract...')}${field('Experience', 'experience', 'Add')}${field('Location', 'location', 'Add')}${field('Job link', 'url', 'https://')}${field('Company site', 'website', 'https://')}</dl></section>
  <section class="sec"><h2>People</h2><dl class="kv">${field('Recruiter', 'recruiter', 'Add name')}${field('Email', 'recruiter_email', 'Add email')}${field('LinkedIn', 'recruiter_linkedin', 'https://')}${field('Referral', 'referral', 'Who can refer you?')}</dl></section>
  ${x.description && html`<section class="sec"><details><summary>Job description</summary><div class="prose">${x.description}</div></details></section>`}
  <section class="sec"><h2>History</h2><ul class="tl" id="history">${history(x)}</ul></section>
  <section class="sec"><button class="btn warn" data-remove="${x.id}">Remove from tracker</button></section></div>`;
}
export const history = x => html`${x.events.map(e => html`<li>${eventMark(e)}<span>${e.text}</span><time>${day(e.at)}</time></li>`)}${x.found && html`<li>${mark('Saved')}<span>Found by Job Alert${x.source && ` on ${x.source}`}</span><time>${day(x.found)}</time></li>`}`;
export { interviewName, STEP };
