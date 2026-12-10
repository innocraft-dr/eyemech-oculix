(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const csrf = document.querySelector('meta[name="oculix-token"]').content;
  const labels = {idle: 'Gotowy', preparing: 'Przygotowanie…', checking: 'Sprawdzanie…',
    listening: 'Słucham…', reconnecting: 'Ponawiam połączenie z mikrofonem…', captured: 'Pytanie zarejestrowane…', thinking: 'Myślę…', reviewing: 'Sprawdzam odpowiedź…', synthesizing: 'Przygotowuję głos…',
    speaking: 'Przygotowuję i odczytuję odpowiedź…', stopping: 'Zatrzymywanie…', error: 'Wymaga uwagi', disabled: 'Wyłączone'};
  let pending = false, volumeEditing = false, current = {enabled: false, busy: false}, lastConversation = '';
  function controls() {
    for (const name of ['start', 'send', 'test', 'clear', 'check'])
      byId(`voice-${name}`).disabled = pending || !current.enabled || current.busy;
    byId('voice-stop').disabled = !current.busy;
    byId('voice-greetings').disabled = pending || !current.enabled;
    byId('voice-provider').disabled = pending || !current.enabled || current.busy;
    byId('voice-location').disabled = pending || !current.enabled || current.busy;
    byId('voice-location-save').disabled = pending || !current.enabled || current.busy;
    byId('voice-volume').disabled = pending || !current.enabled;
  }
  function paint(data) {
    current = data;
    byId('voice-state').textContent = data.enabled
      ? (data.state === 'idle' && !data.continuous ? 'Nasłuch wyłączony' : (labels[data.state] || data.state))
      : 'Głos wyłączony w konfiguracji';
    byId('voice-error').hidden = !data.error;
    byId('voice-error').textContent = data.error || '';
    const inputLevel = Math.max(0, Math.min(100, Number(data.input_level) || 0));
    byId('voice-input-level').textContent = `${inputLevel}%`;
    byId('voice-input-bar').style.width = `${inputLevel}%`;
    const processing = ['captured', 'thinking', 'reviewing'].includes(data.state);
    if (data.state === 'listening' && data.speech_detected)
      byId('voice-audio-status').textContent = 'Rozpoznaję mowę…';
    else if (data.state === 'listening' && inputLevel >= 2)
      byId('voice-audio-status').textContent = 'Mikrofon odbiera dźwięk…';
    else if (data.state === 'listening')
      byId('voice-audio-status').textContent = 'Czekam na pytanie…';
    else if (data.state === 'reconnecting')
      byId('voice-audio-status').textContent = 'Mikrofon jest niedostępny. Ponawiam połączenie automatycznie…';
    else if (processing && data.utterance_received)
      byId('voice-audio-status').textContent = 'Pytanie zarejestrowane. Przygotowuję odpowiedź…';
    else if (['synthesizing', 'speaking'].includes(data.state))
      byId('voice-audio-status').textContent = 'Mikrofon jest wstrzymany podczas odpowiedzi.';
    else if (!data.continuous)
      byId('voice-audio-status').textContent = 'Nasłuch zatrzymany.';
    else
      byId('voice-audio-status').textContent = 'Przygotowuję nasłuch…';
    byId('voice-policy').textContent = data.public_mode ? 'Tryb publiczny: krótkie odpowiedzi odpowiednie także dla dzieci. Każda odpowiedź modelu jest sprawdzana przed odczytem.' : 'Ograniczenia rozmowy publicznej są wyłączone.';
    byId('voice-greetings').checked = Boolean(data.greetings_enabled);
    byId('voice-greeting').textContent = data.last_greeting || '';
    byId('voice-attention').textContent = data.attention_detected
      ? `Rozmówca patrzy w stronę robota · ${Number(data.attention_seconds || 0).toFixed(1)} s`
      : '';
    const timing = data.timings || {};
    byId('voice-timing').textContent = timing.total_seconds == null ? '' :
      `Ostatnia odpowiedź: ${timing.total_seconds} s${timing.first_audio_seconds == null ? '' : ` · do rozpoczęcia dźwięku około ${timing.first_audio_seconds} s`}`;
    const providers = data.providers || [];
    const signature = JSON.stringify(providers);
    if (byId('voice-provider').dataset.signature !== signature) {
      byId('voice-provider').dataset.signature = signature;
      const options = providers.map(item => {
        const option = document.createElement('option');
        option.value = item.id;
        option.disabled = !item.configured;
        option.textContent = `${item.label} — ${item.model || 'brak modelu'}${item.configured ? '' : ' (brak klucza)'}`;
        return option;
      });
      byId('voice-provider').replaceChildren(...options);
    }
    byId('voice-provider').value = data.provider || 'local';
    if (document.activeElement !== byId('voice-location'))
      byId('voice-location').value = data.location || '';
    if (!volumeEditing) {
      byId('voice-volume').value = data.volume == null ? 65 : data.volume;
      byId('voice-volume-value').textContent = `${byId('voice-volume').value}%`;
    }
    const used = providers.find(item => item.id === data.provider_used);
    const fallback = data.provider_fallback ? ' · użyto modelu lokalnego po błędzie API' : '';
    byId('voice-model').textContent = `Używany model: ${used ? used.label : data.provider_used || '—'} · ${data.model || '—'}${fallback} · ${data.model_online ? 'połączenie potwierdzone' : 'połączenie niepotwierdzone'}`;
    if (data.devices) {
      const inputs = data.devices.inputs.map(item => item.label).join(', ') || 'brak — podłącz mikrofon USB';
      const systemVolume = data.system_volume == null ? '' : ` Systemowy poziom jacka: ${data.system_volume}%.`;
      byId('voice-devices').textContent = `Mikrofony: ${inputs}. Wyjście: ${data.output_device}.${systemVolume}`;
    }
    const turns = [...(data.history || [])];
    if (data.filtered && data.answer) turns.push({role: 'assistant', content: data.answer});
    if (data.question && ['captured', 'thinking', 'reviewing'].includes(data.state)) turns.push({role: 'user', content: data.question});
    const key = JSON.stringify(turns);
    if (key !== lastConversation) {
      lastConversation = key;
      const nodes = turns.map(turn => {
        const row = document.createElement('p'), label = document.createElement('strong');
        label.textContent = turn.role === 'user' ? 'Ty: ' : 'Oculix: ';
        row.append(label, document.createTextNode(turn.content));
        return row;
      });
      byId('voice-conversation').replaceChildren(...nodes);
    }
    const sourceNodes = (data.sources || []).slice(0, 3).filter(item =>
      item && typeof item.title === 'string' && /^https:\/\//.test(item.url || '')).map(item => {
        const link = document.createElement('a');
        link.textContent = item.provider ? `${item.provider}: ${item.title}` : item.title;
        link.href = item.url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        return link;
      });
    if (sourceNodes.length) {
      const label = document.createElement('span');
      label.textContent = 'Źródła: ';
      byId('voice-sources').replaceChildren(label, ...sourceNodes);
    } else {
      byId('voice-sources').replaceChildren();
    }
    controls();
  }
  async function command(action, extra = {}) {
    if (pending && action !== 'stop') return;
    pending = true; controls();
    try {
      const response = await fetch('/api/voice', {method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Oculix-Token': csrf},
        body: JSON.stringify({action, speak: byId('voice-speak').checked, ...extra}), signal: AbortSignal.timeout(6000)});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Nie udało się wysłać polecenia');
      paint(data.state);
      if (action === 'ask') byId('voice-question').value = '';
    } catch (err) {
      byId('voice-error').textContent = err.message;
      byId('voice-error').hidden = false;
    } finally { pending = false; controls(); }
  }
  for (const action of ['start', 'stop', 'test', 'clear', 'check'])
    byId(`voice-${action}`).addEventListener('click', () => command(action));
  byId('voice-greetings').addEventListener('change', () => command('greetings', {enabled: byId('voice-greetings').checked}));
  byId('voice-provider').addEventListener('change', () => command('provider', {provider: byId('voice-provider').value}));
  byId('voice-location-save').addEventListener('click', () =>
    command('location', {location: byId('voice-location').value.trim()}));
  byId('voice-location').addEventListener('keydown', event => {
    if (event.key === 'Enter') {
      event.preventDefault();
      command('location', {location: byId('voice-location').value.trim()});
    }
  });
  byId('voice-volume').addEventListener('pointerdown', () => { volumeEditing = true; });
  byId('voice-volume').addEventListener('input', () => {
    volumeEditing = true;
    byId('voice-volume-value').textContent = `${byId('voice-volume').value}%`;
  });
  byId('voice-volume').addEventListener('change', () => {
    volumeEditing = false;
    command('volume', {volume: Number(byId('voice-volume').value)});
  });
  byId('voice-volume').addEventListener('blur', () => { volumeEditing = false; });
  byId('voice-form').addEventListener('submit', event => {
    event.preventDefault();
    const text = byId('voice-question').value.trim();
    if (text && !current.busy) command('ask', {text});
  });
  async function poll() {
    if (document.body.classList.contains('powering-off')) return;
    try {
      const response = await fetch('/api/voice', {signal: AbortSignal.timeout(4000)});
      if (!response.ok) throw new Error('Brak połączenia');
      paint(await response.json());
    } catch (_) {
      byId('voice-state').textContent = 'Brak połączenia z robotem';
      current.enabled = false; controls();
    }
    setTimeout(poll, 800);
  }
  poll();
})();
