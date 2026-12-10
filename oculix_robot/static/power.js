'use strict';
(() => {
  const dialog = $('power-dialog');
  if (!dialog) return;
  let sending = false;
  const shuttingDown = () => document.body.classList.contains('powering-off');

  function showShutdown() {
    if (shuttingDown()) return;
    document.body.classList.add('powering-off');
    document.querySelector('main').inert = true;
    clearTimeout(streamRetry);
    for (const id of ['video', 'adv-video']) $(id).removeAttribute('src');
    $('connection').textContent = 'Wyłączanie…';
    $('power-title').textContent = 'Wyłączanie Raspberry Pi…';
    $('power-description').hidden = true;
    $('power-error').hidden = true;
    $('power-progress').textContent = 'PWM serw wyłączone. Polecenie zamknięcia systemu zostało przyjęte. Poczekaj na zakończenie pracy Raspberry Pi przed odłączeniem zasilania. Zewnętrzny zasilacz serw pozostaje włączony.';
    $('power-progress').hidden = false;
    $('power-cancel').hidden = true;
    $('power-confirm').hidden = true;
    if (!dialog.open) dialog.showModal();
  }

  document.addEventListener('oculix-status', event => {
    const power = event.detail.power;
    if (power?.pending) showShutdown();
    $('power-off').disabled = !power?.available || shuttingDown();
    $('power-off').title = power?.available ? 'Wyłącz Raspberry Pi' : 'Wyłączanie systemu jest obecnie niedostępne';
  });
  $('power-off').addEventListener('click', () => {
    $('power-error').hidden = true;
    dialog.showModal();
    $('power-cancel').focus();
  });
  $('power-cancel').addEventListener('click', () => { if (!sending && !shuttingDown()) dialog.close(); });
  dialog.addEventListener('cancel', event => { if (sending || shuttingDown()) event.preventDefault(); });
  $('power-confirm').addEventListener('click', async () => {
    if (sending || shuttingDown()) return;
    sending = true;
    $('power-confirm').disabled = true;
    $('power-cancel').disabled = true;
    $('power-error').hidden = true;
    $('power-progress').textContent = 'Wyłączanie PWM i wysyłanie polecenia…';
    $('power-progress').hidden = false;
    try {
      const response = await fetch('/api/poweroff', {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-Oculix-Token': token},
        body: JSON.stringify({confirmed: true}), signal: AbortSignal.timeout(8000)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Nie udało się wyłączyć systemu.');
      showShutdown();
    } catch (exc) {
      if (!shuttingDown()) {
        $('power-progress').hidden = true;
        $('power-error').textContent = `Nie potwierdzono wyłączenia: ${exc.message}`;
        $('power-error').hidden = false;
      }
    } finally {
      sending = false;
      $('power-confirm').disabled = false;
      $('power-cancel').disabled = false;
    }
  });
})();
