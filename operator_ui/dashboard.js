/* Line control dashboard. Shows only what the gateway reports; it never decides a verdict or a count. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id), all = s => [...document.querySelectorAll(s)];
  const NS = 'http://www.w3.org/2000/svg';
  function put(node, attrs, kids) {
    for (const [k, v] of Object.entries(attrs || {})) if (k.startsWith('on')) node[k] = v; else if (v !== null && v !== undefined && v !== false) node.setAttribute(k, v);
    node.append(...kids.filter(k => k !== null && k !== undefined)); return node;
  }
  const el = (tag, attrs, ...kids) => put(document.createElement(tag), attrs, kids);
  const svg = (tag, attrs, ...kids) => put(document.createElementNS(NS, tag), attrs, kids);
  const text = (id, value) => { if ($(id).textContent !== String(value)) $(id).textContent = value; };
  const secs = ms => (ms / 1000).toFixed(ms < 9950 ? 1 : 0) + ' s';
  const num = (v, digits = 1, unit = '') => Number.isFinite(v) ? v.toLocaleString('en', {maximumFractionDigits: digits}) + unit : '–';
  const hex = () => [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, '0')).join('');
  const plus = (a, k) => k < 0 ? `${a} − ${-k}` : `${a} + ${k}`;
  const words = v => String(v || '').replace(/_/g, ' ');

  let operator = sessionStorage.getItem('line-control.operator');
  if (!operator) sessionStorage.setItem('line-control.operator', operator = 'OP-' + hex());
  const session = hex(), counters = {};
  let status = null, live = false, linkNote = '', receivedAt = 0, view = 'line', sending = false, shownBatch = null;
  let pending = null, records = [];
  try { pending = JSON.parse(sessionStorage.getItem('line-control.pending')); } catch { /* nothing saved */ }

  /* ---------- Commands: sent once with one ID, then followed until the gateway reports the end ---------- */
  const names = {start: 'Start batch', pause: 'Pause', resume: 'Resume', stop: 'Stop batch', configure: 'Apply settings', reconcile: 'Check saved results', continue: 'Continue parts',
    recover_a: 'Confirm restarted A', recover_b: 'Confirm restarted B', close_orphans: 'Close old runs', mode_benchmark: 'Enter Benchmark', mode_production: 'Return to Production', benchmark_start: 'Benchmark run'};
  let clearing;
  function notice(message, error = false) {
    clearTimeout(clearing); if (!error && !message.endsWith('…')) clearing = setTimeout(() => text('notice', ''), 8000);
    text('notice', String(message).replace(/[A-Za-z_]+-(?:GW|OP)-[0-9a-f]{32}(?:-\d+)?/g, id => id === status?.batch.id ? status.batch.display_id : 'the saved record'));
    $('notice').classList.toggle('error', error);
  }
  function save(record) { pending = record; if (record) sessionStorage.setItem('line-control.pending', JSON.stringify(record)); else sessionStorage.removeItem('line-control.pending'); }
  function log(id, name, stage) {
    let row = records.find(r => r.id === id);
    if (!row) records.unshift(row = {id, name, at: new Date().toLocaleTimeString(), stages: []});
    if (row.stages.at(-1) !== stage) row.stages.push(stage);
    records = records.slice(0, 40);
    $('log').replaceChildren(...records.map(r => el('li', {title: r.id}, r.name, el('small', null, `${r.at}  ${r.stages.join(' → ')}`))));
  }
  function finish(r) {
    if (!pending || r.cmd_id !== pending.cmd_id || pending.gateway_id !== status?.gateway_id) return;
    if (r.phase === 'received' || r.phase === 'accepted') { if (pending.phase !== 'accepted') save({...pending, phase: r.phase}); return; }
    log(r.cmd_id, names[r.command], r.phase); notice(r.result, r.phase !== 'completed'); save(null); render();
  }
  function settings() {
    const s = {};
    for (const key of ['batch_size', 'production_time_ms', 'inspection_time_ms', 'N', 'K']) { if (!$(key).value.trim()) throw new Error('Fill in every setting.'); s[key] = Number($(key).value); }
    return ToyProtocol.settings(s);
  }
  async function command(name) {
    if (!live || pending || sending) return;
    if (name === 'stop' && status.state !== 'Fault') { $('ask').showModal(); const answer = await new Promise(r => $('ask').addEventListener('close', () => r($('ask').returnValue), {once: true})); $('ask').returnValue = ''; if (answer !== 'yes') return; }
    if (!live || pending || sending) return;
    let record;
    try {
      counters[name] = (counters[name] || 0) + 1;
      const cmd_id = `${name.toUpperCase()}-OP-${session}-${String(counters[name]).padStart(6, '0')}`;
      const body = {schema_version: 1, gateway_id: status.gateway_id, operator_id: operator, cmd_id};
      if (name === 'start') Object.assign(body, settings(), {queue_capacity: Number($('queue_capacity').value), full_policy: $('full_policy').value});
      else if (name === 'benchmark_start') Object.assign(body, {profile: $('profile').value, payload_size: +$('payload_size').value, rate: +$('rate').value, messages: +$('messages').value, condition: $('condition').value});
      else if (!name.startsWith('mode_')) { body.batch_id = status.batch.id; if (name === 'configure') Object.assign(body, settings()); }
      record = {cmd_id, command: name, body, gateway_id: status.gateway_id, phase: 'sent', until: Date.now() + 40000};
    } catch (error) { notice(error.message, true); return; }
    save(record); sending = true; log(record.cmd_id, names[name], 'sent'); notice(names[name] + '…'); render();
    try {
      const ack = await link.send(record);
      if (pending?.cmd_id !== record.cmd_id) return;
      if (!ack.accepted) { log(record.cmd_id, names[name], 'rejected'); save(null); notice(ack.message, true); }
      else { log(record.cmd_id, names[name], 'accepted'); save({...pending, phase: 'accepted', until: Date.now() + (ack.completion_window_ms || 35000)}); }
    } catch (error) { if (pending?.cmd_id === record.cmd_id) { save({...pending, phase: 'unknown'}); notice(`No confirmation for “${names[name]}”: ${error.message} Checking with the gateway.`, true); } }
    finally { sending = false; render(); }
  }
  async function follow() {
    if (!pending || !live || sending) return;
    const record = pending;
    if (record.gateway_id !== status.gateway_id) { log(record.cmd_id, names[record.command], 'unknown'); save(null); notice('The gateway restarted, so the last command has no known result. Check the current state before continuing.', true); render(); return; }
    try { const reply = await link.lookup(record.cmd_id); if (pending?.cmd_id === record.cmd_id) finish(ToyProtocol.commandResult(reply)); }
    catch (error) { if (error.status === 404 && pending?.cmd_id === record.cmd_id && record.phase === 'unknown') { log(record.cmd_id, names[record.command], 'not received'); save(null); notice('The gateway never received that command. You can send it again.', true); render(); return; } }
    if (pending?.cmd_id === record.cmd_id && Date.now() > record.until) { log(record.cmd_id, names[record.command], 'overdue'); save(null); notice('That command is overdue. Check the current state before sending another.', true); render(); }
  }
  async function device(path, body, type) {
    try { const reply = await fetch('/api/station/' + path, {method: 'POST', body, headers: {'Content-Type': type, 'X-Operator-Id': operator}}); if (!reply.ok) notice((await reply.json()).error, true); else notice('Sent to ESP32 B.'); }
    catch { notice('The gateway did not answer.', true); }
  }

  /* ---------- Shared state ---------- */
  const age = () => live ? performance.now() - receivedAt : 0;
  const owns = () => status?.operator.controller_id === operator;
  function controls() {
    const s = status, locked = !live || !owns() || sending || !!pending || !!s?.control_pending, active = s?.batch.outcome === 'active', mode = s?.mode || 'production';
    const allow = {pause: s?.state === 'Running', resume: s?.can_resume, stop: active, configure: s?.can_edit, reconcile: active, continue: active && !s?.configuration_hold, recover_a: true, recover_b: true,
      close_orphans: s?.can_close_orphans, mode_benchmark: !active && mode === 'production' && s?.ready, mode_production: !active && mode !== 'transition' && mode !== 'production'};
    all('[data-cmd]').forEach(b => { b.disabled = locked || !allow[b.dataset.cmd]; });
    $('start').disabled = locked || s.state !== 'Idle' || !s.ready || s.orphaned || mode !== 'production';
    $('runBench').disabled = locked || active || mode !== 'benchmark';
    const edit = live && owns() && !pending && (!active || s.can_edit);
    ['production_time_ms', 'inspection_time_ms', 'N', 'K', 'preset'].forEach(id => $(id).disabled = !edit);
    ['batch_size', 'queue_capacity', 'full_policy'].forEach(id => $(id).disabled = !edit || active);
    document.querySelector('#setup [data-cmd=configure]').hidden = !active;
  }
  function frame() {
    const s = status, busy = s?.control_pending;
    $('plate').dataset.state = live ? s.state : 'stale';
    text('state', !s ? 'Not connected' : live ? (s.mode && s.mode !== 'production' && s.state === 'Idle' ? 'Benchmark' : s.state) : 'Connection lost');
    text('stateNote', !live ? (s ? 'Values below are old' : linkNote || 'Waiting for the gateway') : busy ? ({start: 'Both stations are applying the settings', stop: 'Finishing current work', configure: 'Applying settings', completing_batch: 'Closing the batch', benchmark_start: 'Test running', mode_benchmark: 'Switching mode', mode_production: 'Switching mode'}[busy] || words(busy))
      : s.simulation ? 'Software simulation, no boards' : s.state === 'Paused' ? s.pause_reason && /disconnect/.test(s.pause_reason) ? 'Operator screen was lost' : 'No new work is sent' : s.state === 'Fault' ? 'Operator action needed' : s.ready ? 'Ready' : s.state === 'Running' ? 'Producing and inspecting' : s.mode === 'benchmark' ? 'Ready for a test' : 'Waiting for both stations');
    text('batchName', s?.batch.id ? s.batch.display_id : 'No batch yet');
    const names = !s ? [] : [['Gateway', live], ['ESP32 A', s.stations.production.connected || s.mode === 'benchmark', s.mode === 'benchmark'], ['ESP32 B', s.stations.inspection.connected, asleep(s.device)], ['MQTT broker', s.mqtt_connected]];
    $('links').replaceChildren(...names.map(([n, ok, rest]) => el('li', {class: rest ? 'rest' : ok ? '' : 'off'}, el('i'), n + (rest ? (n === 'ESP32 A' ? ' testing' : ' asleep') : ok ? '' : ' offline'))));
    text('holder', !live ? '' : owns() ? 'This screen has control' : s.operator.controller_id ? 'View only: another screen has control' : 'Taking control…');
    const a = s?.stations.production.restarted, b = s?.stations.inspection.restarted, trouble = s && live && (s.state === 'Fault' || a || b);
    $('alarm').hidden = !trouble;
    if (trouble) {
      text('alarmTitle', s.state === 'Fault' ? 'Fault: ' + s.fault : `ESP32 ${a ? 'A' : 'B'} restarted`);
      text('alarmText', s.orphaned ? 'A station still holds work from an earlier gateway session. Close the old runs.' : s.configuration_hold ? 'The settings were not confirmed by both stations. End this batch.' : a || b ? 'Confirm the restarted station. If a batch was open, end it, because the station lost its memory.' : 'Check the saved results first. Then continue the remaining parts, or end the batch.');
      const show = {recover_a: a, recover_b: b, reconcile: s.state === 'Fault' && !s.orphaned, continue: s.state === 'Fault' && !s.orphaned, stop: s.state === 'Fault' && !s.orphaned, close_orphans: s.orphaned};
      all('#alarm [data-cmd]').forEach(x => { x.hidden = !show[x.dataset.cmd]; });
    }
  }
  function clock() {
    const s = status; if (!s) return;
    const ms = s.batch.elapsed_ms + (s.batch.outcome === 'active' && s.state !== 'Fault' ? age() : 0);
    text('elapsed', s.batch.id ? `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}  ${words(s.batch.outcome)}` : '');
    for (const [id, name] of [['a', 'production'], ['b', 'inspection']]) {
      const st = s.stations[name], total = s.settings?.[name + '_time_ms'], left = st.remaining_ms === null ? null : Math.max(0, st.remaining_ms - age()), box = $(id);
      box.classList.toggle('off', !st.connected && s.mode !== 'benchmark');
      box.querySelector('.fill i').style.width = left === null ? '0' : Math.min(100, Math.max(0, 1 - left / total) * 100) + '%';
      box.querySelector('.count').textContent = left === null ? '' : secs(left);
      const full = id === 'a' && s.state === 'Running' && s.queue.reserved === s.queue.capacity;
      box.querySelector('.what').textContent = !live ? 'Last known state' : id === 'a' && s.mode === 'benchmark' ? 'In Benchmark mode' : id === 'b' && asleep(s.device) ? 'Asleep, wakes by itself' : !st.connected ? 'Not reachable' : st.busy ? (left === null ? 'Waiting for its answer' : left ? (id === 'a' ? 'Producing' : 'Inspecting') : 'Sending the result')
        : s.state === 'Paused' ? 'Paused' : s.state === 'Fault' ? 'Held' : full && s.counts.unstarted ? 'Waiting for queue space' : s.state === 'Running' ? 'Waiting for a part' : 'Ready';
    }
  }

  /* ---------- Production line ---------- */
  const tokens = new Map(); let tokenBatch = null, slotCount = 0, lastPart;
  function token(p) {
    let t = tokens.get(p.part_id);
    if (!t) { t = el('button', {class: 'token', type: 'button', onclick: () => inspectPart(p.part_id)}, String(p.part_id)); tokens.set(p.part_id, t); }
    t.className = 'token' + (p.status === 'fail' ? ' fail' : ['unresolved', 'uninspected', 'not_started'].includes(p.status) ? ' open' : '');
    t.setAttribute('aria-label', `Part ${p.part_id}, ${words(p.status)}`); return t;
  }
  function line() {
    const s = status, q = s.queue, kept = s.batch.outcome === 'active' ? q.reserved : q.size;
    if (tokenBatch !== s.batch.id) { tokens.forEach(t => t.remove()); tokens.clear(); tokenBatch = s.batch.id; }
    if (slotCount !== q.capacity) { slotCount = q.capacity; tokens.forEach(t => t.parentNode?.parentNode === $('slots') && t.remove()); $('slots').replaceChildren(...Array.from({length: slotCount}, () => el('div'))); }
    const moves = [];
    const place = (p, home) => {
      const t = token(p); if (t.parentNode === home) return;
      const from = t.isConnected ? t.getBoundingClientRect() : null; home.append(t); moves.push([t, from]);
    };
    const slots = [...$('slots').children];
    for (const p of s.parts) {
      if (p.status === 'producing') place(p, $('a').querySelector('.bay'));
      else if (p.status === 'queued') place(p, slots[q.part_ids.indexOf(p.part_id)]);
      else if (p.status === 'inspecting') place(p, $('b').querySelector('.bay'));
      else if (p.status === 'pass') place(p, $('passTray'));
      else if (p.status === 'fail') place(p, $('failTray'));
      else if (p.status !== 'waiting') place(p, $('openTray'));
    }
    if (live && moves.length < 6 && !matchMedia('(prefers-reduced-motion:reduce)').matches) for (const [t, from] of moves) if (from?.width) {
      const to = t.getBoundingClientRect();
      if (to.width) t.animate([{transform: `translate(${from.x - to.x}px,${from.y - to.y}px)`}, {transform: 'none'}], {duration: 320, easing: 'cubic-bezier(.3,.7,.2,1)'});
    }
    slots.forEach((n, i) => n.classList.toggle('held', i >= q.size && i < kept));
    const c = s.counts, open = s.parts.filter(p => ['unresolved', 'uninspected', 'not_started'].includes(p.status)).length, running = live && s.state === 'Running';
    text('queueSize', `${q.size} of ${q.capacity} used`); text('passed', c.passed); text('failed', c.failed); text('progress', s.batch.target ? `${c.inspected} of ${s.batch.target} inspected` : '');
    text('queueWhat', kept > q.size ? 'Dashed place: kept for the part being made' : q.size === q.capacity ? 'Queue is full' : q.full_policy === 'fault' ? 'A full queue raises a fault' : 'Production waits when the queue is full');
    $('openHead').hidden = !open; text('openCount', open);
    $('pipe1').classList.toggle('flow', running && s.stations.production.busy); $('pipe2').classList.toggle('flow', running && q.size > 0 && s.stations.inspection.busy); $('pipe3').classList.toggle('flow', running && s.stations.inspection.busy);
    text('viaB', s.device ? 'MQTT over Wi-Fi, AES-256-GCM encrypted' : ({tcp: 'Custom TCP over Wi-Fi', mqtt: 'MQTT over Wi-Fi', modbus: 'Modbus TCP over Wi-Fi'}[s.inspection_protocol] || 'Wi-Fi'));
    const newest = s.parts.at(-1)?.part_id; if (newest !== lastPart) { lastPart = newest; rule(); }
    const rows = liveRows(); figures(rows); gantt($('gantt'), rows, s.state === 'Running' && live);
    if (s.batch.id && s.settings && shownBatch !== s.batch.id) { shownBatch = s.batch.id; for (const k of ['batch_size', 'production_time_ms', 'inspection_time_ms', 'N', 'K']) $(k).value = s.settings[k]; $('queue_capacity').value = q.capacity; $('full_policy').value = q.full_policy; rule(); }
  }
  const span = o => o && Number.isFinite(o.evidence?.accepted_observed_at) && Number.isFinite(o.evidence?.completed_observed_at) ? [o.evidence.accepted_observed_at * 1000, o.evidence.completed_observed_at * 1000] : null;
  function liveRows() {
    const s = status, now = Number.isFinite(s.clock) ? s.clock * 1000 + (s.state === 'Running' ? age() : 0) : null;
    const going = (name, id) => { const st = s.stations[name]; return now !== null && st.part_id === id && st.remaining_ms !== null ? [now - Math.max(0, s.settings[name + '_time_ms'] - st.remaining_ms) - (s.state === 'Running' ? age() : 0), now] : null; };
    return s.parts.map(p => { const make = span(p.production_result) || going('production', p.part_id), check = span(p.inspection_result) || going('inspection', p.part_id);
      return {id: p.part_id, status: p.status, make, check, wait: make && p.produced ? [make[1], check ? check[0] : p.status === 'queued' && now !== null ? now : make[1]] : null}; }).filter(r => r.make);
  }
  const mean = list => list.length ? list.reduce((a, b) => a + b, 0) / list.length : NaN;
  function figures(rows) {
    const done = rows.filter(r => r.check && ['pass', 'fail'].includes(r.status)), make = mean(done.map(r => r.make[1] - r.make[0])), check = mean(done.map(r => r.check[1] - r.check[0])), wait = mean(done.map(r => r.wait[1] - r.wait[0]));
    const first = done.length > 1 ? Math.min(...done.map(r => r.check[1])) : 0, last = done.length > 1 ? Math.max(...done.map(r => r.check[1])) : 0;
    const set = [['Slowest step', !done.length ? '–' : Math.abs(make - check) < .1 * Math.max(make, check) ? 'Balanced' : make > check ? 'Production' : 'Inspection'], ['Output', last > first ? num((done.length - 1) / (last - first) * 60000, 1, ' parts/min') : '–'],
      ['Mean production', num(make, 0, ' ms')], ['Mean waiting', num(wait, 0, ' ms')], ['Mean inspection', num(check, 0, ' ms')]];
    $('figures').replaceChildren(...set.map(([k, v]) => el('div', null, el('dt', null, k), el('dd', null, v))));
  }
  function ticks(max, count) { const raw = max / count, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map(m => m * p).find(v => v >= raw); return Array.from({length: Math.floor(max / step) + 1}, (_, i) => i * step); }
  function gantt(box, rows, stick, pick = inspectPart) {
    if (!rows.length) { box.replaceChildren(el('p', {class: 'empty'}, 'Start a batch. Each part gets one row, so you can see which station makes the others wait.')); return; }
    const W = Math.max(320, box.clientWidth - 18), L = 58, R = 60, H = 24, T = 28, t0 = Math.min(...rows.map(r => r.make[0])), end = Math.max(1000, ...rows.flatMap(r => [r.make, r.wait, r.check]).filter(Boolean).map(v => v[1] - t0));
    const x = t => L + t / end * (W - L - R), bottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40, height = T + rows.length * H + 6;
    const bar = (v, h, y, cls) => v && svg('rect', {x: x(v[0] - t0), y, width: Math.max(1.5, x(v[1] - t0) - x(v[0] - t0)), height: h, fill: cls});
    const at = ticks(end, W > 700 ? 8 : 4);
    const art = svg('svg', {viewBox: `0 0 ${W} ${height}`, height, role: 'img', 'aria-label': 'Timeline of parts'},
      ...at.flatMap(t => [svg('line', {x1: x(t), x2: x(t), y1: T - 6, y2: height, stroke: '#d3d8d7'}), svg('text', {x: x(t), y: 16, 'text-anchor': 'middle', class: 'dim'}, num(t / 1000, 2, ' s'))]),
      ...rows.map((r, i) => { const y = T + i * H, len = v => v ? Math.round(v[1] - v[0]) : 0;
        const note = `Part ${r.id}\nProducing ${len(r.make)} ms\nWaiting ${len(r.wait)} ms\nInspecting ${r.check ? len(r.check) + ' ms' : 'not yet'}`;
        return svg('g', {class: 'row', tabindex: 0, onclick: () => pick(r.id), onkeydown: e => { if (e.key === 'Enter') pick(r.id); }, onpointermove: e => tip(e, note), onpointerleave: () => tip()},
          svg('rect', {class: 'bg', x: 0, y, width: W, height: H, fill: 'transparent'}), svg('text', {x: L - 12, y: y + 16, 'text-anchor': 'end'}, String(r.id)),
          bar(r.make, 12, y + 6, '#a86f00'), r.wait && r.wait[1] > r.wait[0] ? bar(r.wait, 3, y + 10.5, '#7d898a') : null, bar(r.check, 12, y + 6, '#1a6fa8'),
          ['pass', 'fail'].includes(r.status) && r.check ? svg('text', {x: x(r.check[1] - t0) + 7, y: y + 16, ...(r.status === 'fail' ? {style: 'fill:#c4321c;font-weight:600'} : {class: 'dim'})}, r.status.toUpperCase()) : null); }));
    if (box.contains(document.activeElement)) { const i = [...box.querySelectorAll('g.row')].indexOf(document.activeElement); box.replaceChildren(art); box.querySelectorAll('g.row')[i]?.focus(); } else box.replaceChildren(art);
    if (stick && bottom) box.scrollTop = box.scrollHeight;
  }
  function tip(event, value) {
    $('tip').hidden = !value; if (!value) return;
    text('tip', value); const b = $('tip').getBoundingClientRect();
    $('tip').style.left = Math.min(event.clientX + 14, innerWidth - b.width - 8) + 'px'; $('tip').style.top = Math.min(event.clientY + 14, innerHeight - b.height - 8) + 'px';
  }
  function rule() {
    const N = +$('N').value, K = +$('K').value, next = Math.max(0, ...(status?.parts || []).map(p => p.part_id)) + 1;
    if (!Number.isInteger(N) || N < 1 || !Number.isInteger(K)) return text('rule', 'N must be a whole number from 1, and K a whole number.');
    const first = next + ((-(next + K) % N) + N) % N;
    text('rule', `FAIL when (${plus('part', K)}) mod ${N} = 0. Next to fail: parts ${[0, 1, 2].map(i => first + i * N).join(', ')}. ESP32 B decides.`);
  }
  function inspectPart(id) {
    const p = status.parts.find(v => v.part_id === id); if (!p) return;
    const check = p.inspection_result?.result, r = check?.settings;
    const job = (name, key, o) => { const e = o?.evidence, base = e?.received_observed_at, off = v => Number.isFinite(v) && Number.isFinite(base) ? `+${Math.round((v - base) * 1000)} ms` : 'not observed';
      return el('tr', null, el('td', null, name, el('br'), el('code', null, key || 'not sent')), el('td', null, off(e?.received_observed_at)), el('td', null, off(e?.accepted_observed_at)), el('td', null, off(e?.completed_observed_at)), el('td', null, e?.request_attempts ?? '–')); };
    text('partTitle', 'Part ' + id);
    $('partBody').replaceChildren(el('p', {class: 'verdict'}, check?.verdict ? `ESP32 B reported ${check.verdict}` : `Status: ${words(p.status)}`),
      r ? el('p', null, `Check by hand: (${plus(id, r.K)}) mod ${r.N} = ${(((id + r.K) % r.N) + r.N) % r.N}. FAIL needs 0.`) : null,
      el('div', {class: 'scroll'}, el('table', null, el('tr', null, ...['Job', 'Received', 'Accepted', 'Completed', 'Sends'].map(h => el('th', null, h))), job('Production', p.production_job_id, p.production_result), job('Inspection', p.inspection_job_id, p.inspection_result))),
      el('p', {class: 'hint'}, status.device ? 'These messages are encrypted, so the job ID cannot be read in Wireshark.' : 'Times count from the first reply. Search the job ID in Wireshark to find the same request and result.'));
    $('part').showModal();
  }

  /* ---------- Benchmark ---------- */
  const profiles = [['usb-serial', 'USB serial'], ['tcp', 'TCP'], ['udp', 'UDP'], ['mqtt-qos-0', 'MQTT QoS 0'], ['mqtt-qos-1', 'MQTT QoS 1'], ['modbus-tcp', 'Modbus TCP']];
  const metrics = [['delivery_success_pct', 'On time', '%'], ['rtt_mean_ms', 'Mean RTT', ' ms'], ['rtt_p95_ms', 'P95 RTT', ' ms'], ['jitter_ms', 'Jitter', ' ms'], ['achieved_rate_mps', 'Achieved rate', ' /s'], ['goodput_bytes_s', 'Goodput', ' B/s']];
  /* Table in docs/protocol-choice.md: accepted campaign, normal condition, nine runs per value. */
  const campaign = {10: {'usb-serial': [100, 17.7, 18.6, .6, 10, 688], tcp: [90.1, 112.9, 292.1, 100.1, 10, 688], udp: [91.4, 121.3, 284.5, 109.6, 10, 687], 'mqtt-qos-0': [76.7, 178.6, 364.8, 90, 10, 688], 'mqtt-qos-1': [75.5, 181, 422.4, 114.4, 10, 688], 'modbus-tcp': [72.6, 96.9, 256.9, 110.6, 7.7, 524]},
    50: {'usb-serial': [80.1, 17.6, 18.5, .5, 40, 3004], tcp: [89.2, 79.8, 278.6, 24.4, 48.2, 3180], udp: [81.2, 67.4, 255.1, 27.1, 47.7, 2861], 'mqtt-qos-0': [85.2, 83, 228.3, 18.8, 46, 3103], 'mqtt-qos-1': [85.4, 118.9, 303.3, 26.5, 47.9, 3175], 'modbus-tcp': [36.5, 54.4, 91.7, 35.1, 18.4, 1199]}};
  const runs = new Map(); let shownRun = null, samples = null;
  function compare() {
    const i = +$('metric').value, set = campaign[$('metricRate').value], max = i ? Math.max(...Object.values(set).map(v => v[i])) : 100;
    $('campaign').replaceChildren(...profiles.map(([id, name]) => el('button', {type: 'button', 'aria-pressed': String($('profile').value === id), onclick: () => { $('profile').value = id; $('rate').value = $('metricRate').value; compare(); }},
      name, el('span', null, el('i', {style: `width:${set[id][i] / max * 100}%`})), num(set[id][i], 1, metrics[i][2]))));
  }
  function bench() {
    const s = status, run = s.benchmark, mode = s.mode || 'production';
    text('modeText', !s.mode_enabled ? 'This gateway has no benchmark setup.' : mode === 'benchmark' ? 'ESP32 A is in Benchmark mode.' : mode === 'transition' ? 'ESP32 A is switching mode.' : 'Enter Benchmark first. The line must be idle.');
    if (run) runs.set(run.run, run);
    $('runs').replaceChildren(...[...runs.values()].reverse().map(r => el('li', null, `${profiles.find(p => p[0] === r.profile)?.[1] || r.profile}, ${r.payload_size} bytes, ${r.rate}/s`, el('small', null, r.metrics ? `${r.metrics.deadline_successes} of ${r.metrics.scheduled} on time, mean ${num(r.metrics.rtt_mean_ms, 1, ' ms')}` : r.state))));
    const key = run ? run.run + run.state : 'none'; if (shownRun === key) return; shownRun = key; samples = null;
    if (!run) { $('rtt').replaceChildren(el('p', {class: 'empty'}, 'Run a benchmark to see every message and its reply time.')); return; }
    const name = profiles.find(p => p[0] === run.profile)?.[1] || run.profile;
    text('runTitle', `${name}, ${run.payload_size} bytes, ${run.rate} messages/s${run.condition === 'normal' ? '' : ', controlled faults'}`);
    if (!run.metrics) { $('rtt').replaceChildren(el('p', {class: 'empty'}, run.state === 'running' ? `Sending ${run.messages} messages…` : 'This run failed before it produced results.')); $('runTable').replaceChildren(); $('runFiles').replaceChildren(); return; }
    const m = run.metrics, ref = campaign[run.rate]?.[run.profile];
    $('runTable').replaceChildren(el('tr', null, el('th', null, ''), ...metrics.map(v => el('th', null, v[1])), el('th', null, 'Lost'), el('th', null, 'Late'), el('th', null, 'Not sent')),
      el('tr', null, el('td', null, 'This run'), ...metrics.map(v => el('td', null, num(m[v[0]], 1, v[2]))), el('td', null, m.missing), el('td', null, m.late_requests), el('td', null, m.unsent)),
      ref ? el('tr', null, el('td', null, 'Campaign mean'), ...metrics.map((v, i) => el('td', null, num(ref[i], 1, v[2]))), el('td', null, ''), el('td', null, ''), el('td', null, '')) : '');
    $('runFiles').replaceChildren(...['summary', 'requests', 'events'].flatMap(f => [el('a', {href: `/api/benchmarks/${run.run}/${f}.csv`}, f + '.csv'), ' ']));
    fetch(`/api/benchmarks/${run.run}/requests.csv`).then(r => r.ok ? r.text() : Promise.reject()).then(csv => {
      const [head, ...lines] = csv.trim().split(/\r?\n/).map(l => l.split(',')), seq = head.indexOf('seq'), rtt = head.indexOf('rtt_ms'), out = head.indexOf('outcome');
      samples = lines.map(l => ({seq: +l[seq], rtt: l[rtt] === '' ? null : +l[rtt], outcome: l[out]})); scatter();
    }).catch(() => $('rtt').replaceChildren(el('p', {class: 'empty'}, 'The message list for this run is not available.')));
  }
  function scatter() {
    if (!samples || $('bench').hidden) return;
    const W = Math.max(320, $('rtt').clientWidth - 2), H = 250, L = 56, R = 16, T = 18, B = 34, top = Math.max(280, ...samples.map(p => p.rtt || 0)) * 1.05, n = Math.max(1, samples.length - 1), x = v => L + v / n * (W - L - R), y = v => H - B - v / top * (H - T - B);
    const lost = samples.filter(p => p.rtt === null).length;
    const art = svg('svg', {viewBox: `0 0 ${W} ${H}`, height: H, role: 'img', 'aria-label': 'Reply time of each message'}, ...ticks(top, 4).flatMap(v => [svg('line', {x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: '#d3d8d7'}), svg('text', {x: L - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'dim'}, String(v))]),
      svg('line', {x1: L, x2: W - R, y1: y(250), y2: y(250), stroke: '#172122', 'stroke-dasharray': '6 4'}), svg('text', {x: W - R, y: y(250) - 6, 'text-anchor': 'end'}, '250 ms limit'), svg('text', {x: L, y: H - 9, class: 'dim'}, 'Message 1'), svg('text', {x: W - R, y: H - 9, 'text-anchor': 'end', class: 'dim'}, 'Message ' + samples.length),
      ...samples.map(p => p.rtt === null ? svg('path', {d: `M${x(p.seq) - 4} ${H - B - 9}l8 8m0 -8l-8 8`, stroke: '#c4321c', 'stroke-width': 2}) : svg('circle', {cx: x(p.seq), cy: y(p.rtt), r: samples.length > 200 ? 2.5 : 4, fill: p.outcome === 'on_time' ? '#1a6fa8' : '#c4321c'})));
    art.onpointermove = e => { const box = art.getBoundingClientRect(), p = samples[Math.round(Math.max(0, Math.min(1, ((e.clientX - box.left) / box.width * W - L) / (W - L - R))) * n)]; if (p) tip(e, `Message ${p.seq + 1}\n${p.rtt === null ? '' : num(p.rtt, 1, ' ms, ')}${words(p.outcome)}`); };
    art.onpointerleave = () => tip();
    $('rtt').replaceChildren(art); text('rttRead', `Reply time in ms for each message. Blue: on time. Red: late${lost ? `, or no reply (${lost}, marked ×)` : ''}.`);
  }

  /* ---------- ESP32 B ---------- */
  let image = null; const signal = [];
  const asleep = d => !!d?.info && d.info.state === 'sleeping' && !d.awake && d.info.age_ms < d.info.sleep_ms + 15000;
  function station() {
    const d = status.device; $('noDevice').hidden = !!d; $('deviceWork').hidden = $('deviceSide').hidden = !d; if (!d) return;
    const i = d.info, state = !live || !i ? 'offline' : asleep(d) ? 'sleeping' : d.awake ? i.state : 'offline';
    if (i && live && d.awake && (signal.at(-1)?.up !== i.uptime_ms)) { signal.push({up: i.uptime_ms, v: i.rssi, at: Date.now()}); if (signal.length > 120) signal.shift(); }
    if (view !== 'device') return;
    text('power', {offline: 'Not reachable', sleeping: 'Asleep', awake: 'Awake', updating: 'Receiving firmware', sensor_failed: 'Sensor failed'}[state] || words(state));
    text('powerWhy', (!i ? 'No message received yet.' : state === 'sleeping' ? `Reason: ${words(i.reason)}. ${i.wakes_in_ms > 0 ? `Wakes in ${Math.ceil(Math.max(0, i.wakes_in_ms - age()) / 1000)} s.` : 'Waking and reconnecting.'}` : state === 'sensor_failed' ? 'It takes no new parts until the sensor is repaired.' : state === 'offline' ? 'It keeps trying to reconnect, resting between attempts.' : status.state === 'Idle' ? `Sleeps after ${Math.ceil(Math.max(0, i.idle_in_ms - age()) / 1000)} s without work.` : 'A batch is open, so it stays awake.') + (d.waiting_command ? ` “${words(d.waiting_command)}” will be delivered when it wakes.` : ''));
    const u = d.update, busy = ['sending', 'restarting'].includes(u.state), free = live && owns() && !busy;
    all('[data-dev]').forEach(b => { b.disabled = !free; });
    document.querySelector('[data-dev=sensor_fail]').hidden = i?.sensor === 'failed'; document.querySelector('[data-dev=sensor_repair]').hidden = i?.sensor !== 'failed';
    text('firmware', i ? 'Version ' + i.firmware : 'Unknown version'); text('slot', i ? `in memory slot ${i.slot}, ${i.confirmed ? 'confirmed working' : 'on trial'}` : '');
    $('install').disabled = !free || !image || !d.awake || status.state !== 'Idle'; $('ota').value = u.progress; $('ota').hidden = u.state === 'none';
    text('otaText', {none: 'The old version stays installed until the new one has connected to the gateway.', sending: `Sending over Wi-Fi: ${u.progress}%`, restarting: 'Sent. ESP32 B is restarting.', installed: `Updated from ${u.from} to ${u.to}.`, failed: `Not updated: ${u.error}. The old version is still running.`}[u.state]);
    text('cipher', `Messages between ESP32 B and the gateway are encrypted with ${d.encryption}. This is the start of the last one received:`); text('sample', d.sample ? d.sample + ' …' : 'Nothing received yet');
    $('deviceLog').replaceChildren(...d.events.slice(0, 40).map(e => el('li', null, e.text, el('small', null, e.age_ms < 60000 ? Math.floor(e.age_ms / 1000) + ' s ago' : Math.floor(e.age_ms / 60000) + ' min ago'))));
    text('rssi', i && d.awake ? `${i.rssi} dBm` : '');
    if (signal.length < 2) { $('signal').replaceChildren(el('p', {class: 'empty'}, 'Collecting readings…')); return; }
    const W = Math.max(260, $('signal').clientWidth - 2), H = 130, x = k => 44 + k / (signal.length - 1) * (W - 56), y = v => 10 + (Math.min(-20, Math.max(-95, v)) + 20) / -75 * (H - 26);
    $('signal').replaceChildren(svg('svg', {viewBox: `0 0 ${W} ${H}`, height: H, role: 'img', 'aria-label': 'Wi-Fi signal'}, ...[-30, -60, -90].flatMap(v => [svg('line', {x1: 44, x2: W - 12, y1: y(v), y2: y(v), stroke: '#d3d8d7'}), svg('text', {x: 36, y: y(v) + 4, 'text-anchor': 'end', class: 'dim'}, String(v))]), svg('polyline', {points: signal.map((p, k) => `${x(k)},${y(p.v)}`).join(' '), fill: 'none', stroke: '#1a6fa8', 'stroke-width': 2})));
  }

  /* ---------- History ---------- */
  let offset = 0, next = null, chosen = null;
  async function batches(at = 0) {
    try {
      const page = await link.json('/api/history?offset=' + at); offset = at; next = page.next_offset;
      $('batches').replaceChildren(...page.items.map(b => el('li', null, el('button', {type: 'button', 'data-id': b.batch.id, 'aria-current': String(b.batch.id === chosen), onclick: () => report(b.batch.id)}, b.batch.display_id, el('small', null, `${words(b.batch.outcome)}, ${b.counts.passed ?? '?'} PASS, ${b.counts.failed ?? '?'} FAIL`)))));
      $('newer').disabled = offset === 0; $('older').disabled = next === null;
      if (!page.items.length) $('batches').append(el('li', null, 'No saved batches yet.'));
    } catch (error) { $('batches').replaceChildren(el('li', null, 'History is not available: ' + error.message)); }
  }
  async function report(id) {
    chosen = id; all('#batches button').forEach(b => b.setAttribute('aria-current', String(b.dataset.id === id)));
    try {
      const r = await link.json('/api/history/' + encodeURIComponent(id)); if (chosen !== id) return;
      const c = r.counts, s = r.settings, ops = r.operations, at = (part, type) => ops.find(o => o.request?.part_id === part && o.request?.type === type), when = v => Number.isFinite(v) ? v : null;
      const rows = r.parts.map(p => { const make = span(at(p.part_id, 'PRODUCE')), check = span(at(p.part_id, 'INSPECT')); return {id: p.part_id, status: p.status, make, check, wait: make ? [make[1], check ? check[0] : make[1]] : null}; }).filter(v => v.make);
      const chart = el('div', {class: 'gantt'});
      const jobs = ops.filter(o => ['PRODUCE', 'INSPECT'].includes(o.request?.type)).sort((a, b) => a.request.part_id - b.request.part_id || (a.request.type < b.request.type) - (a.request.type > b.request.type));
      $('report').replaceChildren(el('div', {class: 'head'}, el('h2', null, `${r.batch.display_id}, ${words(r.batch.outcome)}`), el('a', {href: `/api/history/${encodeURIComponent(id)}?download=true`}, 'Download full record (JSON)')),
        el('p', null, `${c.inspected ?? '?'} of ${r.batch.target ?? '?'} parts inspected: ${c.passed ?? '?'} PASS, ${c.failed ?? '?'} FAIL.` + (s ? ` Last settings: production ${s.production_time_ms} ms, inspection ${s.inspection_time_ms} ms, N = ${s.N}, K = ${s.K}.` : '')), el('br'), chart, el('br'),
        el('div', {class: 'scroll'}, el('table', null, el('tr', null, ...['Part', 'Job', 'Result', 'Accepted after', 'Completed after', 'Sends', 'Job ID'].map(h => el('th', null, h))),
          ...jobs.map(o => { const e = o.evidence || {}, base = when(e.received_observed_at), off = v => when(v) !== null && base !== null ? Math.round((v - base) * 1000) + ' ms' : '–', res = o.recovered_result || o.result;
            return el('tr', null, el('td', null, o.request.part_id), el('td', null, o.request.type === 'PRODUCE' ? 'Production' : 'Inspection'), el('td', res?.verdict === 'FAIL' ? {class: 'failed'} : null, res?.verdict || words(o.phase).toLowerCase()), el('td', null, off(e.accepted_observed_at)), el('td', null, off(e.completed_observed_at)), el('td', null, e.request_attempts ?? '–'), el('td', null, el('code', null, o.id))); }))));
      gantt(chart, rows, false, () => {});
    } catch (error) { $('report').replaceChildren(el('p', null, 'This batch could not be opened: ' + error.message)); }
  }

  /* ---------- Page ---------- */
  function render() {
    frame(); controls(); if (!status) return; clock(); station();
    if (view === 'line') line(); if (view === 'bench') bench();
  }
  function open(name) {
    view = ['line', 'bench', 'device', 'history'].includes(name) ? name : 'line';
    for (const v of ['line', 'bench', 'device', 'history']) $(v).hidden = v !== view;
    all('nav [data-view]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.view === view)));
    if (location.hash !== '#' + view) history.replaceState(null, '', '#' + view);
    render(); if (view === 'history') batches(offset); if (view === 'bench') scatter();
  }
  const link = new GatewayConnection(location.origin, {operatorId: operator,
    onConnection(state, reason) { const was = live; live = state === 'live'; linkNote = reason || ''; if (live && !status) return; if (was !== live) render(); else frame(); },
    onSnapshot(s, meta) {
      status = s; receivedAt = performance.now();
      if (meta.initial) { rule(); if (view === 'history') batches(0); }
      s.command_results.forEach(finish); render();
    }});
  all('nav [data-view]').forEach(b => { b.onclick = () => open(b.dataset.view); });
  all('[data-cmd]').forEach(b => { b.type = 'button'; b.onclick = () => command(b.dataset.cmd); });
  all('[data-dev]').forEach(b => { b.onclick = () => device(b.dataset.dev, '{}', 'application/json'); });
  $('setup').onsubmit = e => { e.preventDefault(); command('start'); }; $('benchForm').onsubmit = e => { e.preventDefault(); command('benchmark_start'); };
  $('N').oninput = $('K').oninput = rule;
  $('preset').onchange = () => { const [p, i] = $('preset').value.split(','); if (i) { $('production_time_ms').value = p; $('inspection_time_ms').value = i; } };
  $('condition').onchange = () => { $('messages').min = $('condition').value === 'normal' ? 1 : 7; };
  $('image').onchange = e => { image = e.target.files[0] || null; text('imageName', image?.name || ''); render(); };
  $('install').onclick = () => device('update', image, 'application/octet-stream');
  $('newer').onclick = () => batches(Math.max(0, offset - 20)); $('older').onclick = () => { if (next !== null) batches(next); };
  $('profile').append(...profiles.map(([v, n]) => el('option', {value: v}, n))); $('metric').append(...metrics.map((m, i) => el('option', {value: i}, m[1])));
  $('profile').onchange = $('metric').onchange = $('metricRate').onchange = compare; compare(); rule();
  addEventListener('resize', () => { scatter(); if (status) render(); }); addEventListener('hashchange', () => open(location.hash.slice(1)));
  open(location.hash.slice(1)); link.connect();
  setInterval(() => { if (status && live) { clock(); if (view === 'line' && status.state === 'Running') { const rows = liveRows(); if (rows.length && !document.activeElement?.closest?.('.gantt')) gantt($('gantt'), rows, true); } } }, 100);
  setInterval(follow, 1500);
})();
