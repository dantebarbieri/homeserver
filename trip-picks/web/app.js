const $ = selector => document.querySelector(selector);
const main = $('main'), header = $('header'), dialog = $('dialog'), notice = $('#notice');
const escape = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'})[c]);
const normalize = text => text.normalize('NFD').replace(/\p{Mark}/gu, '').toLowerCase();
const paths = {
  cards: 'M5 8l-3 1 3 12 3-1 M8 5l-2 .5 M10 3h11v16H10z M13 14l2-3 3 3',
  list: 'M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13',
  family: 'M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M2 21v-1a8 6 0 0 1 16 0v1 M17 4a4 4 0 0 1 0 8m2 3q3 1 3 6',
  pin: 'M20 10q0 5-8 12Q4 15 4 10a8 8 0 0 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  time: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
  cost: 'M3 4h9l10 10-8 8L3 11z M8 8h.2',
  day: 'M3 5h18v16H3z M3 10h18M8 3v4m8-4v4M7 14h2m4 0h2m-8 3h2',
  search: 'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6',
  plus: 'M12 4v16M4 12h16',
  close: 'M5 5l14 14M5 19 19 5',
  undo: 'M9 4 3 10l6 6M3 10h11a7 7 0 0 1 7 7v3',
  right: 'M4 12h16M14 6l6 6-6 6',
  up: 'M5 19 19 5M6 5h13v13',
  down: 'M6 9l6 6 6-6',
  check: 'M4 12l5 5L20 6',
  more: 'M3 12h.5m8.5 0h.5m8.5 0h.5',
  heart: 'M12 21 3.5 12C-2 5 7 0 12 6 17 0 26 5 20.5 12Z',
  minus: 'M5 12h14',
  refresh: 'M20 10a8.5 8.5 0 1 0 0 5M20 4v6h-6',
  plane: 'M2 14 22 2l-6 20-5-8-9 0 9-1 11-11',
};
const icon = name => `<svg aria-hidden="true" class="icon ${name}" viewBox="0 0 24 24"><path d="${paths[name]}"/></svg>`;
const labels = ['Unrated', 'Not for me', 'Rather not', 'Either way', 'Sounds good', 'Love it'];
const symbols = ['', 'close', 'down', 'minus', 'check', 'heart'];
const scores = [1, 2, 3, 4, 5];
const modes = {cards:'Cards', list:'My list', family:'Family'};
let mode = matchMedia('(min-width: 760px)').matches ? 'list' : 'cards';
let trip, family, busy = false, timer, undo = null;
let city = '', category = '', query = '', rating = '', group = '', limit = 15;
const skipped = new Set();
const mine = id => trip.mine[id] ?? {score:null, note:'', flag:'', version:0};
const item = id => trip.items.find(a => a.id === id);
const unique = key => [...new Set(trip.items.map(a => a[key]))];
const selected = () => trip.items.filter(a => (!city || city === a.city) && (!category || category === a.category));
const matches = a => normalize([a.title,a.city,a.tags,a.category,a.place].join(' ')).includes(normalize(query.trim()));
const count = items => items.filter(a => mine(a.id).score).length;

function signedOut(message) {
  dialog.close();
  header.hidden = true;
  header.replaceChildren();
  trip = family = undo = null;
  main.innerHTML = `<section class="welcome"><img src="/assets/compass.svg" width="72" alt="">
    <h1>Trip Picks</h1><h2>Where should we go?</h2><p>${escape(message)}</p>
    <p>Each traveler has a personal link. Ask the trip organizer for yours, then open it on any phone or computer.</p></section>`;
}

async function api(route, data) {
  const res = await fetch('/api/' + route, data ? {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  } : {});
  const body = await res.json().catch(() => ({}));
  if (res.status === 401) signedOut(body.error);
  if (!res.ok) throw new Error(body.error || 'Could not reach the trip. Check your connection and retry.');
  return body;
}

function tell(text, error = false) {
  clearTimeout(timer);
  if (dialog.open) {
    $('#feedback').textContent = text;
    return;
  }
  notice.hidden = false;
  notice.className = error ? 'error' : '';
  notice.textContent = text;
  timer = setTimeout(() => notice.hidden = true, error ? 6500 : 1800);
}

