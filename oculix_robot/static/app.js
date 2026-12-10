'use strict';
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="oculix-token"]').content;
let state = null;
let dragging = false;
let toastTimer;
let streamRetry = 0;
const descriptions = {
  preview: 'Podgląd kamery. PWM serw wyłączone. Wybierz Ręczne lub Śledzenie, aby poruszyć robotem.',
  tracking: 'Robot wyprzedza ruch twarzy. Po jej zniknięciu krótko podąża za przewidywanym torem, w zapisanych zakresach serw.',
  manual: 'Suwaki poruszają oczami. Na wprost używa punktów zerowych, a Mrugnij — pozycji zamknięcia i otwarcia powiek.'
};

function error(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 6000);
}

async function command(action, values = {}) {
  if (document.body.classList.contains('powering-off')) return;
  if (window.oculixRobotCommand) return window.oculixRobotCommand(action, values);
  try {
    const response = await fetch('/api/command', {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-Oculix-Token': token},
      body: JSON.stringify({action, ...values}), signal: AbortSignal.timeout(5000)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Nie udało się wykonać polecenia.');
    await refresh();
  } catch (err) { error(err.message); }
}

function paint(data) {
  document.dispatchEvent(new CustomEvent('oculix-status', {detail: data}));
  if (document.body.classList.contains('powering-off')) return;
  state = data;
  const cam = data.camera;
  if ($('hardware-banner')) $('hardware-banner').textContent = data.hardware_uncertain ? 'Sprawdź zasilanie serw' : data.calibration_armed ? 'Kalibracja serwa aktywna' : data.robot?.armed ? 'Sterowanie robotem aktywne' : 'Podgląd · serwa wyłączone';
  if ($('backend-label')) $('backend-label').textContent = data.hardware_active ? 'Serwa aktywne' : 'Serwa wyłączone';
  if ($('backend-note')) $('backend-note').textContent = data.robot ? `Profil ${data.robot.profile_revision} · zakresy i prędkości z kalibracji` : 'Oczekiwanie na sterowanie sprzętem';
  $('connection').textContent = 'Połączono';
  $('connection').className = 'pill online';
  $('camera-dot').classList.toggle('online', cam.online);
  $('video-message').hidden = cam.online;
  $('video-message').textContent = cam.error || 'Oczekiwanie na kamerę…';
  $('resolution').textContent = cam.resolution.join(' × ');
  $('capture-fps').replaceChildren(document.createTextNode(cam.capture_fps.toFixed(1)), Object.assign(document.createElement('small'), {textContent: ' FPS'}));
  $('vision-fps').replaceChildren(document.createTextNode(cam.processing_fps.toFixed(1)), Object.assign(document.createElement('small'), {textContent: ' FPS'}));
  $('camera-device').textContent = cam.device;
  $('face-count').textContent = cam.face_count;
  const predicting = data.tracking_state === 'coasting';
  const acquiring = data.tracking_state === 'acquiring';
  const centering = data.tracking_state === 'centering';
  $('face-state').textContent = !cam.online ? 'Brak obrazu' : cam.attention ? 'Osoba patrzy w stronę robota' : data.face_detected ? 'Cel w polu widzenia' : predicting ? 'Podążam za ostatnim ruchem' : acquiring ? 'Potwierdzam wykrycie twarzy' : centering ? 'Wracam na wprost' : 'Szukam twarzy';
  $('face-badge').textContent = cam.attention ? 'UWAGA ROZMÓWCY' : data.face_detected ? 'TWARZ WYKRYTA' : predicting ? 'PRZEWIDUJĘ RUCH TWARZY' : acquiring ? 'SPRAWDZAM TWARZ' : centering ? 'POZYCJA BAZOWA' : 'SZUKAM TWARZY';
  $('mode-description').textContent = descriptions[data.mode];
  $('uptime').textContent = `Działa od ${Math.floor(data.uptime / 60)} min ${data.uptime % 60} s`;
  document.querySelectorAll('[data-mode]').forEach(button => button.classList.toggle('selected', button.dataset.mode === data.mode));
  const x = data.servos.x.angle, y = data.servos.y.angle;
  document.querySelectorAll('.iris').forEach(iris => { iris.style.transform = `translate(${-(x - data.servos.x.neutral) * 0.35}px, ${-(y - data.servos.y.neutral) * 0.25}px)`; });
  document.querySelector('.eyes').classList.toggle('blinking', data.blinking);
  $('mirror').setAttribute('aria-pressed', String(cam.mirror));
  if (!dragging) {
    for (const axis of ['x', 'y']) { $(`gaze-${axis}`).min = data.servos[axis].min; $(`gaze-${axis}`).max = data.servos[axis].max; $(`gaze-${axis}`).dir = data.servos[axis].inverted ? 'rtl' : 'ltr'; }
    $('gaze-x').value = x; $('gaze-y').value = y;
    $('value-x').textContent = `${x.toFixed(1)}°`; $('value-y').textContent = `${y.toFixed(1)}°`;
  }
  for (const [name, servo] of Object.entries(data.servos)) {
    let cell = document.getElementById(`channel-${name}`);
    if (!cell) {
      cell = document.createElement('div'); cell.className = 'channel'; cell.id = `channel-${name}`;
      const label = Object.assign(document.createElement('span'), {className: 'channel-name', textContent: servo.label});
      const value = Object.assign(document.createElement('span'), {className: 'channel-value'});
      const bar = Object.assign(document.createElement('div'), {className: 'channel-bar'});
      bar.append(document.createElement('i')); cell.append(label, value, bar); $('channels').append(cell);
    }
    cell.querySelector('.channel-value').replaceChildren(document.createTextNode(`${servo.angle.toFixed(1)}°`), Object.assign(document.createElement('small'), {textContent: `CH ${servo.channel}`}));
    const fraction = (servo.angle - servo.min) / Math.max(1, servo.max - servo.min);
    cell.querySelector('.channel-bar i').style.width = `${Math.max(0, Math.min(100, fraction * 100))}%`;
  }
}

async function refresh() {
  if (document.body.classList.contains('powering-off')) return;
  try {
    const response = await fetch('/api/status', {headers: {'X-Oculix-Robot': window.oculixRobotToken?.() || ''}, signal: AbortSignal.timeout(4000)});
    if (!response.ok) throw new Error('Brak odpowiedzi');
    paint(await response.json());
  } catch (err) {
    if (document.body.classList.contains('powering-off')) return;
    $('connection').textContent = 'Brak połączenia'; $('connection').className = 'pill';
    $('video-message').hidden = false; $('video-message').textContent = 'Utracono połączenie z robotem. Ponawiam…';
  }
}

document.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => command('mode', {mode: button.dataset.mode})));
$('center').addEventListener('click', () => command('center'));
$('blink').addEventListener('click', () => command('blink'));
$('stop').addEventListener('click', () => command('mode', {mode: 'preview'}));
$('rotate').addEventListener('click', () => state && command('orientation', {rotation: (state.camera.rotation + 90) % 360, mirror: state.camera.mirror}));
$('mirror').addEventListener('click', () => state && command('orientation', {rotation: state.camera.rotation, mirror: !state.camera.mirror}));
for (const axis of ['x', 'y']) {
  const slider = $(`gaze-${axis}`);
  slider.addEventListener('input', () => { dragging = true; $(`value-${axis}`).textContent = `${slider.value}°`; command('gaze', {x: Number($('gaze-x').value), y: Number($('gaze-y').value)}); });
  slider.addEventListener('change', async () => {
    await command('gaze', {x: Number($('gaze-x').value), y: Number($('gaze-y').value)});
    dragging = false;
  });
}
$('video').addEventListener('error', () => {
  clearTimeout(streamRetry);
  streamRetry = setTimeout(() => { if (!document.body.classList.contains('advanced-open') && !document.body.classList.contains('powering-off')) $('video').src = `/video?t=${Date.now()}`; }, 3000);
});
async function poll() { await refresh(); setTimeout(poll, 200); }
poll();
