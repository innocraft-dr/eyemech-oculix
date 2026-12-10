'use strict';
(() => {
  const pending = new Map(), editing = new Set();
  let busy = false, timer = null;
  const groups = ['eyes', 'lids'];
  const blocked = () => document.hidden || document.body.classList.contains('advanced-open') || document.body.classList.contains('powering-off');
  const note = message => { $('main-speed-note').textContent = message; };

  async function pump() {
    if (blocked()) { discard(); return; }
    if (busy || !pending.size) return;
    busy = true;
    const [group, speed] = pending.entries().next().value;
    pending.delete(group);
    editing.add(group);
    try {
      const response = await fetch('/api/command', {method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Oculix-Token': token,
          'X-Oculix-Robot': window.oculixRobotToken?.() || ''},
        body: JSON.stringify({action: 'speed', group, speed}), signal: AbortSignal.timeout(3000)});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Nie zapisano prędkości');
      note('Zapisano w robocie. Prędkość obowiązuje także po ponownym włączeniu.');
    } catch (exc) {
      note(`Nie zapisano: ${exc.message}`);
      error(exc.message);
    } finally {
      if (!pending.has(group)) editing.delete(group);
      busy = false;
      await refresh();
      if (pending.size) pump();
    }
  }

  for (const group of groups) {
    const slider = $(`main-speed-${group}`);
    if (!slider) continue;
    function queue(immediate) {
      if (blocked() || slider.disabled) return;
      const speed = Number(slider.value);
      if (!Number.isInteger(speed) || speed < 5 || speed > 360) return;
      editing.add(group); pending.set(group, speed);
      $(`main-speed-${group}-value`).textContent = `${speed}°/s`;
      note('Zapisywanie prędkości…');
      clearTimeout(timer);
      if (immediate) pump(); else timer = setTimeout(pump, 150);
    }
    slider.addEventListener('input', () => queue(false));
    slider.addEventListener('change', () => queue(true));
  }

  document.addEventListener('oculix-status', event => {
    const {robot, servos, calibration_armed} = event.detail;
    if (!robot || !servos) return;
    for (const group of groups) {
      const slider = $(`main-speed-${group}`);
      if (!slider) continue;
      slider.disabled = !robot.available || calibration_armed || (robot.armed && !robot.owned);
      if (editing.has(group)) continue;
      const rates = Object.entries(servos).filter(([role]) => ['x', 'y'].includes(role) === (group === 'eyes')).map(([, servo]) => servo.speed);
      const minimum = Math.min(...rates), maximum = Math.max(...rates);
      slider.value = maximum;
      $(`main-speed-${group}-value`).textContent = minimum === maximum ? `${maximum}°/s` : `${minimum}–${maximum}°/s · osobno`;
    }
  });
  function discard() {
    pending.clear(); editing.clear(); clearTimeout(timer);
  }
  document.addEventListener('visibilitychange', () => { if (document.hidden) discard(); });
  window.addEventListener('pagehide', discard);
})();