async function run(task) {
  if (busy) return;
  busy = true;
  try { await task(); }
  catch (e) {
    if (trip) tell(e.message, true);
    else if (!header.hidden || !$('.welcome h2')) signedOut(e.message);
  } finally { busy = false; }
}

async function load(next = mode) {
  const [data, shared] = await Promise.all([api('trip'), next === 'family' ? api('family') : null]);
  if (trip && trip.me.id !== data.me.id) return location.reload();
  trip = data;
  family = shared;
  mode = next;
  document.title = `${trip.title} · Trip Picks`;
  render();
}

function options(values, current, label) {
  return [["", label], ...values.map(x => Array.isArray(x) ? x : [x,x])].map(([v,l]) =>
    `<option value="${escape(v)}" ${v === current ? 'selected' : ''}>${escape(l)}</option>`).join('');
}

function render() {
  header.hidden = false;
  header.innerHTML = `<div class="top">
    <div class="logo"><img src="/assets/compass.svg" width="40" alt="">Trip Picks</div>
    <nav aria-label="Views">${Object.entries(modes).map(([k,v]) =>
      `<button data-mode="${k}" aria-pressed="${mode === k}">${icon(k)}${v}</button>`).join('')}</nav>
    <div class="tools"><button data-action="idea">${icon('plus')} Idea</button>
    <button data-action="profile" aria-label="Profile and help"><b>${escape(trip.me.name[0])}</b><span>${escape(trip.me.name)}</span>${icon('down')}</button></div></div>`;
  main.className = mode;
  const card = mode === 'cards';
  main.innerHTML = `<section class="heading">
    <div><div class="kicker">${escape(trip.title)} ${icon('plane')}</div><h1>${card ? 'Your next pick' : mode === 'list' ? 'My activities' : 'Family picks'}</h1></div>
    <div id="progress"></div></section>
    ${mode === 'family' ? `<div class="bar"><span>Ratings and flags are shared with travelers visiting each destination. Notes stay private.</span>
      <div><button data-action="refresh">${icon('refresh')} Refresh</button>${trip.me.owner ? '<button class="primary" data-action="people">Add traveler</button>' : ''}</div></div>` : ''}
    <section class="filters" aria-label="Filter activities">
      ${!card ? `<label class="searchbox">${icon('search')}<input id="search" type="search" aria-label="Search activities" placeholder="Search activities or cities" value="${escape(query)}"></label>` : ''}
      <select id="city" aria-label="Destination">${options(unique('city'), city, 'All destinations')}</select>
      <select id="category" aria-label="Category">${options(unique('category').sort(), category, 'All categories')}</select>
      ${mode === 'list' ? `<select id="rating" aria-label="Filter my ratings">${options([
        ['rated','Rated'],['unrated','Unrated'],...[...scores].reverse().map(n => [String(n),`${n} · ${labels[n]}`]),
        ['flag','Must / Can’t'], ['note','With notes']], rating, 'All ratings')}</select>` : ''}
      ${mode === 'family' ? `<select id="group" aria-label="Family filters">${options([
        ['match','Everyone interested'],['split','Mixed opinions'],['must','Must do'],['cant','Can’t do']], group, 'All responses')}</select>` : ''}
    </section><section id="content"></section>`;
  content();
}

function progress() {
  const items = selected(), n = count(items);
  $('#progress').innerHTML = `<div><strong>${n} of ${items.length}</strong> rated ${mode !== 'cards' && undo ? '<button data-action="undo">Undo</button>' : ''}</div>
    <progress aria-label="Your ratings" max="${items.length || 1}" value="${n}"></progress>`;
}

