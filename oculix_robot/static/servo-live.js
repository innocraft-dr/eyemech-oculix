'use strict';
(() => {
  let visible = false, operator = '', hardware = null, draft = null, dirty = false;
  let channel = 0, epoch = 0, busy = false, saving = false, queued = null, stopping = null;
  const fields = {min: 'adv-min', max: 'adv-max', zero: 'adv-point-zero', open: 'adv-open', closed: 'adv-closed'};
  const clone = value => JSON.parse(JSON.stringify(value));
  const selected = () => draft?.channels[String(channel)];
  const poweringOff = () => document.body.classList.contains('powering-off');
  const markDirty = () => { dirty = true; $('adv-dirty').textContent = 'Niezapisane zmiany'; };
  const showError = message => { $('adv-error').textContent = message; $('adv-error').hidden = !message; };
  const validRange = () => selected() && Number.isInteger(selected().min) && Number.isInteger(selected().max)
    && selected().min >= 0 && selected().max <= 180 && selected().min < selected().max;
  const clamp = value => Math.max(selected().min, Math.min(selected().max, value));

  async function requestAction(action, values = {}, owner = operator) {
    const response = await fetch('/api/advanced', {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Oculix-Token': token, 'X-Oculix-Operator': owner},
      body: JSON.stringify({action, ...values}), signal: AbortSignal.timeout(3000)});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Nie udało się wykonać polecenia');
    return result;
  }

  function setTarget(value) {
    $('adv-target').value = value;
    $('adv-target-number').value = value;
    $('adv-target-value').textContent = `${value}°`;
  }

  function syncRange() {
    const valid = validRange();
    $('adv-range-error').hidden = Boolean(valid);
    if (!valid) { paint(); return; }
    for (const id of ['adv-target', 'adv-target-number']) {
      $(id).min = selected().min; $(id).max = selected().max;
    }
    $('adv-target').dir = selected().inverted ? 'rtl' : 'ltr';
    setTarget(clamp(Number($('adv-target-number').value) || 0));
    paint();
  }

  function fillSettings() {
    if (!draft) return;
    if ($('adv-points-panel')) {
      const role = Object.entries(draft.mapping).find(([, value]) => value === channel)?.[0];
      $('adv-points-panel').open = Boolean(role && !['x', 'y'].includes(role));
    }
    for (const [key, id] of Object.entries(fields)) $(id).value = selected()[key];
    $('adv-inverted').checked = selected().inverted;
    if ($('adv-speed')) {
      $('adv-speed').value = selected().speed ?? 30;
      $('adv-speed-value').textContent = `${selected().speed ?? 30}°/s`;
    }
    syncRange();
    setTarget(clamp(hardware.last_commanded[String(channel)] ?? selected().zero));
  }

  function mappingForm() {
    $('adv-mapping').replaceChildren();
    for (const [role, label] of Object.entries(hardware.roles)) {
      const row = document.createElement('label'); row.textContent = label;
      const select = document.createElement('select'); select.dataset.role = role;
      for (let i = 0; i < 16; i++) select.add(new Option(`Kanał ${i}`, String(i)));
      select.value = draft.mapping[role];
      select.addEventListener('change', () => { draft.mapping[role] = Number(select.value); markDirty(); paint(); });
      row.append(select); $('adv-mapping').append(row);
    }
  }

  function loadProfile() {
    draft = clone(hardware.profile); dirty = false;
    $('adv-dirty').textContent = `Zapisano w robocie · wersja ${draft.revision}`;
    mappingForm(); fillSettings();
  }

  function paint() {
    if (!hardware || !draft) return;
    const owns = hardware.owned && operator !== '' && hardware.channel === channel;
    const other = hardware.armed && !owns;
    const last = hardware.last_commanded[String(channel)];
    $('adv-angle').textContent = last === null ? '—' : `${last}°`;
    const role = Object.entries(draft.mapping).find(([, value]) => value === channel);
    $('adv-role').textContent = role ? hardware.roles[role[0]] : 'Kanał nieprzypisany';
    if ($('adv-points-title')) {
      const axis = role && ['x', 'y'].includes(role[0]), lid = role && !axis;
      $('adv-points-title').textContent = axis ? 'Pozycja na wprost i kierunek' : lid ? 'Otwarcie, zamknięcie i kierunek powieki' : 'Punkty i kierunek';
      $('adv-zero-field').hidden = Boolean(lid); $('adv-zero').hidden = Boolean(lid);
      $('adv-open-field').hidden = Boolean(axis); $('adv-closed-field').hidden = Boolean(axis);
      $('adv-direction-label').textContent = axis ? 'Odwróć suwak i kierunek śledzenia tej osi' : 'Odwróć kierunek suwaka';
      $('adv-points-help').textContent = axis
        ? 'Zero to kąt, przy którym oczy patrzą na wprost. Używa go przycisk „Na wprost” w sterowaniu głównym. Kierunek zmienia stronę suwaka i korekty śledzenia.'
        : `Ustaw suwakiem otwartą powiekę i kliknij „To jest otwarcie”. Następnie ustaw zamkniętą i kliknij „To jest zamknięcie”. Na końcu „Zapisz do robota”.${selected().open === selected().closed ? ' Obecnie oba punkty są identyczne — ta powieka nie mrugnie.' : ''}`;
    }
    const states = {off: 'PWM: zwolnione', on: 'PWM: aktywne', unknown: 'PWM: sprawdź serwo', not_checked: 'PWM: nie sprawdzono'};
    $('adv-pwm').textContent = states[hardware.output];
    $('adv-pwm').className = `pill ${hardware.output === 'on' ? 'online' : ''}`;
    $('adv-status').textContent = other ? 'INNA KARTA STERUJE' : hardware.sweeping ? 'TEST MIN ↔ MAX' : owns ? 'STEROWANIE NA ŻYWO' : 'GOTOWE';
    $('adv-test').textContent = owns && hardware.sweeping ? 'Zatrzymaj test' : 'Test min ↔ max';
    const disabled = saving || Boolean(stopping) || other || !validRange() || hardware.shutting_down;
    for (const id of ['adv-target', 'adv-target-number', 'adv-go-min', 'adv-go-max', 'adv-test', 'adv-zero']) $(id).disabled = disabled;
    if ($('adv-speed')) $('adv-speed').disabled = saving || Boolean(stopping) || other || hardware.shutting_down;
    $('adv-channel').disabled = saving || Boolean(stopping);
    $('adv-save').disabled = saving || Boolean(stopping) || other || !validRange();
    $('adv-reload').disabled = saving || Boolean(stopping);
    document.querySelectorAll('[data-mark]').forEach(button => { button.disabled = last === null || saving; });
  }

  async function stopControl(global = false) {
    if (stopping) return stopping;
    ++epoch; queued = null;
    const previous = operator;
    operator = '';
    stopping = (async () => {
      try {
        if ((global || previous) && !poweringOff()) {
          const result = await requestAction(global ? 'stop' : 'release', {}, previous);
          hardware = result.state;
          if (hardware.error) throw new Error(hardware.error);
        }
        return true;
      } catch (exc) { showError(exc.message); return false; }
    })();
    paint();
    try { return await stopping; }
    finally { stopping = null; paint(); }
  }

  function queueMotion(action, angle) {
    if (!visible || document.hidden || poweringOff() || saving || stopping || !validRange()) return;
    if (!Number.isInteger(angle) || angle < selected().min || angle > selected().max) {
      showError('Pozycja musi mieścić się pomiędzy min i max.'); return;
    }
    setTarget(angle);
    queued = {action, angle, min: selected().min, max: selected().max, channel, epoch};
    pump();
  }

  async function pump() {
    if (busy || !queued || stopping || saving || poweringOff()) return;
    busy = true;
    let job = queued; queued = null;
    try {
      if (job.action === 'speed' && !operator) return;
      if (!operator) {
        const armed = await requestAction('arm', {channel: job.channel, present: true, live: true}, '');
        if (job.epoch !== epoch) {
          // Release a late response by its own token, never a different session.
          await requestAction('release', {}, armed.operator);
          return;
        }
        operator = armed.operator; hardware = armed.state;
      }
      if (job.epoch !== epoch) return;
      if (queued && queued.epoch === epoch) { job = queued; queued = null; }
      const values = job.action === 'speed' ? {speed: selected().speed}
        : {angle: job.angle, min: job.min, max: job.max, speed: selected().speed};
      const result = await requestAction(job.action, values);
      if (job.epoch !== epoch) return;
      hardware = result.state;
      showError(hardware.error || '');
    } catch (exc) {
      if (job.epoch === epoch) { showError(exc.message); await stopControl(); }
    } finally {
      busy = false; paint();
      if (queued) setTimeout(pump, 50);
    }
  }

  async function refreshAdvanced() {
    if (poweringOff() || busy || stopping || saving) return;
    const generation = epoch, requestedOperator = operator;
    try {
      const response = await fetch('/api/advanced', {headers: {'X-Oculix-Operator': requestedOperator}, signal: AbortSignal.timeout(3000)});
      const result = await response.json();
      if (generation !== epoch || requestedOperator !== operator || busy || stopping || saving) return;
      if (!response.ok) throw new Error(result.error || 'Brak odpowiedzi kalibracji');
      hardware = result;
      if (!hardware.owned) operator = '';
      if (!draft || (!dirty && draft.revision !== hardware.profile.revision)) loadProfile();
      if (hardware.error) showError(hardware.error);
      if (hardware.owned && hardware.sweeping && !queued && hardware.reference !== null) setTarget(hardware.reference);
      paint();
    } catch (exc) { showError(`Brak połączenia: ${exc.message}`); }
  }

  function editLimits() {
    stopControl();
    for (const key of ['min', 'max']) selected()[key] = $(fields[key]).value === '' ? NaN : Number($(fields[key]).value);
    if (validRange()) {
      for (const key of ['zero', 'open', 'closed']) {
        selected()[key] = clamp(selected()[key]); $(fields[key]).value = selected()[key];
      }
      selected().verified = false;
    }
    markDirty(); syncRange();
  }

  $('advanced-toggle').addEventListener('click', async () => {
    if (!visible && window.oculixReleaseRobot && !await window.oculixReleaseRobot()) return;
    if (visible) await stopControl();
    visible = !visible;
    document.body.classList.toggle('advanced-open', visible);
    $('advanced-panel').hidden = !visible;
    $('advanced-toggle').textContent = visible ? 'Wróć do podglądu' : 'Tryb zaawansowany';
    $('advanced-toggle').setAttribute('aria-expanded', String(visible));
    $(visible ? 'video' : 'adv-video').removeAttribute('src');
    $(visible ? 'adv-video' : 'video').src = `/video?t=${Date.now()}`;
    if (visible) await refreshAdvanced();
  });
  for (let i = 0; i < 16; i++) $('adv-channel').add(new Option(`Kanał ${i}`, String(i)));
  $('adv-channel').addEventListener('change', async () => {
    const next = Number($('adv-channel').value);
    await stopControl(); channel = next; fillSettings(); paint();
  });
  for (const key of ['min', 'max']) $(fields[key]).addEventListener('input', editLimits);
  for (const key of ['zero', 'open', 'closed']) $(fields[key]).addEventListener('input', () => {
    selected()[key] = $(fields[key]).value === '' ? NaN : Number($(fields[key]).value); markDirty();
  });
  $('adv-inverted').addEventListener('change', () => { selected().inverted = $('adv-inverted').checked; markDirty(); syncRange(); });
  $('adv-speed')?.addEventListener('input', () => {
    if (!draft || saving || stopping || poweringOff()) return;
    const speed = Number($('adv-speed').value);
    if (!Number.isInteger(speed) || speed < 5 || speed > 360) return;
    selected().speed = speed;
    $('adv-speed-value').textContent = `${speed}°/s`;
    markDirty();
    // Changing speed at rest never arms or moves a servo. Motion jobs read
    // the latest value just before sending; speed-only updates keep the target.
    if (operator) {
      if (!queued) queued = {action: 'speed', channel, epoch};
      pump();
    }
  });
  $('adv-target').addEventListener('input', () => queueMotion('live_move', Number($('adv-target').value)));
  $('adv-target-number').addEventListener('change', () => queueMotion('live_move', Number($('adv-target-number').value)));
  $('adv-go-min').addEventListener('click', () => queueMotion('live_move', selected().min));
  $('adv-go-max').addEventListener('click', () => queueMotion('live_move', selected().max));
  $('adv-zero').addEventListener('click', () => queueMotion('live_move', selected().zero));
  $('adv-test').addEventListener('click', () => hardware?.owned && hardware.sweeping ? stopControl() : queueMotion('sweep', Number($('adv-target').value)));
  $('adv-stop').addEventListener('click', async () => { if (await stopControl(true)) showError(''); });
  document.querySelectorAll('[data-mark]').forEach(button => button.addEventListener('click', () => {
    const point = button.dataset.mark, angle = hardware.last_commanded[String(channel)];
    if (angle === null) return;
    selected()[point] = angle; $(fields[point]).value = angle;
    if (point === 'min' || point === 'max') editLimits(); else markDirty();
  }));
  $('adv-save').addEventListener('click', async () => {
    if (saving || !validRange()) return;
    saving = true; paint();
    try {
      if (!await stopControl()) return;
      const result = await requestAction('save', {profile: clone(draft)}, '');
      hardware = result.state; loadProfile(); showError(''); await refresh();
    } catch (exc) { showError(exc.message); }
    finally { saving = false; paint(); }
  });
  $('adv-reload').addEventListener('click', async () => {
    if (!await stopControl()) return;
    await refreshAdvanced(); if (hardware) { loadProfile(); paint(); showError(''); }
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) stopControl(); });
  window.addEventListener('pagehide', () => {
    ++epoch; queued = null;
    if (operator && !poweringOff()) fetch('/api/advanced', {method: 'POST', keepalive: true,
      headers: {'Content-Type': 'application/json', 'X-Oculix-Token': token, 'X-Oculix-Operator': operator}, body: JSON.stringify({action: 'release'})}).catch(() => {});
    operator = '';
  });
  $('adv-video').addEventListener('error', () => { setTimeout(() => { if (visible && !poweringOff()) $('adv-video').src = `/video?t=${Date.now()}`; }, 3000); });
  async function pollAdvanced() { if (visible) await refreshAdvanced(); setTimeout(pollAdvanced, 350); }
  async function heartbeat() {
    const owner = operator, generation = epoch;
    if (visible && !document.hidden && owner && !stopping && !poweringOff()) {
      try { await requestAction('heartbeat', {}, owner); }
      catch (exc) { if (generation === epoch && owner === operator) { showError(exc.message); await stopControl(); } }
    }
    setTimeout(heartbeat, 800);
  }
  pollAdvanced(); heartbeat();
})();
