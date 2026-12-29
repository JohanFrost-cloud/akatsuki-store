'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('backups/t rex.html', 'utf8');
const match = html.match(/<script>([\s\S]*?)<\/script>/i);
assert.ok(match, 'T-Rex game script must exist');

const canvas = {
  width: 800,
  height: 220,
  getContext: () => context2d,
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 220 }),
  addEventListener() {}
};
const context2d = new Proxy({}, {
  get(target, key) { return key in target ? target[key] : () => {}; },
  set(target, key, value) { target[key] = value; return true; }
});
const deterministicMath = Object.create(Math);
deterministicMath.random = () => 0.5;
const sandbox = {
  Math: deterministicMath,
  console,
  document: { hidden: false, getElementById: () => canvas, addEventListener() {} },
  window: { parent: { postMessage() {} } },
  location: { origin: 'https://daiko.test' },
  addEventListener() {},
  requestAnimationFrame() {},
  setTimeout() { return 1; },
  clearTimeout() {},
  performance: { now: () => 0 }
};
vm.createContext(sandbox);
const harness = `
for (const name of Object.keys(SFX)) SFX[name] = () => {};
globalThis.__testHarness = {
  forceHunter() {
    state = 'running'; meters = 151; speed = 6; frame = 0;
    obstacles = []; humans = []; shootCooldown = 0; spawnTimer = 1000;
    dino.x = 60; dino.y = GROUND_Y; dino.vy = 0;
    dino.onGround = true; dino.ducking = false; dino.dead = false;
  },
  setObstacle(o) { obstacles = [o]; },
  clearObstacles() { obstacles = []; },
  duck(value) { keys['ArrowDown'] = value; },
  update,
  snapshot() {
    return {
      state, frame, meters,
      humans: humans.map(h => ({ x: h.x, phase: h.phase, timer: h.timer })),
      obstacles: obstacles.map(o => ({ type: o.type, x: o.x, y: o.y })),
      dino: { x: dino.x, y: dino.y, onGround: dino.onGround, ducking: dino.ducking }
    };
  }
};
`;
vm.runInContext(match[1] + '\n' + harness, sandbox);
const game = sandbox.__testHarness;

// An obstacle already on the lane must prevent the hunter from entering.
game.forceHunter();
game.setObstacle({ type: 'cactus', x: 500, y: 130, w: 17, h: 36, count: 1, unitW: 17 });
game.update();
assert.equal(game.snapshot().humans.length, 0, 'hunter must wait for existing obstacles to clear');

// The hunter encounter must have a long, visible telegraph and an exclusive lane.
game.forceHunter();
game.update();
const spawnFrame = game.snapshot().frame;
assert.equal(game.snapshot().humans.length, 1, 'hunter should spawn when the lane is clear');
let shotFrame = -1;
for (let i = 0; i < 150; i++) {
  game.update();
  const s = game.snapshot();
  const encounter = s.humans.length > 0 || s.obstacles.some(o => o.type === 'shell');
  if (encounter) {
    assert.equal(s.obstacles.some(o => o.type === 'cactus' || o.type === 'bird'), false,
      'cacti and birds must not overlap a hunter encounter');
  }
  if (s.obstacles.some(o => o.type === 'shell')) { shotFrame = s.frame; break; }
}
assert.ok(shotFrame - spawnFrame >= 60, 'hunter must telegraph for at least 60 frames before firing');

// Ducking must reliably clear the overhead shell.
game.forceHunter();
for (let i = 0; i < 150 && !game.snapshot().obstacles.some(o => o.type === 'shell'); i++) game.update();
assert.ok(game.snapshot().obstacles.some(o => o.type === 'shell'), 'hunter must fire a projectile');
game.duck(true);
for (let i = 0; i < 55; i++) game.update();
game.duck(false);
assert.equal(game.snapshot().state, 'running', 'ducking must avoid the hunter projectile');

// Standing still must be hit by the shell, proving the collision test is active.
game.forceHunter();
for (let i = 0; i < 150 && game.snapshot().state === 'running'; i++) game.update();
assert.equal(game.snapshot().state, 'over', 'standing player must collide with the shell');

console.log('T-Rex regression checks passed: safe hunter scheduling, warning time, exclusive hazard lane and duck dodge.');