function photo(a, lazy = false) {
  return a.photo ? `<img draggable="false" ${lazy ? 'loading="lazy"' : ''} alt="${escape(a.photo.caption)}" src="/api/photo/${encodeURIComponent(a.id)}">` : icon('plane');
}
function place(a) {
  return `<div class="place">${icon('pin')}${escape(a.city)}<span>·</span>${escape(a.category)}</div>`;
}
function facts(a) {
  return `<div class="facts">${[['time',a.duration],['cost',a.price],['day',a.hours]].filter(([,v]) => v).map(([k,v]) =>
    `<div>${icon(k)}<span>${escape(v)}</span></div>`).join('')}</div>`;
}
function moreline(a) {
  return `<button class="text" data-detail="${escape(a.id)}">Details & notes ${icon('right')}</button>
    ${mine(a.id).flag ? `<strong>${escape(mine(a.id).flag)}</strong>` : ''}${mine(a.id).note ? '<small>Note saved</small>' : ''}`;
}
function info(a) {
  return `<p class="why">${escape(a.why || (a.author ? `Suggested by ${a.author}` : ''))}</p>${facts(a)}
    <div class="moreline">${moreline(a)}</div>`;
}
function buttons(a, draft = false) {
  return `<div role="group" class="ratings" aria-label="Your interest in ${escape(a.title)}">${scores.map(n =>
    `<button type="button" class="s${n}" ${draft ? 'data-draft' : 'data-rate'}="${n}" aria-pressed="${mine(a.id).score === n}" aria-label="${n} of 5: ${labels[n]}">
    <b>${icon(symbols[n])}</b><span>${labels[n]}</span></button>`).join('')}</div>`;
}
function deck(items) {
  const unrated = items.filter(a => !mine(a.id).score);
  const a = unrated.find(a => !skipped.has(a.id));
  return `<div class="decktools"><button data-action="undo" ${undo ? '' : 'disabled'}>${icon('undo')} Undo</button>
    <span>${unrated.length} left</span><button data-action="later" ${a ? '' : 'disabled'}>Later ${icon('right')}</button></div>
    ${a ? `<article data-id="${escape(a.id)}" class="deck">
      <div class="cover">${photo(a)}<div class="overlay">${place(a)}<h2 aria-live="polite">${escape(a.title)}</h2></div><b id="stamp"></b></div>
      <div class="body">${info(a)}</div></article>
      <div data-id="${escape(a.id)}" class="actions">${buttons(a)}</div>
      <p class="hint">← Rather not · Swipe or tap · Sounds good →<br><button data-action="help">How it works</button></p>` :
      `<div class="empty"><h2>${!items.length ? 'No activities here' : unrated.length ? 'Saved for later' : 'All caught up!'}</h2>
      <button class="primary" data-action="${unrated.length ? 'resume' : !items.length ? 'reset' : 'review'}">${unrated.length ? 'Return to skipped cards' : !items.length ? 'Clear filters' : 'Review my ratings'}</button></div>`}`;
}
function included(a) {
  const v = mine(a.id);
  if (rating === 'rated') return !!v.score;
  if (rating === 'unrated') return !v.score;
  if (rating === 'flag' || rating === 'note') return !!v[rating];
  return !rating || String(v.score) === rating;
}
function row(a) {
  return `<article class="row" data-id="${escape(a.id)}">
    <button data-detail="${escape(a.id)}" class="cover" aria-label="Details for ${escape(a.title)}">${photo(a,true)}</button>
    <div class="body">${place(a)}<h2>${escape(a.title)}</h2>${info(a)}${buttons(a)}</div></article>`;
}
function compare(items) {
  const people = family.people.filter(p => p.active);
  const votes = new Map(family.votes.map(v => [`${v.activity}:${v.person}`,v]));
  return items.map(a => {
    const participants = a.travelers ? people.filter(p => a.travelers.includes(p.id)) : people;
    const answers = participants.map(p => ({name:p.name, ...votes.get(`${a.id}:${p.id}`)}));
    const values = answers.map(v => v.score).filter(Boolean);
    const average = values.length ? values.reduce((s,n) => s+n,0)/values.length : 0;
    const cant = answers.some(v => v.flag === "Can't do");
    const likes = values.filter(n => n >= 4).length;
    const match = !cant && answers.length > 1 && likes === answers.length;
    const split = likes && values.some(n => n <= 2);
    const must = answers.some(v => v.flag === 'Must do');
    return {a,answers,average,match,split,must,cant,likes};
  }).filter(r => !group || r[group]).sort((x,y) =>
    y.match-x.match || x.cant-y.cant || y.likes-x.likes || y.average-x.average);
}
function sharedRow({a, answers, average, match, likes}) {
  return `<article class="row shared" data-id="${escape(a.id)}">
    <button data-detail="${escape(a.id)}" class="cover" aria-label="Details for ${escape(a.title)}">${photo(a,true)}</button>
    <div class="body">${place(a)}<h2>${escape(a.title)}</h2>
    <p>${match ? `<strong>${answers.length === 2 ? 'Both interested' : 'Everyone’s in!'}</strong>` : `${likes} of ${answers.length} interested`} · ${average ? average.toFixed(1) + ' / 5 average' : 'No scores yet'}</p>
    <div class="people">${answers.map(v => `<span class="s${v.score || 0}">${escape(v.name)} <b>${v.score ?? '–'}</b> ${escape(v.flag)}</span>`).join('')}</div>
    <button class="text" data-detail="${escape(a.id)}">Details & my rating ${icon('right')}</button></div></article>`;
}
function content() {
  progress();
  const items = selected(), section = $('#content');
  if (mode === 'cards') {
    section.innerHTML = deck(items);
    if ($('.deck')) swipe($('.deck'));
    return;
  }
  const list = mode === 'list';
  const filtered = list ? items.filter(a => matches(a) && included(a)) : compare(items.filter(matches));
  section.innerHTML = `<div class="summary"><span><strong>${filtered.length} ${filtered.length === 1 ? 'activity' : 'activities'}</strong> · ${list ? 'Choose a rating to save or change it.' : '4–5 = interested. Blanks don’t count toward the average.'}</span>
      ${query || category || city || (list ? rating : group) ? '<button class="text" data-action="reset">Clear filters</button>' : ''}</div>
    <div id="rows">${filtered.slice(0,limit).map(list ? row : sharedRow).join('')}</div>
    ${filtered.length > limit ? `<button class="showmore primary" data-action="more">Show more (${filtered.length-limit} left)</button>` : ''}`;
}

