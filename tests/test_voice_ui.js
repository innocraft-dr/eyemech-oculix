const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '../oculix_robot/static/voice.js'), 'utf8');
const settle = async () => { for (let i = 0; i < 40; i++) await Promise.resolve(); };

function setup() {
  const nodes = {}, posts = [], timers = [];
  const element = () => ({disabled: false, checked: true, value: '', textContent: '', children: [], events: {}, dataset: {}, style: {},
    addEventListener(name, fn) { this.events[name] = fn; },
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; }});
  const state = {enabled: true, busy: false, continuous: false, state: 'idle', history: [], error: '', model: 'bielik',
    location: '', volume: 65, input_level: 0, speech_detected: false, utterance_received: false, sources: [],
    attention_detected: false, attention_seconds: 0,
    provider: 'local', provider_used: 'local', provider_fallback: false,
    providers: [{id: 'local', label: 'Lokalny Bielik', model: 'bielik', configured: true, online: false},
      {id: 'online', label: 'OpenAI API', model: 'gpt-6-luna', configured: false, online: true}],
    devices: {inputs: []}, output_device: 'Headphones'};
  const env = {state, nodes, posts, timers};
  for (const id of ['voice-question', 'voice-speak']) nodes[id] = element();
  const document = {getElementById: id => nodes[id] ??= element(),
    querySelector: () => ({content: 'csrf'}), createElement: element,
    createTextNode: text => ({textContent: text}), body: {classList: {contains: () => false}}};
  async function fetch(url, options = {}) {
    assert.equal(url, '/api/voice');
    if (options.method === 'POST') {
      assert.equal(options.headers['X-Oculix-Token'], 'csrf');
      const data = JSON.parse(options.body); posts.push(data);
      if (data.action === 'stop') Object.assign(state, {busy: false, state: 'idle'});
      else if (data.action === 'greetings') state.greetings_enabled = data.enabled;
      else if (data.action === 'provider') Object.assign(state, {provider: data.provider, provider_used: data.provider,
        model: data.provider === 'online' ? 'gpt-6-luna' : 'bielik'});
      else if (data.action === 'location') state.location = data.location;
      else if (data.action === 'volume') state.volume = data.volume;
      else Object.assign(state, {busy: true, state: 'thinking'});
      return {ok: true, json: async () => ({state: {...state}})};
    }
    return {ok: true, json: async () => ({...state})};
  }
  vm.runInNewContext(source, {document, fetch, AbortSignal: {timeout: () => null},
    setTimeout: fn => timers.push(fn)});
  return env;
}

(async () => {
  const e = setup(); await settle();
  assert.equal(e.posts.length, 0, 'Panel only observes the automatic backend listener');
  assert.equal(e.nodes['voice-send'].disabled, false);
  assert.equal(e.nodes['voice-stop'].disabled, true);
  assert.equal(e.nodes['voice-provider'].children.length, 2);
  assert.equal(e.nodes['voice-provider'].children[1].disabled, true);
  e.nodes['voice-question'].value = 'Jaka jest stolica Polski?';
  e.nodes['voice-speak'].checked = false;
  e.nodes['voice-form'].events.submit({preventDefault() {}});
  await settle();
  assert.deepEqual(e.posts[0], {action: 'ask', speak: false, text: 'Jaka jest stolica Polski?'});
  assert.equal(e.nodes['voice-send'].disabled, true);
  assert.equal(e.nodes['voice-stop'].disabled, false);
  assert.equal(e.nodes['voice-volume'].disabled, false, 'Volume remains available during continuous use');
  e.nodes['voice-form'].events.submit({preventDefault() {}});
  await settle(); assert.equal(e.posts.length, 1);
  e.nodes['voice-stop'].events.click(); await settle();
  assert.equal(e.posts.at(-1).action, 'stop');
  assert.equal(e.nodes['voice-send'].disabled, false);
  Object.assign(e.state, {history: [{role: 'assistant', content: '<img src=x onerror=bad()>Warszawa'}],
    sources: [{provider: 'Wikipedia', title: '<img>Robotyka', url: 'https://pl.wikipedia.org/wiki/Robotyka'},
      {provider: 'Złe', title: 'Zły link', url: 'javascript:bad()'}]});
  await e.timers.shift()(); await settle();
  assert.equal(e.nodes['voice-conversation'].children[0].children[1].textContent, '<img src=x onerror=bad()>Warszawa');
  assert.equal(e.nodes['voice-sources'].children.length, 2);
  assert.equal(e.nodes['voice-sources'].children[1].textContent, 'Wikipedia: <img>Robotyka');
  assert.equal(e.nodes['voice-sources'].children[1].href, 'https://pl.wikipedia.org/wiki/Robotyka');
  assert.match(e.nodes['voice-devices'].textContent, /brak/);
  Object.assign(e.state, {continuous: true, state: 'listening', input_level: 23, speech_detected: true});
  await e.timers.shift()(); await settle();
  assert.equal(e.nodes['voice-input-level'].textContent, '23%');
  assert.equal(e.nodes['voice-input-bar'].style.width, '23%');
  assert.equal(e.nodes['voice-audio-status'].textContent, 'Rozpoznaję mowę…');
  Object.assign(e.state, {attention_detected: true, attention_seconds: 3.2});
  await e.timers.shift()(); await settle();
  assert.match(e.nodes['voice-attention'].textContent, /3.2 s/);
  Object.assign(e.state, {state: 'thinking', utterance_received: true});
  await e.timers.shift()(); await settle();
  assert.match(e.nodes['voice-audio-status'].textContent, /Pytanie zarejestrowane/);
  e.nodes['voice-greetings'].checked = false;
  e.nodes['voice-greetings'].events.change(); await settle();
  assert.deepEqual(e.posts.at(-1), {action: 'greetings', speak: false, enabled: false});
  Object.assign(e.state, {public_mode: true, filtered: true, answer: 'Porozmawiajmy o nauce.',
    history: [], timings: {total_seconds: 6, first_audio_seconds: 2}});
  await e.timers.shift()(); await settle();
  assert.match(e.nodes['voice-policy'].textContent, /publiczny/);
  assert.match(e.nodes['voice-timing'].textContent, /około 2 s/);
  assert.equal(e.nodes['voice-conversation'].children[0].children[1].textContent, 'Porozmawiajmy o nauce.');
  e.state.providers[1].configured = true;
  await e.timers.shift()(); await settle();
  e.nodes['voice-provider'].value = 'online';
  e.nodes['voice-provider'].events.change(); await settle();
  assert.deepEqual(e.posts.at(-1), {action: 'provider', speak: false, provider: 'online'});
  e.nodes['voice-location'].value = 'Opole, Polska';
  e.nodes['voice-location-save'].events.click(); await settle();
  assert.deepEqual(e.posts.at(-1), {action: 'location', speak: false, location: 'Opole, Polska'});
  assert.equal(e.state.location, 'Opole, Polska');
  e.nodes['voice-volume'].value = '35';
  e.nodes['voice-volume'].events.input();
  assert.equal(e.nodes['voice-volume-value'].textContent, '35%');
  e.nodes['voice-volume'].events.change(); await settle();
  assert.deepEqual(e.posts.at(-1), {action: 'volume', speak: false, volume: 35});
  assert.equal(e.state.volume, 35);
  console.log('PASS: voice UI — automatic listener status, text question, mute, busy/Stop, safe text rendering, location, volume, missing microphone');
})().catch(error => { console.error(error); process.exitCode = 1; });
