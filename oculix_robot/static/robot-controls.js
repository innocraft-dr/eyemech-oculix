'use strict';
(() => {
  let owner = '', epoch = 0, queued = null, busy = false, releasing = null;
  const blocked = () => document.hidden || document.body.classList.contains('advanced-open') || document.body.classList.contains('powering-off');
  window.oculixRobotToken = () => owner;

  async function send(action, values = {}, operator = owner) {
    const response = await fetch('/api/command', {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Oculix-Token': token, 'X-Oculix-Robot': operator},
      body: JSON.stringify({action, ...values}), signal: AbortSignal.timeout(3000)});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Nie udało się sterować robotem');
    return result;
  }

  async function release(global = false) {
    if (releasing) return releasing;
    ++epoch; queued = null;
    const previous = owner; owner = '';
    releasing = (async () => {
      try {
        if (!document.body.classList.contains('powering-off') && (previous || global)) {
          await send(global ? 'mode' : 'release', global ? {mode: 'preview'} : {}, previous);
        }
        return true;
      } catch (exc) { error(exc.message); return false; }
    })();
    try { return await releasing; }
    finally { releasing = null; }
  }
  window.oculixReleaseRobot = () => release();

  async function pump() {
    if (busy || !queued || releasing || blocked()) return;
    busy = true;
    let job = queued; queued = null;
    try {
      if (!owner) {
        const armed = await send('arm', {}, '');
        if (job.epoch !== epoch || blocked()) {
          await send('release', {}, armed.operator); return;
        }
        owner = armed.operator;
      }
      if (job.epoch !== epoch || blocked()) return;
      if (queued && queued.epoch === epoch) { job = queued; queued = null; }
      await send(job.action, job.values);
      if (job.epoch === epoch) await refresh();
    } catch (exc) {
      if (job.epoch === epoch) { error(exc.message); await release(); }
    } finally {
      busy = false;
      if (queued) setTimeout(pump, 50);
    }
  }

  window.oculixRobotCommand = async (action, values = {}) => {
    if (action === 'mode' && values.mode === 'preview') { await release(true); await refresh(); return; }
    if (blocked()) return;
    if (action === 'orientation') {
      if (!await release()) return;
      try { await send(action, values); await refresh(); }
      catch (exc) { error(exc.message); }
      return;
    }
    queued = {action, values, epoch};
    await pump();
  };

  document.addEventListener('oculix-status', event => {
    const state = event.detail, robot = state.robot;
    if (!robot) return;
    if (owner && !robot.owned && !busy && !releasing) { owner = ''; ++epoch; queued = null; }
    const unavailable = !robot.available || (robot.armed && !robot.owned) || state.calibration_armed;
    for (const id of ['gaze-x', 'gaze-y', 'center', 'blink']) $(id).disabled = unavailable;
    document.querySelectorAll('[data-mode]').forEach(button => { button.disabled = button.dataset.mode !== 'preview' && unavailable; });
    if ($('main-calibration-note')) {
      const missing = robot.unchanging_lids || [];
      $('main-calibration-note').hidden = !missing.length;
      $('main-calibration-note').textContent = `Te powieki mają identyczne otwarcie i zamknięcie: ${missing.join(', ')}. Ustaw dwa różne punkty w trybie zaawansowanym, aby mrugały.`;
    }
    if ($('main-control-note')) $('main-control-note').textContent = robot.error || (!robot.available
      ? 'Najpierw zapisz zakresy i przypisania w trybie zaawansowanym.'
      : state.calibration_armed ? 'Trwa kalibracja pojedynczego serwa. Zakończ ją przed sterowaniem głównym.'
      : robot.armed && !robot.owned ? 'Inna karta steruje robotem. Stop jest zawsze dostępny.'
      : `Zapisany profil: ${robot.profile_revision}. Ręczne i Śledzenie sterują prawdziwymi serwami; Podgląd i Stop wyłączają PWM.`);
  });

  document.addEventListener('visibilitychange', () => { if (document.hidden) release(); });
  window.addEventListener('pagehide', () => {
    ++epoch; queued = null;
    if (owner && !document.body.classList.contains('powering-off')) fetch('/api/command', {
      method: 'POST', keepalive: true, headers: {'Content-Type': 'application/json', 'X-Oculix-Token': token, 'X-Oculix-Robot': owner},
      body: JSON.stringify({action: 'release'})}).catch(() => {});
    owner = '';
  });
  async function heartbeat() {
    const operator = owner, generation = epoch;
    if (operator && !releasing && !blocked()) {
      try { await send('heartbeat', {}, operator); }
      catch (exc) { if (generation === epoch && operator === owner) { error(exc.message); await release(); } }
    }
    setTimeout(heartbeat, 800);
  }
  heartbeat();
})();
