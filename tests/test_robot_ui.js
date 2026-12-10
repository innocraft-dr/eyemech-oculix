// Main controls tested with an isolated HTTP/DOM stub, never actual servos.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../oculix_robot/static/robot-controls.js'), 'utf8');
const settle = async () => { for (let i = 0; i < 25; i++) await Promise.resolve(); };

function setup() {
  const posts = [], timers = [], errors = [], events = {}, elements = {};
  const classes = new Set();
  const document = {hidden: false, body: {classList: {contains: name => classes.has(name)}},
    addEventListener: (name, callback) => { events[name] = callback; }, querySelectorAll: () => []};
  const window = {addEventListener: (name, callback) => { events[name] = callback; }};
  const env = {posts, timers, errors, events, elements, document, window, classes, gate: null};
  let owner = '', serial = 0;
  const fetch = async (url, options) => {
    const data = JSON.parse(options.body), given = options.headers['X-Oculix-Robot'];
    posts.push(data);
    if (data.action === 'arm') {
      const assigned = `operator-${++serial}`; owner = assigned;
      if (env.gate) await env.gate;
      return {ok: true, json: async () => ({operator: assigned})};
    }
    if (['gaze', 'blink', 'center', 'heartbeat'].includes(data.action)) assert.equal(given, owner);
    if (data.action === 'release' && given === owner || data.action === 'mode' && data.mode === 'preview') owner = '';
    return {ok: true, json: async () => ({ok: true})};
  };
  vm.runInNewContext(source, {window, document, $: id => elements[id] ??= {}, token: 'csrf', fetch,
    AbortSignal: {timeout: () => undefined}, setTimeout: (callback, ms) => timers.push({callback, ms}),
    refresh: async () => {}, error: message => errors.push(message)});
  env.command = (action, values) => window.oculixRobotCommand(action, values);
  return env;
}

async function main() {
  {
    const e = setup();
    assert.equal(e.posts.length, 0);
    await e.command('gaze', {x: 110, y: 90});
    assert.deepEqual(e.posts, [{action: 'arm'}, {action: 'gaze', x: 110, y: 90}]);
    await e.command('blink');
    assert.equal(e.posts.at(-1).action, 'blink');
    await e.command('mode', {mode: 'preview'});
    assert.equal(e.window.oculixRobotToken(), '');
    assert.equal(e.posts.at(-1).mode, 'preview');
  }
  {
    const e = setup(); let unblock;
    e.gate = new Promise(resolve => { unblock = resolve; });
    const first = e.command('center');
    await settle();
    await e.command('mode', {mode: 'preview'});
    unblock(); await first; await settle();
    assert.equal(e.posts.filter(post => post.action === 'center').length, 0);
    assert.equal(e.window.oculixRobotToken(), '');
  }
  {
    const e = setup(); let unblock;
    e.gate = new Promise(resolve => { unblock = resolve; });
    const first = e.command('gaze', {x: 90, y: 90});
    await settle();
    await e.command('gaze', {x: 95, y: 95});
    await e.command('gaze', {x: 105, y: 100});
    unblock(); await first; await settle();
    assert.deepEqual(e.posts.filter(post => post.action === 'gaze'), [{action: 'gaze', x: 105, y: 100}]);
  }
  {
    const e = setup();
    await e.command('mode', {mode: 'tracking'});
    await e.window.oculixReleaseRobot();
    assert.equal(e.posts.at(-1).action, 'release');
    e.classes.add('advanced-open');
    await e.command('center');
    assert.equal(e.posts.at(-1).action, 'release');
    e.classes.delete('advanced-open');
    await e.command('center');
    e.document.hidden = true;
    e.events.visibilitychange(); await settle();
    assert.equal(e.posts.at(-1).action, 'release');
  }
  {
    const e = setup();
    e.events['oculix-status']({detail: {robot: {available: true, armed: false, owned: false, profile_revision: 20,
      unchanging_lids: ['Dolna lewa powieka']}, calibration_armed: false}});
    assert.equal(e.elements['main-calibration-note'].hidden, false);
    assert.match(e.elements['main-calibration-note'].textContent, /Dolna lewa/);
    assert.match(e.elements['main-control-note'].textContent, /20/);
    assert.equal(e.elements['center'].disabled, false);
  }
  console.log('PASS: 5 main UI regressions — real commands, Stop ordering, coalescing, mode handoff, calibration help');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
