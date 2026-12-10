// UI event regression tests with a fake DOM and HTTP transport; no hardware.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(root, 'oculix_robot/static/servo-live.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'oculix_robot/templates/index.html'), 'utf8');
const copy = value => JSON.parse(JSON.stringify(value));
const settle = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };

class Element {
  constructor() { this.events = {}; this.dataset = {}; this.children = []; this._value = ''; }
  set value(value) { this._value = String(value); }
  get value() { return this._value; }
  addEventListener(event, handler) { (this.events[event] ??= []).push(handler); }
  async fire(event) { await Promise.all((this.events[event] || []).map(handler => handler())); await settle(); }
  add(option) { this.children.push(option); }
  append(child) { this.children.push(child); }
  replaceChildren() { this.children = []; }
  removeAttribute(name) { delete this[name]; }
  setAttribute(name, value) { this[name] = value; }
}

async function setup() {
  const elements = Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(match => [match[1], new Element()]));
  const marks = ['min', 'max', 'zero', 'open', 'closed'].map(mark => Object.assign(new Element(), {dataset: {mark}}));
  const classes = new Set();
  const document = Object.assign(new Element(), {hidden: false, body: {classList: {
    contains: name => classes.has(name), toggle: (name, yes) => yes ? classes.add(name) : classes.delete(name)
  }}, createElement: () => new Element(), querySelectorAll: () => marks});
  const window = new Element();
  const config = JSON.parse(fs.readFileSync(path.join(root, 'config.example.json')));
  let owner = '', nextOwner = 0;
  const state = {armed: false, channel: null, output: 'off', error: null, reference: null, sweeping: false, shutting_down: false, speed: 30,
    last_commanded: Object.fromEntries(Array.from({length: 16}, (_, i) => [i, null])),
    roles: Object.fromEntries(Object.keys(config.servos.channels).map(role => [role, role])),
    profile: {revision: 1, mapping: Object.fromEntries(Object.entries(config.servos.channels).map(([role, servo]) => [role, servo.channel])),
      channels: Object.fromEntries(Array.from({length: 16}, (_, i) => [i, {min: 45, max: 135, zero: 90, open: 90, closed: 90, inverted: false, verified: false, speed: 30}]))}};
  const posts = [], timers = [];
  const env = {elements, document, posts, state, timers, armGate: null};
  const transport = async (url, options = {}) => {
    const given = options.headers?.['X-Oculix-Operator'] || '';
    const snapshot = () => ({...copy(state), owned: owner !== '' && given === owner});
    if (!options.method) return {ok: true, json: async () => snapshot()};
    const data = JSON.parse(options.body); posts.push(data);
    let result;
    if (data.action === 'arm') {
      owner = `owner-${++nextOwner}`; Object.assign(state, {armed: true, channel: data.channel});
      result = {operator: owner, state: {...snapshot(), owned: true}};
      if (env.armGate) await env.armGate;
    } else {
      if (['live_move', 'sweep'].includes(data.action)) {
        assert.equal(given, owner);
        Object.assign(state, {reference: data.angle, sweeping: data.action === 'sweep', output: 'on'});
        state.last_commanded[state.channel] = data.angle;
        state.speed = data.speed;
      } else if (data.action === 'speed') {
        assert.equal(given, owner);
        state.speed = data.speed;
      } else if (data.action === 'stop' || (data.action === 'release' && given === owner)) {
        owner = ''; Object.assign(state, {armed: false, channel: null, sweeping: false, output: 'off'});
      } else if (data.action === 'save') {
        state.profile = copy(data.profile); state.profile.revision++;
      }
      result = {state: snapshot()};
    }
    return {ok: true, json: async () => result};
  };
  vm.runInNewContext(source, {document, window, $: id => elements[id], token: 'test', fetch: transport,
    AbortSignal: {timeout: () => undefined}, Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    setTimeout: (callback, ms) => timers.push({callback, ms}), refresh: async () => {}});
  await elements['advanced-toggle'].fire('click');
  env.input = async (id, value) => { elements[id].value = value; await elements[id].fire('input'); };
  env.click = id => elements[id].fire('click');
  return env;
}