function modal(title, body) {
  notice.hidden = true;
  dialog.innerHTML = `<div class="modalhead"><h2 id="dialog-title">${escape(title)}</h2><button aria-label="Close" data-action="close">${icon('close')}</button></div>
    ${body}<div id="feedback" role="status"></div>`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
function detail(a) {
  const vote = mine(a.id);
  const fields = [['Location',a.place],['Booking',a.booking],['Good to know',a.tip],
    ['With a baby',[a.baby,a.babyNotes].filter(Boolean).join(' · ')],['Tags',a.tags?.split(',').map(x=>x.trim()).join(' · ')],['Suggested by',a.author]];
  modal(a.title, `${a.photo ? `<div class="fullphoto">${photo(a)}</div>` : ''}${place(a)}
    <p>${escape(a.why)}</p>${facts(a)}
    <dl>${fields.filter(([,v]) => v).map(([k,v]) => `<dt>${k}</dt><dd>${escape(v)}</dd>`).join('')}</dl>
    <div class="sources">${[[a.link,'Visit website'],[a.photo?.credit,'Photo & credit']].filter(([url]) => /^https?:\/\//i.test(url)).map(([url,text]) =>
      `<a href="${escape(url)}" rel="noreferrer" target="_blank">${text} ${icon('up')}</a>`).join('')}</div>
    <small>Prices, hours and baby guidance are estimates. Confirm before booking. Some photos illustrate the area or activity.</small>
    <form id="edit" data-id="${escape(a.id)}"><h3>My rating</h3>${buttons(a,true)}
      <button type="button" class="text" data-action="clear">Clear rating</button>
      <label>Share a constraint<select name="flag">${options(['Must do',"Can't do"],vote.flag,'No constraint')}</select></label>
      <label>Private notes<textarea maxlength="2000" rows="3" name="note" placeholder="Only you can see these in the app.">${escape(vote.note)}</textarea></label>
      <button class="primary">Save changes</button></form>`);
}
function help() {
  modal('How to rate', `<p>Tap a choice to save it. Swipe left for 2 or right for 4. On a keyboard use 1–5 in Cards.</p>
    <ol>${scores.map(n => `<li>${labels[n]}</li>`).join('')}</ol>
    <p><b>Later</b> leaves the score blank. <b>Undo</b> reverses your last change. In <b>My list</b>, search or filter by rating, then select a new one.</p>
    <p>Use <b>Details & notes</b> to mark a non-negotiable “Must do” or a “Can’t do” if you can’t participate. You can also clear your rating there.</p>
    <p><b>Family</b> shows scores, constraints and ideas to the people visiting each destination. Notes are private to your profile.</p>`);
}
function roster() {
  modal('Travelers', `<p>Make a personal sign-in link for each traveler. Send it only to that person.</p>
    <form id="invite"><label>Traveler’s name<input name="name" maxlength="36" required autocomplete="off"></label>
    <button class="primary">Create private link</button></form>
    ${family.people.filter(p=>!p.owner).map(p => `<div class="member"><b>${escape(p.name)}</b>
      <button data-person="${p.id}" data-action="replace">${p.active ? 'Replace link' : 'Restore'}</button>
      ${p.active ? `<button data-person="${p.id}" data-action="disable">Disable</button>` : ''}</div>`).join('')}`);
}
async function manage(params, name) {
  const result = await api('travelers',params);
  if (result.link) {
    modal(`Invite ${name}`, `<p>This link signs in as ${escape(name)} on any device. Copy it now and send it privately. Anyone with it can read and change this person’s answers.</p>
      <button class="primary" data-action="copy">Copy personal link</button>
      ${navigator.share ? '<button data-action="share">Share link</button>' : ''}`);
    dialog.querySelector('[data-action="copy"]').onclick = () => navigator.clipboard.writeText(result.link)
      .then(() => tell('Copied. Send it privately.')).catch(() => tell('Clipboard unavailable. Try Share link.'));
    const share = dialog.querySelector('[data-action="share"]');
    if (share) share.onclick = () => navigator.share({title:'Trip Picks',url:result.link}).catch(() => {});
  } else dialog.close();
  await load();
}
function idea() {
  const destination = trip.fixedDestinations
    ? `<select name="city" required>${options(unique('city'),city,'Choose a destination')}</select>`
    : `<input list="cities" value="${escape(city)}" name="city" required maxlength="64">
       <datalist id="cities">${unique('city').map(c => `<option value="${escape(c)}"></option>`).join('')}</datalist>`;
  modal('Suggest an activity', `<p>People visiting this destination can see and rate your idea.</p><form id="newidea">
    <label>Destination${destination}</label>
    <label>Activity<input name="title" required maxlength="120"></label>
    <label>Why go?<textarea rows="3" name="why" maxlength="500"></textarea></label>
    <label>Website (optional)<input type="url" name="link" maxlength="1024" placeholder="https://"></label>
    <button class="primary">Add to the trip</button></form>`);
}

async function save(id, changes, reverting = false) {
  const before = mine(id);
  const vote = await api('rate', {...before, ...changes, activity:id, version:before.version, person:trip.me.id});
  trip.mine[id] = vote;
  undo = reverting ? null : {id, before, version:vote.version};
  skipped.delete(id);
  if (dialog.open) dialog.close();
  if (mode === 'family') await load();
  else if (mode === 'cards') {
    const card = $('.deck');
    if (card && vote.score && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const dir = Math.sign(vote.score - 3);
      await card.animate([{transform:`translate(${dir*115}%, -6%) rotate(${dir*12}deg)`,opacity:0}],
        {duration:180, easing:'ease-in',fill:'forwards'}).finished;
    }
    content();
    window.scrollTo(0,0);
  } else {
    const target = [...document.querySelectorAll('.row')].find(el => el.dataset.id === id);
    if (target && included(item(id))) {
      const focused = target.contains(document.activeElement);
      target.querySelector('.ratings').outerHTML = buttons(item(id));
      target.querySelector('.moreline').innerHTML = moreline(item(id));
      progress();
      if (focused) document.querySelector(`[data-id="${CSS.escape(id)}"] [aria-pressed="true"]`)?.focus({preventScroll:true});
    } else content();
  }
  if (mode !== 'cards' || reverting) tell(reverting ? 'Change undone' : 'Saved · ' + labels[vote.score || 0]);
}

function swipe(card) {
  let start;
  const threshold = Math.min(90,card.clientWidth * .22);
  function cancel() {
    start = null;
    card.style.transform = '';
    $('#stamp').textContent = '';
  }
  card.onpointerdown = e => {
    if (busy || e.button || !e.isPrimary || e.target.closest('button,a')) return;
    start = {x:e.clientX,y:e.clientY};
    card.setPointerCapture(e.pointerId);
  };
  card.onpointermove = e => {
    if (!start || !e.isPrimary) return;
    const dx = e.clientX - start.x;
    if (Math.abs(e.clientY - start.y) > Math.max(14,Math.abs(dx))) return cancel();
    card.style.transform = `translateX(${dx}px) rotate(${dx/21}deg)`;
    $('#stamp').className = dx < 0 ? 's2' : 's4';
    $('#stamp').textContent = Math.abs(dx) >= threshold ? labels[dx < 0 ? 2 : 4] : '';
  };
  card.onpointercancel = card.onlostpointercapture = cancel;
  card.onpointerup = e => {
    if (!start || !e.isPrimary) return;
    const dx = e.clientX-start.x, dy = e.clientY-start.y;
    cancel();
    if (Math.abs(dx) >= threshold && Math.abs(dx) > Math.abs(dy)) {
      run(() => save(card.dataset.id,{score:dx < 0 ? 2 : 4}));
    }
  };
}

function reset() { city = category = query = rating = group = ''; limit = 15; }
document.addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b || b.type === 'submit' && b.form || busy) return;
  const d = b.dataset;
  run(async () => {
    if (d.mode) {
      query = rating = group = ''; limit = 15;
      await load(d.mode); window.scrollTo(0,0); return;
    }
    if (d.detail) return detail(item(d.detail));
    if (d.rate) return save(b.closest('[data-id]').dataset.id, {score:Number(d.rate)});
    if (d.draft || d.action === 'clear') {
      dialog.querySelectorAll('[data-draft]').forEach(el => el.setAttribute('aria-pressed', el === b));
      return;
    }
    switch (d.action) {
      case 'later': skipped.add($('.deck').dataset.id); content(); window.scrollTo(0,0); break;
      case 'resume': skipped.clear(); content(); break;
      case 'undo':
        if (undo && mine(undo.id).version === undo.version) await save(undo.id, undo.before, true);
        else tell('That answer has changed. Review it in My list.',true);
        break;
      case 'review': rating = 'rated'; await load('list'); break;
      case 'profile': modal(trip.me.name, `<p>${escape(trip.title)} · ${count(trip.items)} of ${trip.items.length} rated</p>
        <button class="primary" data-action="help">How to rate</button><button data-action="logout">Sign out</button>
        <p>Keep your personal invitation to sign back in on another device.</p>`); break;
      case 'logout': await api('logout',{}); signedOut('You’re signed out.'); break;
      case 'close': dialog.close(); break;
      case 'help': help(); break;
      case 'people': roster(); break;
      case 'idea': idea(); break;
      case 'disable': case 'replace': {
        const p = family.people.find(p => p.id === Number(d.person));
        if (confirm(`${b.textContent} for ${p.name}? Their old link and current sign-ins will stop working. Their answers will be kept.`)) {
          await manage({person:p.id,action:d.action},p.name);
        }
        break;
      }
      case 'refresh': await load(); break;
      case 'more': limit += 15; content(); break;
      case 'reset': reset(); render(); break;
    }
  });
});

