// Opens the six published pages in jsdom and uses them the way a person would.
// Run by verify.py, which builds the site; the numbers are its hand sums.
//
//   node verify_pages.mjs <site directory> <directory holding node_modules> <answers.json> [page...]
//
// With page names after the answers it runs only those pages.
// Offline: React, ReactDOM and Babel come from node_modules at the versions the
// page names, Plotly is a stand-in that records its calls, and any other
// address fails the run. jsdom has no layout engine, so nothing here sees CSS.
// The last line is "pages done" only if the run got there.
import { createRequire } from 'node:module';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

process.exitCode = 1;
const [SITE, DEPS, ANSWERS] = process.argv.slice(2, 5).map((p) => resolve(p));
const ONLY = process.argv.slice(5), wanted = (page) => !ONLY.length || ONLY.includes(page);
const { JSDOM, VirtualConsole } = createRequire(join(DEPS, 'x.js'))('jsdom');
const WANT = JSON.parse(readFileSync(ANSWERS, 'utf8'));
const HOST = 'http://localhost/PLV_Clone/';

let problems = [];
const outside = [];
const check = (name, ok, got) => console.log(`  ${ok ? 'ok  ' : 'FAIL'}  ${name}${ok || got === undefined ? '' : `\n          got: ${String(typeof got === 'string' ? got : JSON.stringify(got)).slice(0, 600)}`}`);
// A fault that is already reported. It does not fail the run, and once it is
// gone the run says so, so the line can become a check.
const fault = (name, there) => console.log(`  ${there ? 'known' : 'GONE '} ${name}${there ? '' : ' (fixed: turn this line into a check)'}`);
process.on('unhandledRejection', (e) => problems.push(`unhandled rejection: ${e?.message || e}`));

const LIBRARIES = {
  'https://cdnjs.cloudflare.com/ajax/libs/react/18.3.1/umd/react.production.min.js': 'react/umd/react.production.min.js',
  'https://cdnjs.cloudflare.com/ajax/libs/react-dom/18.3.1/umd/react-dom.production.min.js': 'react-dom/umd/react-dom.production.min.js',
  'https://cdnjs.cloudflare.com/ajax/libs/babel-standalone/7.23.5/babel.min.js': '@babel/standalone/babel.min.js',
};
const PLOTLY = `window.__plots = []; window.Plotly = new Proxy({}, { get: (t, k) => k === 'Plots' ? { resize() {} } : (div, ...a) => {
  const el = typeof div === 'string' ? document.getElementById(div) : div;
  window.__plots.push(k); if (el) el.on = () => el; return Promise.resolve(el); } });`;
