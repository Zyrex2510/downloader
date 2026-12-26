// Only a part of a video: two handles on a ruler as long as the video, and the same two times to type.

import { clock, el, readClock } from "./core.js";
import { t } from "./text.js";

const RULERS = [[5, 1], [10, 2], [15, 3], [30, 5], [60, 10], [120, 30], [300, 60], [600, 120], [900, 180], [1800, 300], [3600, 600], [7200, 1800], [14400, 3600]];  // seconds between the times, and between the marks

/** `part` is [from, to] in seconds or null for the whole video, and so is what `onChange` gets. */
export function strip(total, part, onChange) {
  const ends = { from: 0, to: 1 }, sliders = {}, fields = {}, scale = ruler(total);
  let before = part;  // the part before somebody began to type
  const whole = el("button", { class: "text", onclick: () => { set(0, total); sliders.from.focus({ focusVisible: false }); } }, t("wholeVideo"));

  function set(from, to, typing) {
    part = from <= 0 && Math.round(to) >= Math.round(total) ? null : [from, to];
    show(typing);
    onChange(part);
  }
  function move(end, value) {
    const [from, to] = part ?? [0, total];
    if (end === "from") set(Math.max(0, Math.min(value, to - 1)), to);
    else set(from, Math.min(total, Math.max(value, from + 1)));
  }
  /**
   * A typed time counts at once. A start after the end, or an end before the start, takes the other one along,
   * so that the next piece is as long as the last. "1:00-1:30" sets both.
   */
  function type(end, text, done) {
    const [from, to] = before ?? [0, total], times = text.split(/\s*[-–—]\s*/).map(readClock), [value] = times, typing = !done && end;
    if (times.length === 2 && times[0] < times[1] && times[1] <= total) set(...times, typing);
    else if (times.length > 1 || Number.isNaN(value)) return done && complain(end);
    else if (end === "from") {
      const start = Math.min(value, total - 1);
      set(start, start < to ? to : Math.min(total, start + to - from), typing);
    } else {
      const stop = Math.min(total, Math.max(value, 1));
      set(stop > from ? from : Math.max(0, stop - to + from), stop, typing);
    }
    if (done) before = part;
  }
  function complain(end) {
    fields[end].setAttribute("aria-invalid", "true");
    help.hidden = false;
  }

  /** What somebody is still `typing` stays as it is. */
  function show(typing) {
    const now = part ?? [0, total];
    for (const end of ["from", "to"]) {
      const value = now[ends[end]];
      track.style.setProperty(`--${end}`, value / total);
      sliders[end].value = value;
      sliders[end].setAttribute("aria-valuetext", clock(value));
      if (end !== typing) fields[end].value = clock(value);
      fields[end].removeAttribute("aria-invalid");
    }
    help.hidden = true;
    track.classList.toggle("cut", Boolean(part));
    whole.hidden = !part;
    const near = 26 / (track.clientWidth || 380) * total;  // a time under a handle could not be read
    for (const time of scale.querySelectorAll("span")) time.classList.toggle("under", Boolean(part) && now.some(value => Math.abs(time.dataset.at - value) < near));
  }

  for (const end of ["from", "to"]) {
    sliders[end] = el("input", { type: "range", min: 0, max: Math.ceil(total), step: 1, "aria-label": t(end), oninput: event => move(end, Number(event.target.value)) });
    fields[end] = el("input", { class: "field", autocomplete: "off", spellcheck: "false", onfocus: event => { before = part; event.target.select(); },
      oninput: event => type(end, event.target.value),
      onchange: event => type(end, event.target.value, true),
      onkeydown: event => {
        const step = { ArrowUp: 1, ArrowDown: -1 }[event.key];
        if (!step) return;
        event.preventDefault();
        move(end, (part ?? [0, total])[ends[end]] + step);
        before = part;
      } });
  }
  const help = el("p", { class: "help", role: "status", hidden: true }, t("timeLike"));
  const track = el("div", { class: "strip" }, el("div", { class: "keep" }), scale, sliders.from, sliders.to);
  show();
  return [
    el("header", {}, el("h2", {}, t("part")), whole),
    track,
    el("div", { class: "times" }, ["from", "to"].map(end => el("label", {}, t(end), fields[end])), help),
  ];
}

function ruler(total) {
  const [far, near] = RULERS.find(([far]) => total / far <= 5.6) ?? RULERS.at(-1), marks = [];
  for (let at = near; at < total; at += near) {
    const css = { left: `${at / total * 100}%` };
    marks.push(el("i", { class: at % far ? undefined : "far", css }));
    if (at % far === 0 && at / total > .04 && at / total < .96) marks.push(el("span", { css, "data-at": at }, clock(at)));
  }
  return el("div", { class: "ruler", "aria-hidden": "true" }, marks);
}