dialog.onsubmit = e => {
  e.preventDefault();
  const form = e.target, data = Object.fromEntries(new FormData(form));
  run(async () => {
    if (form.id === 'edit') {
      data.score = Number(form.querySelector('[aria-pressed="true"]')?.dataset.draft) || null;
      await save(form.dataset.id,data);
    } else if (form.id === 'invite') await manage({...data,action:'add'},data.name);
    else if (form.id === 'newidea') {
      const result = await api('ideas',{...data,person:trip.me.id});
      reset(); await load('list'); detail(item(result.id));
    }
  });
};
dialog.onclose = () => { if (!dialog.open) dialog.replaceChildren(); };
main.oninput = e => {
  if (e.target.id === 'search') { query = e.target.value; limit = 15; content(); }
};
main.onchange = e => {
  if (!e.target.matches('select')) return;
  city = $('#city').value; category = $('#category').value;
  rating = $('#rating')?.value || ''; group = $('#group')?.value || '';
  limit = 15; content();
};
document.onkeydown = e => {
  if (dialog.open || !$('.deck') || e.repeat || e.metaKey || e.altKey || e.ctrlKey || e.target.closest('select,input,textarea')) return;
  if (/^[1-5]$/.test(e.key)) run(() => save($('.deck').dataset.id,{score:Number(e.key)}));
};
window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
window.addEventListener('hashchange', () => { if (location.hash.startsWith('#join=')) location.reload(); });
run(async () => {
  const key = new URLSearchParams(location.hash.slice(1)).get('join');
  if (key) {
    history.replaceState(null,'','/');
    await api('join',{key});
  }
  await load();
});
