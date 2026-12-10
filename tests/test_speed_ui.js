// Isolated DOM/HTTP regression checks, without real servo commands.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../oculix_robot/static/robot-speeds.js'), 'utf8');
const settle = async () => { for (let i = 0; i < 30; i++) await Promise.resolve(); };
function setup() {
  const elements = {}, events = {}, timers = new Map(), posts = [], errors = [], classes = new Set();
  let serial = 0;
  const element = id => elements[id] ??= {disabled: false, events: {}, addEventListener(name, callback) { this.events[name] = callback; }};
  const document = {hidden: false, body: {classList: {contains: name => classes.has(name)}}, addEventListener(name, callback) { events[name] = callback; }};
  const env = {elements, events, timers, posts, errors, classes, document, owner: '', gate: null, fail: false};
  const window = {oculixRobotToken: () => env.owner, addEventListener(name, callback) { events[name] = callback; }};
  const fetch = async (url, options) => {
    posts.push({data: JSON.parse(options.body), owner: options.headers['X-Oculix-Robot']});
    if (env.gate) await env.gate;
    return {ok: !env.fail, json: async () => env.fail ? {error: 'Brak zapisu'} : {ok: true}};
  };
  vm.runInNewContext(source, {window, document, $: element, token: 'csrf', fetch,
    AbortSignal: {timeout: () => undefined}, setTimeout: callback => { timers.set(++serial, callback); return serial; },
    clearTimeout: id => timers.delete(id), refresh: async () => {}, error: message => errors.push(message)});
  env.edit = (group, value, event = 'change') => { const slider = element(`main-speed-${group}`); slider.value = value; slider.events[event](); };
  env.status = (owned = false, armed = false) => events['oculix-status']({detail: {
    robot: {available: true, owned, armed}, servos: {x: {speed: 38}, y: {speed: 30}, top_left: {speed: 30}, top_right: {speed: 30}, bottom_left: {speed: 30}, bottom_right: {speed: 30}}
  }});
  return env;
}
async function main() {
  {
    const e = setup(); e.status();
    assert.equal(e.posts.length, 0);
    assert.match(e.elements['main-speed-eyes-value'].textContent, /30–38/);
    e.edit('lids', '240'); await settle();
    assert.deepEqual(e.posts, [{data: {action: 'speed', group: 'lids', speed: 240}, owner: ''}]);
    assert.match(e.elements['main-speed-note'].textContent, /Zapisano/);
  }
  {
    const e = setup(); e.owner = 'main-owner'; e.status(true, true);
    let unblock; e.gate = new Promise(resolve => { unblock = resolve; });
    e.edit('lids', '120'); await settle();
    e.edit('lids', '200'); e.edit('lids', '240'); e.edit('eyes', '180');
    e.status(true, true);
    assert.equal(e.elements['main-speed-lids-value'].textContent, '240°/s');
    unblock(); await settle();
    assert.deepEqual(e.posts.map(p => p.data), [
      {action: 'speed', group: 'lids', speed: 120}, {action: 'speed', group: 'lids', speed: 240}, {action: 'speed', group: 'eyes', speed: 180}
    ]);
    assert.ok(e.posts.every(p => p.owner === 'main-owner'));
  }
  {
    const e = setup(); e.status(false, true);
    e.edit('eyes', '180'); await settle(); assert.equal(e.posts.length, 0);
    e.status(); e.edit('eyes', '180', 'input');
    e.document.hidden = true; e.events.visibilitychange();
    for (const callback of e.timers.values()) callback();
    await settle(); assert.equal(e.posts.length, 0);
  }
  {
    const e = setup(); e.fail = true;
    e.edit('eyes', '180'); await settle();
    assert.equal(e.errors[0], 'Brak zapisu');
    assert.match(e.elements['main-speed-note'].textContent, /Nie zapisano/);
    e.status(); assert.match(e.elements['main-speed-eyes-value'].textContent, /30–38/);
    assert.equal(e.posts.length, 1);
  }
  console.log('PASS: 4 speed UI regressions — no arming, saved rates, coalescing, ownership, failure and hidden tab');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
