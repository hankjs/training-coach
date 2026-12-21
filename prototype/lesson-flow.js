/* UX state contract only. No SF6 hooks, move data, controller injection or network. */
(function (root) {
  "use strict";
  const battleKeys = new Set(["UP", "DOWN", "LEFT", "RIGHT", "X", "Y", "A", "B", "LB", "RB", "LT", "RT"]);
  const contexts = new Set(["training", "replay_takeover", "replay_watch"]);
  class LessonFlow {
    constructor() {
      this.phase = "setup"; this.mode = "practice"; this.context = "training";
      this.panelOpen = true; this.topics = ["whiff", "punish", "spacing"];
      this.held = new Set(); this.seen = new Set(); this.frame = 0;
      this.records = []; this.quietFrames = 0; this.epoch = null; this.pendingConfig = null;
    }
    start(mode, topics) {
      if (!["coach", "practice"].includes(mode) || !Array.isArray(topics) || !topics.length) return false;
      this.mode = mode; this.topics = [...new Set(topics)]; this.phase = contexts.has(this.context) ? "observing" : "blocked";
      this.panelOpen = false; this.point = null; this.notice = null; this.result = null;
      this.quietFrames = 0; this.seen.clear(); this.pendingConfig = null; return true;
    }
    applySettings(mode, topics) {
      if (!["coach", "practice"].includes(mode) || !Array.isArray(topics) || !topics.length) return false;
      if (["prompt", "active", "settling", "needs_takeover"].includes(this.phase)) {
        this.pendingConfig = {mode, topics: [...new Set(topics)]};
        this.panelOpen = false; return "deferred";
      }
      return this.start(mode, topics) ? "started" : false;
    }
    commitSettings() {
      if (!this.pendingConfig) return;
      this.mode = this.pendingConfig.mode; this.topics = this.pendingConfig.topics;
      this.pendingConfig = null;
    }
    setContext(context) {
      if (this.context === context) return;
      this.commitSettings();
      this.context = context; this.point = null; this.route = null; this.result = null;
      this.notice = null; this.quietFrames = 0; this.lastFrame = null; this.epoch = null;
      this.phase = contexts.has(context) ? (this.phase === "setup" ? "setup" : "observing") : "blocked";
      this.seen.clear();
    }
    togglePanel() { this.panelOpen = !this.panelOpen; }
    offer(point) {
      if (this.phase !== "observing" || !contexts.has(this.context) || !point ||
          typeof point.id !== "string" || this.seen.has(point.id) || !this.topics.includes(point.topic) ||
          !Array.isArray(point.options) || !point.options.length || point.options.some(o =>
            !o.id || !Array.isArray(o.actions) || !o.actions.length)) return false;
      this.point = JSON.parse(JSON.stringify(point)); this.seen.add(point.id);
      this.seen = new Set([...this.seen].slice(-128));
      this.phase = this.mode === "practice" && this.context === "replay_watch" ? "needs_takeover" : "prompt";
      this.route = null; this.matched = []; this.actions = []; this.contact = null;
      this.notice = null; this.result = null; this.missed = false; this.quietFrames = 0;
      this.phaseAt = this.frame;
      return true;
    }
    // Only a fresh physical battle edge resumes. Menu shortcuts, repeats and
    // buttons held before the prompt are not an answer to the prompt.
    input(keys, {management = false} = {}) {
      const next = new Set(keys.filter(k => battleKeys.has(k)));
      const fresh = [...next].filter(k => !this.held.has(k)); this.held = next;
      if (management || this.panelOpen || !contexts.has(this.context)) return {resume: false, forward: []};
      if (this.phase === "needs_takeover") return {resume: false, forward: []};
      let resume = false;
      if (this.phase === "prompt" && fresh.length) {
        this.phase = "active"; this.phaseAt = this.frame; this.quietFrames = 0;
        this.firstInput = {keys: [...next], frame: this.frame}; resume = true;
      }
      return {resume, forward: this.mode === "practice" && this.context !== "replay_watch" &&
        ["active", "settling"].includes(this.phase) ? [...next] : []};
    }
    observe(sample) {
      if (!contexts.has(this.context) || !Number.isInteger(sample.frame)) return;
      if (this.epoch !== null && sample.epoch !== this.epoch) { this.interrupt("场景已变化，本段不评分"); this.lastFrame = null; }
      this.epoch = sample.epoch;
      if (this.lastFrame !== null && (sample.frame < this.lastFrame || sample.frame > this.lastFrame + 1)) {
        this.interrupt("观测不连续，本段不评分"); this.lastFrame = null;
      }
      if (sample.frame === this.lastFrame) return;
      this.frame = sample.frame; this.lastFrame = sample.frame;
      if (!["active", "settling"].includes(this.phase) || this.panelOpen) return;
      if (sample.action) {
        this.actions.push(sample.action);
        this.matched = this.point.options.filter(o => this.actions.every((a, i) => o.actions[i] === a));
        // Two routes may have the same starter. Preserve both until the
        // observed actions distinguish them; physical input alone proves none.
        this.route = this.matched.length === 1 ? this.matched[0] : null;
      }
      if (["hit", "block", "unknown"].includes(sample.contact)) this.contact = sample.contact;
      if (sample.linkMissed) {
        this.missed = true;
        this.notice = {kind: "miss", text: "后续没接上 · 本段继续，不暂停"};
      }
      // Neutral is supplied by a verified game adapter. Never infer an end from
      // one action change, an input gap, hitstop, or a dropped link alone.
      if (sample.neutral === true && sample.sequenceOpen === false) {
        this.quietFrames++; this.phase = "settling";
        if (this.quietFrames >= 12) this.finish();
      } else { this.quietFrames = 0; this.phase = "active"; }
    }
    finish() {
      if (!["active", "settling"].includes(this.phase)) return false;
      const complete = this.matched.some(o => o.actions.length === this.actions.length);
      this.result = {mode: this.mode, topic: this.point.topic, route: this.route && this.route.id,
        complete, missed: this.missed, contact: this.contact, grade: "observation_only",
        text: this.missed ? "本段结束：后续漏接，下次继续练" : complete && this.contact === "hit" ?
          "本段动作已接完，观察到命中" : complete ? "本段动作已完成，接触结果仍需核对" : "本段结束：保留实际选择，不凭按键判错"};
      this.records.push({...this.result}); this.records = this.records.slice(-128);
      this.commitSettings();
      this.phase = "observing"; this.point = null; this.route = null; this.notice = null;
      this.quietFrames = 0; return true;
    }
    interrupt(reason) {
      if (["active", "settling", "prompt", "needs_takeover"].includes(this.phase)) this.notice = {kind: "unknown", text: reason};
      this.commitSettings();
      this.point = null; this.route = null; this.actions = []; this.matched = [];
      this.phase = contexts.has(this.context) ? "observing" : "blocked"; this.quietFrames = 0;
    }
    stop() { this.interrupt("教练已停止，输入已交还"); this.phase = "stopped"; }
    get paused() { return this.phase === "prompt" || this.phase === "needs_takeover"; }
    get hudVisible() { return contexts.has(this.context) && (Boolean(this.point) || Boolean(this.result) || Boolean(this.notice)); }
  }
  const api = {LessonFlow};
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.CoachLesson = api;
})(typeof window === "object" ? window : globalThis);
