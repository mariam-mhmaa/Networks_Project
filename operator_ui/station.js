'use strict';
/* Bonus panel. Reads the same live snapshot as app.js; never invents a value. */
(() => {
  const section = document.createElement('section');
  section.className = 'panel care';
  section.innerHTML = `
  <div class="heading"><div><div class="eyebrow" style="margin-bottom:8px">LOOKING AFTER QUALITY BUDDY</div><h2>Naps, secrets and new tricks</h2></div><span class="care-note" id="careNote" role="status"></span></div>
  <div class="care-grid" id="careCards">
    <div class="care-card"><h3>Power</h3><div class="care-buddy" id="buddy"><span class="zzz">z Z</span><div class="body"><span class="eye"></span><span class="eye"></span></div></div>
      <div class="care-big" id="careState">—</div><p id="careWhy"></p>
      <div class="care-actions"><button data-do="stay_awake">Wake up</button><button data-do="sleep">Nap now</button><button data-do="sensor_fail">Break the sensor</button><button data-do="sensor_repair">Fix the sensor</button></div></div>
    <div class="care-card"><h3>Secure link</h3><div class="care-route"><span>ESP32 B</span><i>→</i><span id="careHotspot">Hotspot ?</span><i id="careHopArrow">→</i><span class="hop" id="careHop">Relay</span><i>→</i><span>Gateway</span></div>
      <div class="care-big" id="careLink">—</div><p>What someone listening on the network sees:</p><code id="careSample">—</code></div>
    <div class="care-card"><h3>Firmware</h3><div class="care-big" id="careFirmware">—</div><p id="careSlot"></p>
      <div class="care-bar" role="progressbar" aria-label="Wireless update" aria-valuemin="0" aria-valuemax="100" id="careProgress"><div></div></div><p id="careUpdate"></p>
      <div class="care-actions"><label class="file">Choose firmware file<input id="careFile" type="file" accept=".bin" hidden></label><button id="careInstall" disabled>Install over Wi-Fi</button></div></div>
  </div>
  <div class="care-lower"><div class="care-card care-chart"><h3>Batch pace</h3><div class="care-legend"><span><i style="background:#1f7bb0"></i>Made</span><span><i style="background:#c8561b"></i>Checked</span></div><svg id="paceChart" viewBox="0 0 640 190" preserveAspectRatio="none" role="img" aria-label="Toys made and checked over time"></svg><div class="care-tip" id="paceTip" hidden></div><p id="paceText"></p></div>
  <div class="care-card" id="careDiary"><h3>Diary</h3><ul class="care-log" id="careLog"></ul></div></div>
  <dialog id="toyDialog"><h2></h2><dl></dl><form method="dialog"><button>Close</button></form></dialog>`;
  document.querySelector('.layout').after(section);
  const $ = id => document.getElementById(id);
  const words = value => String(value || '').replace(/_/g, ' ');
  const seconds = value => Math.ceil(value / 1000) + ' s';
  let note = '', image = null;

  async function send(path, body, type) {
    try {
      const reply = await fetch(connection.base + '/api/station/' + path, {method: 'POST', body, headers: {'Content-Type': type, 'X-Operator-Id': operatorId}});
      note = reply.ok ? '' : (await reply.json()).error;
    } catch { note = 'The gateway did not answer.'; }
  }
  section.querySelectorAll('[data-do]').forEach(button => button.onclick = () => send(button.dataset.do, '{}', 'application/json'));
  $('careFile').onchange = event => { image = event.target.files[0] || null; note = image ? `Chosen: ${image.name}` : ''; };
  $('careInstall').onclick = () => send('update', image, 'application/octet-stream');

  function care(device) {
    $('careCards').hidden = $('careDiary').hidden = !device;
    $('careCards').style.display = $('careDiary').style.display = device ? '' : 'none';
    if (!device) return;
    const info = device.info, napping = info?.state === 'sleeping' && info.wakes_in_ms + 15000 > 0 && !device.awake;
    const state = !live || !info ? 'offline' : napping ? 'sleeping' : device.awake ? info.state : 'offline';
    $('buddy').dataset.state = state;
    $('careState').textContent = {offline: 'Not reachable', sleeping: 'Asleep', awake: 'Awake', updating: 'Updating', sensor_failed: 'Sensor failed'}[state];
    $('careWhy').textContent = !info ? 'Waiting for its first message.' : state === 'sleeping' ? `Because of ${words(info.reason)}. ${info.wakes_in_ms ? 'Wakes in ' + seconds(info.wakes_in_ms) : 'Waking and reconnecting…'}`
      : state === 'offline' ? 'It retries by itself, with rests in between.' : state === 'sensor_failed' ? 'It takes no work and rests until the sensor is fixed.'
      : status.state === 'Idle' ? `Naps after ${seconds(info.idle_in_ms)} without work.` : 'A batch is open, so it stays awake.';
    if (device.waiting_command) $('careWhy').textContent += ` Your request (${words(device.waiting_command)}) is delivered at its next wake-up.`;
    const free = live && status.operator.controller_id === operatorId, busy = ['sending', 'restarting'].includes(device.update.state);
    section.querySelectorAll('[data-do]').forEach(button => button.disabled = !free || busy);
    section.querySelector('[data-do=sensor_fail]').hidden = info?.sensor === 'failed';
    section.querySelector('[data-do=sensor_repair]').hidden = info?.sensor !== 'failed';
    const away = info?.network === 'B';
    $('careHotspot').textContent = info ? `Hotspot ${away ? '2 (away)' : '1 (home)'}` : 'Hotspot ?';
    $('careHop').hidden = $('careHopArrow').hidden = !away;
    $('careLink').textContent = '🔒 ' + device.encryption; $('careSample').textContent = device.sample ? device.sample + ' …' : 'Nothing received yet';
    $('careFirmware').textContent = info ? 'v' + info.firmware : '—';
    $('careSlot').textContent = info ? `Running from ${info.slot}${info.confirmed ? ', confirmed working' : ', on trial'}. Signal ${info.rssi} dBm.` : '';
    const u = device.update;
    $('careProgress').firstElementChild.style.width = u.progress + '%'; $('careProgress').setAttribute('aria-valuenow', u.progress);
    $('careUpdate').textContent = {none: 'No update sent in this session.', sending: `Sending over Wi-Fi: ${u.progress}%`, restarting: 'Sent. B is restarting into it.', installed: `Updated ${u.from} → ${u.to} without a cable.`, failed: `Not updated: ${u.error}. The old firmware is still running.`}[u.state];
    $('careInstall').disabled = !free || busy || !image || !device.awake || status.state !== 'Idle';
    $('careLog').replaceChildren(...device.events.slice(0, 20).map(e => {
      const li = document.createElement('li'), when = document.createElement('small');
      li.textContent = e.text; const s = Math.floor(e.age_ms / 1000);
      when.textContent = s < 60 ? `${s} s ago` : `${Math.floor(s / 60)} min ago`; li.append(when); return li;
    }));
  }

  /* Pace chart: exact counters, recorded while this screen is open. */
  let points = [], chartBatch = null, hover = null;
  const W = 640, H = 190, L = 30, R = 14, T = 12, B = 24;
  function pace() {
    const batch = status?.batch;
    if (!batch?.id) { $('paceChart').replaceChildren(); $('paceText').textContent = 'Start a batch to draw its pace.'; return; }
    if (batch.id !== chartBatch) { chartBatch = batch.id; points = []; }
    const last = points.at(-1), made = status.counts.produced, checked = status.counts.inspected;
    if (live && (!last || batch.elapsed_ms > last.t)) {
      if (last && points.length > 1 && last.made === made && last.checked === checked && points.at(-2).made === made && points.at(-2).checked === checked) last.t = batch.elapsed_ms;
      else points.push({t: batch.elapsed_ms, made, checked});
    }
    if (!points.length) return;
    const from = points[0].t, end = Math.max(from + 1000, points.at(-1).t), x = t => L + (t - from) / (end - from) * (W - L - R), y = n => H - B - n / batch.target * (H - T - B);
    const step = key => points.map((p, i) => (i ? `H${x(p.t).toFixed(1)}V` : `M${x(p.t).toFixed(1)} `) + y(p[key]).toFixed(1)).join('');
    const ticks = [...new Set([0, Math.round(batch.target / 2), batch.target])];
    let art = ticks.map(n => `<line x1="${L}" x2="${W - R}" y1="${y(n)}" y2="${y(n)}" stroke="#e3d9c4"/><text x="${L - 6}" y="${y(n) + 4}" text-anchor="end">${n}</text>`).join('') +
      `<text x="${L}" y="${H - 6}">${seconds(from)}</text><text x="${W - R}" y="${H - 6}" text-anchor="end">${seconds(end)}</text>` +
      `<path d="${step('made')}" fill="none" stroke="#1f7bb0" stroke-width="2"/><path d="${step('checked')}" fill="none" stroke="#c8561b" stroke-width="2"/>`;
    if (hover !== null) {
      const t = from + Math.max(0, Math.min(1, (hover - L) / (W - L - R))) * (end - from), p = points.findLast(q => q.t <= t) || points[0];
      art += `<line x1="${x(t)}" x2="${x(t)}" y1="${T}" y2="${H - B}" stroke="#5e442e"/><circle cx="${x(t)}" cy="${y(p.made)}" r="4" fill="#1f7bb0" stroke="#fffdf5" stroke-width="2"/><circle cx="${x(t)}" cy="${y(p.checked)}" r="4" fill="#c8561b" stroke="#fffdf5" stroke-width="2"/>`;
      $('paceTip').textContent = `After ${seconds(t)}\nMade ${p.made} · Checked ${p.checked}`;
      const share = x(t) / W; $('paceTip').style.cssText = `top:70px;${share > .6 ? `right:${(1 - share) * 100 + 3}%` : `left:${share * 100 + 3}%`}`;
    }
    $('paceTip').hidden = hover === null;
    $('paceChart').innerHTML = art;
    const minutes = (points.at(-1).t - from) / 60000, rate = (checked - points[0].checked) / minutes;
    $('paceText').textContent = `${made} made and ${checked} checked of ${batch.target}` + (minutes > .05 && rate > 0 ? ` · ${rate.toFixed(1)} checked per minute` : '');
  }
  $('paceChart').onpointermove = e => { const box = $('paceChart').getBoundingClientRect(); hover = (e.clientX - box.left) / box.width * W; pace(); };
  $('paceChart').onpointerleave = () => { hover = null; pace(); };

  /* Click a toy to see its story. */
  document.getElementById('parts').addEventListener('click', event => {
    const part = status?.parts.find(p => String(p.part_id) === event.target.closest('.toy-card')?.dataset.id);
    if (!part) return;
    const check = part.inspection_result?.result, rule = check?.settings, dialog = $('toyDialog');
    dialog.querySelector('h2').textContent = 'Toy ' + part.part_id;
    const rows = [['Status', words(part.status)], ['Making took', part.production_result?.result ? part.production_result.result.elapsed_ms + ' ms' : '—'], ['Checking took', check ? check.elapsed_ms + ' ms' : '—'],
      ['Rule', rule ? `(${part.part_id} + ${rule.K}) mod ${rule.N} = ${(((part.part_id + rule.K) % rule.N) + rule.N) % rule.N}` : 'not checked yet'], ['Verdict', check?.verdict || '—']];
    dialog.querySelector('dl').replaceChildren(...rows.flatMap(([k, v]) => { const dt = document.createElement('dt'), dd = document.createElement('dd'); dt.textContent = k; dd.textContent = v; return [dt, dd]; }));
    dialog.showModal();
  });
  setInterval(() => { if (status) { care(status.device); pace(); } $('careNote').textContent = note; }, 250);
})();
