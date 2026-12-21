"use strict";
const assert = require("node:assert/strict");
const {Chords, resolveModifier} = require("../prototype/controller.js");
let passed = 0;
function test(name, fn) { fn(); passed++; console.log(`ok ${passed} - ${name}`); }
const press = (input, values = {}, allowed = true) => input.update(values, allowed);

test("View alone produces no command", () => {
  const input = new Chords();
  assert.deepEqual(press(input, {modifier: true}), {command: null, consume: true});
  assert.equal(press(input).command, null);
});
test("four chords have stable meanings", () => {
  for (const [direction, expected] of Object.entries({up: "toggle", down: "stop", left: "retry", right: "bookmark"})) {
    const input = new Chords(); press(input, {modifier: true});
    assert.equal(press(input, {modifier: true, [direction]: true}).command, expected);
  }
});
test("holding a chord cannot toggle or retry repeatedly", () => {
  const input = new Chords(); press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, up: true}).command, "toggle");
  for (let tick = 0; tick < 100; tick++) assert.equal(press(input, {modifier: true, up: true}).command, null);
});
test("direction before View requires releasing and pressing direction again", () => {
  const input = new Chords(); press(input, {left: true});
  assert.equal(press(input, {modifier: true, left: true}).command, null);
  assert.equal(press(input, {modifier: true, left: true}).command, null);
  press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, left: true}).command, "retry");
});
test("simultaneous View and direction requires a fresh direction edge", () => {
  const input = new Chords();
  assert.equal(press(input, {modifier: true, up: true}).command, null);
  press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, up: true}).command, "toggle");
});
test("stop takes priority over other directions", () => {
  const input = new Chords(); press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, up: true, down: true, left: true}).command, "stop");
});
test("ambiguous diagonal cannot trigger a non-stop action", () => {
  const input = new Chords(); press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, up: true, right: true}).command, null);
});
test("releasing View first keeps chord tail consumed until physical release", () => {
  const input = new Chords(); press(input, {modifier: true}); press(input, {modifier: true, up: true});
  assert.deepEqual(press(input, {up: true}), {command: null, consume: true});
  assert.deepEqual(press(input), {command: null, consume: false});
});
test("another direction can be pressed while continuing to hold View", () => {
  const input = new Chords(); press(input, {modifier: true}); press(input, {modifier: true, right: true});
  press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, left: true}).command, "retry");
});
test("prohibited and unknown contexts never consume or issue commands", () => {
  const input = new Chords(); press(input, {modifier: true});
  assert.deepEqual(press(input, {modifier: true, down: true}, false), {command: null, consume: false});
});
test("reentering an allowed context cannot replay a held command", () => {
  const input = new Chords(); press(input, {modifier: true, up: true}, false);
  assert.deepEqual(press(input, {modifier: true, up: true}), {command: null, consume: false});
  press(input); press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, up: true}).command, "toggle");
});
test("reset invalidates held input until a neutral state is observed", () => {
  const input = new Chords(); press(input, {modifier: true}); input.reset();
  assert.equal(press(input, {modifier: true, left: true}).command, null);
  press(input); press(input, {modifier: true});
  assert.equal(press(input, {modifier: true, left: true}).command, "retry");
});
const environment = {controllerId: "pad-1", build: "build-a", context: "training"};
const binding = {verified: true, device: "gamepad", ...environment, button: 10};
test("verified native Func takes priority over View", () => {
  assert.deepEqual(resolveModifier(binding, environment), {button: 10, label: "Func（LS）", source: "native", reserveModifier: false});
});
test("absent, unverified or keyboard Func falls back to View", () => {
  for (const value of [null, {}, {...binding, verified: false}, {...binding, device: "keyboard"}]) {
    assert.equal(resolveModifier(value, environment).source, "fallback");
    assert.equal(resolveModifier(value, environment).button, 8);
  }
});
test("bindings from another controller, build or context cannot be reused", () => {
  for (const key of ["controllerId", "build", "context"]) {
    assert.equal(resolveModifier({...binding, [key]: "other"}, environment).source, "fallback");
  }
  assert.equal(resolveModifier(binding, {}).source, "fallback");
});
test("unsupported physical inputs do not become Func", () => {
  for (const value of [undefined, -1, 12, 16, 10.5, "10"]) {
    assert.equal(resolveModifier({...binding, button: value}, environment).source, "fallback");
  }
});
test("native Func alone preserves native use, chord still acts once", () => {
  const input = new Chords(false);
  assert.deepEqual(press(input, {modifier: true}), {command: null, consume: false});
  assert.deepEqual(press(input, {modifier: true, up: true}), {command: "toggle", consume: true});
  assert.deepEqual(press(input, {modifier: true, up: true}), {command: null, consume: true});
  assert.deepEqual(press(input, {up: true}), {command: null, consume: true});
  assert.deepEqual(press(input), {command: null, consume: false});
});
console.log(`interaction contract: ${passed} passed (browser prototype only)`);