async function main() {
  {
    const e = await setup();
    assert.equal(e.posts.length, 0, 'opening the panel must not move anything');
    await e.input('adv-min', 10); await e.input('adv-max', 170);
    assert.equal(Number(e.elements['adv-target'].min), 10);
    assert.equal(Number(e.elements['adv-target'].max), 170);
    assert.equal(e.posts.length, 0, 'editing limits must not move anything');
    await e.input('adv-target', 155);
    assert.deepEqual(e.posts.map(p => p.action), ['arm', 'live_move']);
    assert.equal(e.posts[0].live, true);
    assert.deepEqual(e.posts[1], {action: 'live_move', angle: 155, min: 10, max: 170, speed: 30});
    await e.click('adv-go-min');
    assert.equal(e.posts.at(-1).angle, 10);
    await e.click('adv-test');
    assert.equal(e.posts.at(-1).action, 'sweep');
    await e.click('adv-stop');
    assert.equal(e.posts.at(-1).action, 'stop');
    await e.click('adv-save');
    assert.equal(e.posts.at(-1).action, 'save');
    assert.equal(e.state.profile.channels['0'].max, 170);
  }
  {
    const e = await setup();
    await e.input('adv-min', 150);
    assert.equal(e.elements['adv-target'].disabled, true);
    await e.input('adv-target', 160);
    assert.equal(e.posts.length, 0, 'invalid ranges cannot send movement');
    await e.input('adv-max', 175);
    assert.equal(e.elements['adv-target'].disabled, false);
    assert.equal(Number(e.elements['adv-point-zero'].value), 150);
  }
  {
    const e = await setup();
    let unblock;
    e.armGate = new Promise(resolve => { unblock = resolve; });
    await e.input('adv-target', 91); await e.input('adv-target', 103); await e.input('adv-target', 117);
    unblock(); await settle();
    assert.deepEqual(e.posts.filter(p => p.action === 'live_move').map(p => p.angle), [117], 'coalesce drag events while arming');
  }
  {
    const e = await setup();
    let unblock;
    e.armGate = new Promise(resolve => { unblock = resolve; });
    await e.input('adv-target', 100);
    await e.click('adv-stop');
    unblock(); await settle();
    assert.equal(e.posts.filter(p => p.action === 'live_move').length, 0, 'late responses cannot revive movement after Stop');
    assert.equal(e.state.armed, false);
  }
  {
    const e = await setup();
    await e.click('adv-test');
    await e.input('adv-min', 70);
    assert.equal(e.state.sweeping, false);
    assert.equal(Number(e.elements['adv-target'].min), 70);
    await e.input('adv-target', 90);
    e.document.hidden = true; await e.document.fire('visibilitychange');
    assert.equal(e.state.armed, false, 'leaving tab releases the servo');
  }
  {
    const e = await setup();
    await e.input('adv-speed', 120);
    assert.equal(e.posts.length, 0, 'speed alone cannot arm or move a servo');
    assert.equal(e.elements['adv-speed-value'].textContent, '120°/s');
    await e.input('adv-target', 100);
    assert.equal(e.posts.at(-1).speed, 120);
    await e.click('adv-test');
    const reference = e.state.reference;
    await e.input('adv-speed', 180);
    assert.deepEqual(e.posts.at(-1), {action: 'speed', speed: 180});
    assert.equal(e.state.sweeping, true);
    assert.equal(e.state.reference, reference, 'speed change must not reset the target position');
    await e.click('adv-save');
    assert.equal(e.state.profile.channels['0'].speed, 180);
    e.elements['adv-channel'].value = 3; await e.elements['adv-channel'].fire('change');
    assert.equal(Number(e.elements['adv-speed'].value), 30);
    e.elements['adv-channel'].value = 0; await e.elements['adv-channel'].fire('change');
    assert.equal(Number(e.elements['adv-speed'].value), 180);
  }
  console.log('PASS: 6 UI regressions — live slider, bounds, save, Stop, request ordering, per-channel live speed');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