function script(url) {
  if (LIBRARIES[url]) return readFileSync(join(DEPS, 'node_modules', LIBRARIES[url]), 'utf8');
  if (/^https:\/\/cdn\.plot\.ly\/plotly-/.test(url)) return PLOTLY;
  if (!/^https?:/.test(url) && existsSync(join(SITE, url))) return readFileSync(join(SITE, url), 'utf8');
  outside.push(url);
  return '';
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const settle = async (fn, ms = 8000) => { const end = Date.now() + ms; while (Date.now() < end && !fn()) await sleep(10); return fn(); };
const squash = (el) => (el?.textContent || '').replace(/\s+/g, ' ').trim();

async function open(page, extra = '', ready = () => true) {
  problems = [];
  const vc = new VirtualConsole();
  vc.on('error', (...a) => problems.push(`console.error: ${a.join(' ')}`));
  vc.on('jsdomError', (e) => { if (!/Not implemented/.test(e.message)) problems.push(`page error: ${e.message}`); });
  const html = readFileSync(join(SITE, page), 'utf8').replace(/<script src="([^"]+)"[^>]*><\/script>/g,
    (_, url) => `<script>${script(url).replace(/<\/script/g, '<\\/script')}</script>`);
  const dom = new JSDOM(html, {
    url: HOST + page + extra, runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) {
      w.scrollTo = () => {};
      w.Element.prototype.scrollIntoView = () => {};
      w.matchMedia = () => ({ matches: false, addListener() {}, addEventListener() {} });
      Object.defineProperty(w.HTMLElement.prototype, 'innerText', { get() { return this.textContent; } });
      w.fetch = async (u) => { outside.push(String(u)); throw new Error('no network'); };
    },
  });
  const w = dom.window, d = w.document;
  const p = {
    w, d, page, $: (s) => d.querySelector(s), $$: (s) => [...d.querySelectorAll(s)],
    text: (s) => squash(d.querySelector(s)),
    // What a reader sees: the body without its scripts, styles and hidden tips.
    seen: () => { const b = d.body.cloneNode(true); b.querySelectorAll('script, style, template').forEach((e) => e.remove()); return squash(b); },
    set(el, value, type) { Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, value); el.dispatchEvent(new w.Event(type, { bubbles: true })); },
    press: (el) => el.dispatchEvent(new w.MouseEvent('click', { bubbles: true })),
  };
  if (!await settle(() => ready(p))) problems.push(`${page} never finished loading`);
  return p;
}
/** No errors, no planted markup, no broken words, and no dead link inside the site. */
function clean(p, { words = /\bundefined\b|\bNaN\b|\[object |\bNone\b/, markup = true } = {}) {
  const found = problems.slice();
  if (markup && p.$('.planted')) found.push(`markup from a name was rendered in <${p.$('.planted').parentElement.tagName.toLowerCase()}>`);
  const text = p.seen(), bad = text.match(words);
  if (bad) found.push(`"${text.slice(Math.max(0, bad.index - 60), bad.index + 30)}"`);
  for (const a of p.$$('a[href]')) {
    const u = new URL(a.getAttribute('href'), HOST + p.page);
    if (u.href.startsWith(HOST) && !existsSync(join(SITE, u.pathname.slice('/PLV_Clone/'.length) || 'index.html'))) found.push(`dead link ${a.getAttribute('href')}`);
  }
  check(`${p.page}: no errors, broken words, planted markup or dead links`, !found.length, found.slice(0, 4).join(' | '));
}
const PLANTED = /<\/script><i class="planted">x<\/i>/;
const near = (a, b, by = 0.051) => Math.abs(a - b) <= by;
const first = (name) => name.split(/[<📋]|IL 20/)[0].trim();

/* ---------- the matchup ---------- */
if (wanted('matchup.html')) {
  const p = await open('matchup.html');
  const seen = p.seen();
  check('the matchup reads 138.7 to 133.6, at a 65% chance', seen.includes(`→ ${WANT.totals[0]}`) && seen.includes(`→ ${WANT.totals[1]}`) && /6[2-6]% win probability/.test(seen), seen.slice(0, 500));
  const player = (name) => p.$$('td[data-label="Player"]').find((td) => first(squash(td)).startsWith(name))?.parentElement;
  const rest = (name) => Number(squash(player(name)?.cells[4]));
  const wrong = Object.entries(WANT.rest).filter(([n, v]) => !near(rest(n), v)).map(([n, v]) => `${n} ${rest(n)}, not ${v}`);
  check('each of the seven rows matches its hand sum', !wrong.length, wrong);
  const games = (name) => { let n = 0; for (let tr = player(name)?.nextElementSibling; tr && !tr.querySelector('td[data-label="Player"]'); tr = tr.nextElementSibling) n += /^→ \d\d-\d\d vs/.test(squash(tr)); return n; };
  check('Sunday\'s doubleheader counts twice, Saturday\'s finished game not at all', games('Cy Dunmore') === 3 && games('Abe Carver') === 1, `${games('Cy Dunmore')} and ${games('Abe Carver')}`);
  p.press(p.$$('th').find((th) => squash(th) === 'Rest'));
  check('sorting the roster keeps each player\'s games under him', games('Cy Dunmore') === 3 && first(squash(p.$$('td[data-label="Player"]')[0])) === 'Gus Pell', squash(p.$$('td[data-label="Player"]')[0]));
  check('it says 9 of 10 starts and shows Pell on the injured list', /9\/10 total starts/.test(seen) && /Gus Pell ?OF ?SIXTY_DAY_DL/.test(seen));
  check('a rival\'s team name with markup in it shows as text', PLANTED.test(seen));

  // The decision console.
  const dc = p.$('.dc'), out = () => p.text('.dc-sim-out');
  const column = () => [...dc.querySelector('.dc-bucket.on tbody').rows].map((r) => first(squash(r.cells[0])));
  check('the console opens on the starters, my own first', column().join() === 'Tug Barlow,Ike Sorrel,Wes Tarn', column());
  p.press(p.$('.dc-axes [data-axis="ros"]'));
  p.press(p.$('.dc-tabs [data-bucket="UTIL"]'));
  const sort = () => p.press(dc.querySelector('.dc-bucket.on th[data-col="val"]'));
  sort();
  const order = 'Jem Oakes,Abe Carver,Gus Pell,Ned Foss,Bo Larkin,Cy Dunmore';
  check('sorted by rest of season, lowest first', column().join() === order, column());
  sort();
  check('and a second tap turns it round', column().join() === order.split(',').reverse().join(), column());
  const pick = (sel, name) => { const s = p.$(sel), o = [...s.options].find((x) => x.textContent.startsWith(name)); p.set(s, o.value, 'change'); };
  pick('.dc-sim-mine', 'Abe Carver');
  pick('.dc-sim-fa', 'Jem Oakes');
  check('the simulator prices Oakes for Carver at 38 points lost', /ΔRoS -38\b/.test(out()), out());
  clean(p);
  pick('.dc-sim-fa', 'Bo Larkin');
  fault('the swap simulator prints a name as markup (lib/decision_console.py, runSim)', !!p.$('.dc-sim-out .planted'));
  fault('my own injured player shows as back today, 93 points instead of 48 (build_matchup_dashboard.py, il_returns is empty with the adjusters off)', /Gus Pell ?IL 2026-08-08/.test(squash(dc)));
  const day = p.$$('table').find((t) => /^Player ?08-08 ?08-09/.test(squash(t)));
  fault('Days of Fire shows one game of a doubleheader (build_matchup_dashboard.py, render_days_of_fire)', squash([...(day?.rows || [])].find((r) => /Dunmore/.test(squash(r)))?.cells[2]) === '3.0');
  fault('player links use ?name=, which the profile page does not read (build_matchup_dashboard.py, player_link)', p.$$('a[href^="player_profiles.html?name="]').length > 0);
  p.w.close();
}

/* ---------- live ---------- */
if (wanted('live_dashboard.html')) {
  const p = await open('live_dashboard.html');
  const seen = p.seen();
  const wrong = Object.entries(WANT.live).filter(([n, v]) => !new RegExp(`${n}(H|SP|RP)${v.replace(/[+.]/g, '\\$&')}`).test(seen));
  check('live points match the box score, and the lead is 21.30', !wrong.length && /UP by 21\.30/.test(seen), wrong.length ? wrong : seen.slice(0, 500));
  clean(p);
  p.w.close();
}

/* ---------- the board ---------- */
if (wanted('xfp_board.html')) {
  const p = await open('xfp_board.html');
  const rows = (id) => p.$$(`table[data-cols="${id}"] tbody tr`).map((r) => ({ name: first(squash(r.cells[1])), mine: r.classList.contains('mine'), ros: Number(squash(r.cells[10])) }));
  const all = [...rows('sp_ros'), ...rows('hitters_UTIL')];
  const wrong = all.filter((r) => WANT.board[r.name] !== r.ros);
  check('all nine players on the board match the hand sums', all.length === 9 && !wrong.length, wrong.length ? wrong : all);
  const falls = (list) => list.every((r, i) => !i || list[i - 1].ros >= r.ros);
  check('each table runs from best to worst', falls(rows('sp_ros')) && falls(rows('hitters_UTIL')), all.map((r) => r.ros));
  check('my own six are marked, free agents are not', all.filter((r) => r.mine).map((r) => r.name).sort().join() === 'Abe Carver,Cy Dunmore,Gus Pell,Ike Sorrel,Ned Foss,Tug Barlow', all.filter((r) => r.mine));
  check('the outfield table holds only outfielders', rows('hitters_OF').map((r) => r.name).sort().join() === 'Bo Larkin,Cy Dunmore,Gus Pell', rows('hitters_OF'));
  clean(p);
  p.w.close();
}

/* ---------- the player cards ---------- */
if (wanted('triangulate.html')) {
  const shown = (p) => p.$$('.card.show').map((c) => squash(c.querySelector('h2'))).join(' + ');
  const p = await open('triangulate.html');
  const buttons = p.$$('.rail button'), labels = buttons.map((b) => first([...b.childNodes].filter((n) => n.nodeType === 3).map((n) => n.data).join('')));
  check('ten cards: seven of mine and three free agents', p.$$('.card').length === 10 && buttons.length === 10 && /7 roster · 3 FA · 1 on IL/.test(p.seen()), `${p.$$('.card').length} cards, ${labels}`);
  const off = labels.filter((name, i) => { p.press(buttons[i]); return !shown(p).startsWith(name); });
  check('every name in the list opens that player\'s card', !off.length, off);
  p.press(buttons[0]);
  const from = shown(p);
  p.press(p.$('#next'));
  const next = shown(p);
  p.d.dispatchEvent(new p.w.KeyboardEvent('keydown', { key: 'ArrowLeft' }));
  check('Next and the arrow keys walk through them', next.startsWith(labels[1]) && shown(p) === from, `${from} > ${next} > ${shown(p)}`);
  const links = p.$$('a.xlink').map((a) => new URL(a.href).searchParams.get('player'));
  check('each profile link carries a player id', links.length === 9 && links.every((x) => /^7000\d\d$/.test(x)), links);
  clean(p, { words: /\bundefined\b|\bNaN\b|\[object |\bNone\b(?!\))/ });
  fault('a card for an unrated player says "(currently None)" (lib/triangulate_core.py, build_watch_list)', /currently None/.test(p.seen()));
  p.w.close();
  const q = await open('triangulate.html', '#p=Tug%20Barlow');
  check('a link to one player opens that card', shown(q) === 'Tug Barlow', shown(q));
  q.w.close();
  const r = await open('triangulate.html', '#p=Pip%20Rudd');
  fault('a link to a player with no card opens someone else\'s (lib/triangulate_dashboard_style.py, _JS)', !/Pip Rudd/.test(shown(r)) && shown(r) !== '');
  r.w.close();
}

/* ---------- the profiles ---------- */
if (wanted('player_profiles.html')) {
  const ready = (p) => !p.$('#loading-overlay') || p.$('#loading-overlay').classList.contains('hidden');
  const p = await open('player_profiles.html', '', ready);
  const top = (kind) => p.$$(`#tab-home td.player[data-role="${kind}"], .tab.active td.player[data-role="${kind}"]`).map((td) => first(squash(td)));
  check('it opens on 2026: 8 hitters, 4 starters, 3 relievers, best first', /Single 2026 · 8 hitters · 4 SPs · 3 RPs/.test(p.seen()) && p.$$('td.player').slice(0, 2).map(squash).join() === 'Abe Carver,Ned Foss', p.seen().slice(700, 1100) + top('hitter'));
  const box = p.$('#search-input');
  p.set(box, 'barlow', 'input');
  await settle(() => p.$('#search-results .item'));
  check('searching a name finds that one player', p.$$('#search-results .item').length === 1 && /Tug Barlow/.test(p.text('#search-results')), p.text('#search-results'));
  p.press(p.$('#search-results .item'));
  await settle(() => p.$('.hero-name'));
  check('and opens that profile', /^Tug Barlow/.test(p.text('.hero-name')), p.text('.hero-name'));
  const year = p.$('#single-year-select');
  p.set(year, '2025', 'change');
  check('picking 2025 counts that season\'s players', /Single 2025 · \d+ hitters/.test(p.seen()) && !/Single 2025 · 8 hitters/.test(p.seen()), p.seen().match(/Single 20.{40}/)?.[0]);
  p.press(p.$('.tabs button[data-tab="rps"]'));
  check('the charts were drawn', p.w.__plots.length > 0, p.w.__plots.length);
  clean(p, { markup: false });
  fault('player names are printed as markup (_player_profiles_template.py)', !!p.$('.planted') || (p.set(year, '2026', 'change'), !!p.$('.planted')));
  p.w.close();
  for (const [id, name] of [[700007, 'Moe Tansy'], [700001, 'Abe Carver']]) {
    const q = await open('player_profiles.html', `?player=${id}&tab=boom`, (x) => ready(x) && x.$('.hero-name'));
    check(`a link with ${name}'s id opens ${name}`, q.text('.hero-name').startsWith(name) && !problems.length, `${q.text('.hero-name')} ${problems}`);
    q.w.close();
  }
}

/* ---------- the front page ---------- */
if (wanted('index.html')) {
  const p = await open('index.html', '', (x) => /Model Info/.test(x.text('#root')));
  const tab = async (name) => { p.press(p.$$('#root span').find((s) => squash(s) === name)); await sleep(60); };
  const cells = (row) => [...row.cells].map(squash);
  const table = (word) => p.$$('#root table').find((t) => squash(t.tHead).includes(word));
  const names = (word) => [...table(word).tBodies[0].rows].map((r) => cells(r)).filter((c) => c.length > 5).map((c) => first(c[2]));
  await tab('Pitchers');
  // 14 a start * 8.5 starts left, 12.5 * 8, 11 * 7, 10 * 7.5
  const totals = [...table('Pitcher').tBodies[0].rows].map(cells).filter((c) => c.length > 5).map((c) => `${c[2]} ${c[3]}`);
  check('starters are ranked by points left: 119, 100, 77, 75', totals.join() === 'Whitby, Hal 119,Barlow, Tug 100,Tarn, Wes 77,Sorrel, Ike 75', totals);
  const search = p.$$('#root input').find((i) => /search/i.test(i.placeholder || ''));
  p.set(search, 'tarn', 'input');
  await sleep(60);
  check('searching leaves the one starter', names('Pitcher').join() === 'Tarn, Wes', names('Pitcher'));
  p.set(search, '', 'input');
  await sleep(60);
  check('no starter shows NaN or undefined, the debutant included', !/NaN|undefined/.test(squash(table('Pitcher'))), squash(table('Pitcher')).slice(0, 600));
  await tab('Hitters');
  check('hitters are ranked by points left', names('Hitter').join() === 'Cy Dunmore,Gus Pell,Bo Larkin,Ray Quill,Ned Foss,Abe Carver,Lou Vance,Jem Oakes', names('Hitter'));
  const filter = async (word) => { p.press(p.$$('#root button').find((b) => squash(b) === word)); await sleep(60); };
  await filter('Free Agents');
  check('"Free Agents" leaves the two nobody owns', names('Hitter').join() === 'Bo Larkin,Jem Oakes', names('Hitter'));
  await filter('My Team');
  check('"My Team" leaves my four', names('Hitter').join() === 'Cy Dunmore,Gus Pell,Ned Foss,Abe Carver', names('Hitter'));
  await tab('Decision');
  check('the Decision tab has today\'s numbers, not the "not built" notice', /banked 7/.test(p.seen()) && /Abe Carver ?Bo Larkin/.test(p.seen()), p.seen().slice(0, 700));
  await tab('Team Audit');
  const audit = p.seen();
  check('the audit lists the standings and my roster by position', /1\. New York Ligers \(12-5\)/.test(audit) && /mdl #6 · 2\.00 fp\/G · 400 PA/.test(audit), audit.slice(0, 700));
  for (const name of ['Analysis', 'Advisory', 'Model Info']) await tab(name);
  clean(p);
  fault('suggested free agents say "undefined PA" (build_index_dashboard.py, _fa_hitters has no sample)', /undefined PA/.test(audit));
  fault('a suggested starter\'s starts are labelled PA (build_index_dashboard.py, fa_sp has no role)', /11\.00 fp\/G · 20 PA/.test(audit));
  fault('a reliever\'s season total is labelled fp/start (build_index_dashboard.py, _eval_player)', /107\.10 fp\/start/.test(audit));
  p.w.close();
}

if (outside.length) check('the pages ask for no address outside the list', false, [...new Set(outside)].join(' '));
console.log('pages done');
process.exit(0);
