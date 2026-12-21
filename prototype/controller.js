/* Input contract for the offline interaction prototype. Not an SF6 input hook. */
(function (root) {
  "use strict";
  const directions = ["up", "down", "left", "right"];
  const commands = {up: "toggle", down: "stop", left: "retry", right: "bookmark"};
  const buttonNames = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "View", "Menu", "LS", "RS"];
  // A verified snapshot is supplied by an adapter. This prototype cannot read SF6 settings.
  function resolveModifier(binding, environment = {}) {
    const valid = binding && binding.verified === true && binding.device === "gamepad" &&
      typeof environment.controllerId === "string" && environment.controllerId.length > 0 &&
      typeof environment.build === "string" && environment.build.length > 0 &&
      binding.controllerId === environment.controllerId && binding.build === environment.build &&
      binding.context === environment.context && ["training", "replay"].includes(environment.context) &&
      Number.isInteger(binding.button) && binding.button >= 0 && binding.button < buttonNames.length;
    return valid ? {button: binding.button, label: `Func（${buttonNames[binding.button]}）`, source: "native", reserveModifier: false}
      : {button: 8, label: "View", source: "fallback", reserveModifier: true};
  }
  class Chords {
    constructor(reserveModifier = true) { this.previous = {}; this.releaseRequired = false; this.capturing = false; this.reserveModifier = reserveModifier; }
    reset() { this.previous = {}; this.releaseRequired = true; this.capturing = false; }
    update(input, allowed) {
      const pressed = directions.filter(key => !!input[key]);
      if (!allowed) {
        this.previous = {...input};
        this.releaseRequired = true;
        this.capturing = false;
        return {command: null, consume: false};
      }
      if (this.releaseRequired) {
        this.previous = {...input};
        if (!input.modifier && pressed.length === 0) this.releaseRequired = false;
        return {command: null, consume: false};
      }
      let command = null;
      if (input.modifier && this.previous.modifier) {
        if (input.down && !this.previous.down) command = "stop";
        else if (pressed.length === 1 && !this.previous[pressed[0]]) command = commands[pressed[0]];
      }
      if (input.modifier && (this.reserveModifier || (this.previous.modifier && pressed.length))) this.capturing = true;
      if (!input.modifier && pressed.length === 0) this.capturing = false;
      const consume = this.capturing;
      this.previous = {...input};
      return {command, consume};
    }
  }
  const api = {Chords, resolveModifier};
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.CoachInput = api;
})(typeof window === "object" ? window : globalThis);
