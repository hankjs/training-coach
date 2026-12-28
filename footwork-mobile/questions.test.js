import { test } from "node:test";
import assert from "node:assert/strict";
import questions, { moves, reach, topics } from "./src/questions.js";
test("every option has a label, every topic has a drill", () => {
  for (const q of questions) {
    assert.ok(topics[q.type]);
    assert.ok(q.choices.length >= 2);
    assert.equal(q.choices.length, new Set(q.choices).size);
    for (const key of q.choices) assert.ok(moves[key]);
    if (q.type === 1)
      assert.equal(q.choices[0], q.gap <= reach ? "low" : "wait");
    if (q.type === 4) assert.ok(q.record);
  }
  assert.equal(new Set(questions.map((q) => q.type)).size, topics.length);
});

import { reviewDays } from "./src/questions.js";
test("复习间隔从一天开始，最多两周，答错后立即复习", () => {
  assert.equal(reviewDays(0, true), 1);
  assert.equal(reviewDays(2, true), 4);
  assert.equal(reviewDays(8, true), 14);
  assert.equal(reviewDays(14, false), 0);
});
