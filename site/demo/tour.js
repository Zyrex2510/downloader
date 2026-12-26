// The hand that shows how the app is used. It plays six short acts on the app's real controls, the way a person would: it glides to
// a button, presses it, and waits for what the app does. As soon as somebody presses or types something in this window, the hand lets go.
// The page around this one asks for the acts; the messages between the two are at the end.

import "./app.js";  // goes on once the app has started
import { svg } from "./core.js";
import { copy, rewind } from "./pretend.js";
import { savedFrom } from "./state.js";

const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const calm = matchMedia("(prefers-reduced-motion: reduce)");

// --- The six acts ---------------------------------------------------------------------

const acts = {
  async video() {
    await paste("video");
    await save("1080p");
  },
  async music() {
    await paste("reel");
    await save("MP3");
  },
  async part() {
    await paste("video");
    await drag("from", 60);
    await drag("to", 90);
    await save("1080p");
  },
  async playlist() {
    savedFrom.clear();  // or the app would know from the last time that these videos are saved
    await paste("playlist");
    await press(() => document.querySelector(".order .go"));
    await until(() => all(".videos li").every(row => row.dataset.state === "saved"), 20000);
    await rest(900);
  },
  async again() {
    tidy();
    rewind("old");
    await write(() => $("search"), "spring");
    await until(() => all(".item").length === 1);
    await rest(300);
    await press(() => document.querySelector(".item .name"));
    await press(() => $("menu").querySelector("[href='#i-get']")?.closest("button"));
    await until(isOpen);
    await rest(1200);
  },
  async theme() {
    await press(() => $("theme"));
    await rest(900);
  },
};

/** About how long they take, in milliseconds. Meanwhile a row on the page around this one fills up. */
const LASTS = { video: 8400, music: 7400, part: 9700, playlist: 9300, again: 6700, theme: 1900 };

/** Pastes the link of a sample into an empty window, and waits until the sheet has opened around it. */
async function paste(sample) {
  tidy();
  rewind(sample);
  copy(sample);
  await press(() => $("go"));
  await until(isOpen);
  await rest(350);
}

const isOpen = () => ["single", "list"].includes($("main").dataset.view) && !$("sheet").matches(".moving");

/** Saves what is on show in a quality, unless the app does that by itself already, and waits until it is there. */
async function save(name) {
  const row = () => all(".choices .choice").find(one => one.querySelector("b").textContent === name);
  await press(() => row()?.querySelector(".end"), () => row().dataset.state === "ready");
  await until(() => row()?.dataset.state === "saved");
  await rest(900);
}

/** Puts away whatever is open or written in the window, with the app's own buttons for that. */
function tidy() {
  if ($("menu").matches(":popover-open")) $("menu").hidePopover();
  if (!$("settings").hidden) $("close-settings").click();
  enter($("search"), "");
  document.querySelector("#filter input").click();
  $("days").scrollTop = 0;
  for (let i = 0; i < 3 && !$("clear").hidden; i++) $("clear").click();  // first it stops a search, then it closes what is on show
}

// --- What the hand can do ----------------------------------------------------------------

const OVER = Symbol("The act is over");

/** Waits for the next picture. Everything an act waits for comes through here, so it ends here once it has been stopped. */
const frame = () => new Promise((go, end) => {
  const mine = playing;
  requestAnimationFrame(() => {
    if (playing !== mine) return end(OVER);
    mark("hand-over", under());
    report();
    go();
  });
});

async function rest(time) {
  const end = performance.now() + time;
  while (performance.now() < end) await frame();
}

/** Watches the page until something is true. If nothing comes of it, the act ends. */
async function until(test, limit = 8000) {
  const end = performance.now() + limit;
  while (!test()) {
    if (performance.now() > end) throw OVER;
    await frame();
  }
}

/** Looks for something the hand is going to. If the app has put it away, the act ends. */
function seen(find) {
  const node = find();
  if (!node?.checkVisibility()) throw OVER;
  return node;
}

/** Where to press something: beside its words rather than on them, so that they stay readable. */
function beside(node) {
  const { x, y, width, height } = node.getBoundingClientRect();
  return { x: x + width * .8, y: y + height * .6 };
}

const away = ({ x, y }) => Math.hypot(x - spot.x, y - spot.y);

/** The way an arm moves: slowly off, quickly along, and slowly in. */
const ease = share => share ** 3 * (share * (share * 6 - 15) + 10);

/** Moves to something on a slight curve, and scrolls it into sight on the way. It may move or be drawn again meanwhile. */
async function glide(find, place = beside, along) {
  await until(() => find()?.checkVisibility());
  const from = spot, to = place(find()), side = to.y - from.y > to.x - from.x ? 1 : -1;  // the curve bends up and to the left, away from the elbow
  const time = calm.matches ? 0 : 350 + 350 * Math.min(1, away(to) / 700), start = performance.now();
  for (let share = 0; share < 1;) {
    await frame();
    const node = seen(find), before = ease(share);
    share = time ? Math.min(1, (performance.now() - start) / time) : 1;
    const now = ease(share), bend = Math.sin(Math.PI * now) * .06 * side;
    scroll(node, (now - before) / (1 - before));
    const { x, y } = place(node), dx = x - from.x, dy = y - from.y;
    move(from.x + dx * now - dy * bend, from.y + dy * now + dx * bend);
    along?.(now);
  }
}

/** Scrolls the box around something by a share of what is left until all of it is in sight. */
function scroll(node, share) {
  const box = node.closest(".scrolls, .content");
  if (!box) return;
  const around = box.getBoundingClientRect(), own = (node.closest(".part, .choice") ?? node).getBoundingClientRect();
  box.scrollTop += share * (Math.max(0, own.bottom + 14 - around.bottom) + Math.min(0, own.top - 14 - around.top));
}

/** Goes to something and rests there for a moment. If it has moved away meanwhile, the hand goes after it. */
async function reach(find, place = beside) {
  do {
    await glide(find, place);
    await rest(calm.matches ? 600 : 150);
  } while (away(place(seen(find))) > 3);
}

/** Presses a button, if that is still needed once the hand is there. */
async function press(find, needed = () => true) {
  await reach(find);
  if (!needed()) return;
  await down();
  seen(find).closest("button").click();
  up();
}

const HANDLE = 12;  // how wide the two handles on the strip are, in pixels

/** Where the handle of a slider stands for a value. Its middle never gets quite to the ends. */
const standing = value => slider => {
  const { x, width } = slider.getBoundingClientRect();
  return { x: x + HANDLE / 2 + (width - HANDLE) * value / slider.max, y: beside(slider).y };
};

/** Takes one end of the strip under the video and pulls it to a time. */
async function drag(end, time) {
  const slider = () => document.querySelector(end === "from" ? ".strip input" : ".strip input:last-of-type"), begin = Number(slider().value);
  await reach(slider, standing(begin));
  await down();
  await glide(slider, standing(time), now => enter(slider(), Math.round(begin + (time - begin) * now)));
  await rest(120);
  up();
  await rest(80);
}

/** Writes into a box, letter by letter. */
async function write(find, text) {
  await reach(find);
  await down();
  mark("hand-in", [find()]);
  up();
  await rest(250);
  for (const letter of text) {
    enter(find(), find().value + letter);
    await rest(90 + 80 * Math.random());
  }
}

/** Puts a value into a box or slider, and tells the app like the browser would. */
function enter(input, value) {
  if (input.value === `${value}`) return;
  input.value = value;
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

// --- The hand itself ------------------------------------------------------------------------

const look = new CSSStyleSheet();
look.replaceSync(`
  .hand { position: fixed; inset: 0 auto auto 0; margin: 0; border: 0; padding: 0; width: 0; height: 0; overflow: visible; background: none; pointer-events: none; }
  .hand svg { position: absolute; left: -1.5px; top: -1.5px; transform-origin: 1.5px 1.5px; filter: drop-shadow(0 1px 1.5px rgb(0 0 0 / .35)); }
  .hand i { position: absolute; left: -19px; top: -19px; box-sizing: border-box; width: 38px; height: 38px; border: 2.5px solid light-dark(#c47a0c, #fdbb42); border-radius: 50%; opacity: 0; }
`);
document.adoptedStyleSheets = [look];

const hand = document.createElement("div"), ring = document.createElement("i"), pointer = svg("svg", { width: 21, height: 31, viewBox: "-1 -1 14 20.7" },
  svg("path", { d: "M0 0v16.4l3.9-3.7 2.5 5.8 2.5-1.1-2.5-5.6h5.4z", fill: "#fff", stroke: "#111", "stroke-width": .9, "stroke-linejoin": "round" }));
hand.className = "hand";
hand.setAttribute("aria-hidden", "true");
hand.popover = "manual";  // so that it can lie above the app's menu, which is one too
hand.append(ring, pointer);
document.body.append(hand);

let spot = null;   // where its tip is
let held = false;  // whether it presses

function move(x, y) {
  spot = { x, y };
  hand.style.translate = `${x}px ${y}px`;
}

const animate = (node, frames, duration) => node.animate(frames, { duration: calm.matches ? 0 : duration, easing: "ease-out", fill: "forwards" });

async function down() {
  held = true;
  mark("hand-in");
  mark("hand-down", under());
  animate(ring, [{ opacity: 0, scale: .25 }, { opacity: 1, scale: .55 }], 90);
  animate(pointer, [{ scale: 1 }, { scale: .9 }], 90);
  await rest(calm.matches ? 400 : 90);
}

function up() {
  if (!held) return;
  held = false;
  mark("hand-down");
  animate(ring, [{ opacity: 1, scale: .55 }, { opacity: 0, scale: 1 }], 380);
  animate(pointer, [{ scale: .9 }, { scale: 1 }], 160);
  if ($("menu").matches(":popover-open")) { hand.hidePopover(); hand.showPopover(); }  // what is shown last lies on top
}

/** Appears where it was the last time. */
function come() {
  hand.getAnimations().forEach(one => one.cancel());  // it may have been about to leave
  const { x, y } = spot ?? { x: innerWidth * .56, y: innerHeight * .8 };
  move(Math.min(x, innerWidth - 30), Math.min(y, innerHeight - 40));
  if (hand.matches(":popover-open")) return;
  hand.showPopover();
  animate(hand, [{ opacity: 0 }, { opacity: 1 }], 160);
}

function leave() {
  up();
  for (const name of ["hand-over", "hand-in"]) mark(name);
  animate(hand, [{ opacity: 0 }], 160).onfinish = () => hand.hidePopover();
}

/** What the hand points at: an element and everything around it. */
function under() {
  const nodes = [];
  for (let node = document.elementFromPoint(spot.x, spot.y); node; node = node.parentElement) nodes.push(node);
  return nodes;
}

/** Gives a class name to these elements, and takes it from all others. */
function mark(name, nodes = []) {
  for (const node of all(`.${name}`)) if (!nodes.includes(node)) node.classList.remove(name);
  for (const node of nodes) node.classList.add(name);
}

// The app's stylesheet shows with :hover, :active and :focus what somebody points at, presses and writes in. The hand is no mouse,
// so each of these rules gets a twin right behind it that listens to a class name instead.
const STATES = { ":hover": ".hand-over", ":active": ".hand-down", ":focus": ".hand-in" };
for (const sheet of document.styleSheets) {
  for (let i = sheet.cssRules.length - 1; i >= 0; i--) {
    const { selectorText = "", cssText } = sheet.cssRules[i], twin = selectorText.replace(/:(hover|active|focus)(?!-)/g, state => STATES[state]);
    if (twin !== selectorText && !twin.includes("scrollbar")) sheet.insertRule(twin + cssText.slice(selectorText.length), i + 1);
  }
}

// --- Playing ----------------------------------------------------------------------------------

let playing = null;  // the act that is being played: its name, when it began, how far it is, and when the page around heard of it last

async function play(name) {
  stop();
  const mine = playing = { name, since: performance.now(), told: -Infinity };
  come();
  report();
  try {
    await acts[name]();
    mine.done = 1;
    await rest(300);
  } catch (error) {
    if (error !== OVER) throw error;
  } finally {
    if (playing === mine) stop();
  }
}

function stop() {
  first.disconnect();
  clearTimeout(soon);
  if (!playing) return;
  playing = null;
  leave();
  tell({ act: null });
}

/** Tells the page around how far the act is, at most ten times a second. */
function report() {
  const time = performance.now(), { name, since, told, done } = playing;
  if (time - told < 100) return;
  playing.told = time;
  tell({ act: name, done: done ?? Math.min(.98, (time - since) / LASTS[name]) });
}

for (const type of ["pointerdown", "keydown"]) addEventListener(type, event => { if (event.isTrusted) stop(); }, true);

// The first act plays by itself, once: when the button that it begins with, and what lies above it, have been in sight for a moment
// and nobody has touched anything.
let soon;
const first = new IntersectionObserver(sights => {
  clearTimeout(soon);
  if (sights.at(-1).intersectionRatio > .9) soon = setTimeout(play, 1200, "video");
}, { threshold: .9, rootMargin: "-240px 0px 0px" });

// --- The page around this one --------------------------------------------------------------------

const tell = message => parent.postMessage(message, location.origin);
const night = matchMedia("(prefers-color-scheme: dark)");
const light = () => ({ light: "light", dark: "dark" })[document.documentElement.dataset.theme] ?? (night.matches ? "dark" : "light");
let shines = light();  // what the page around knows

function tellLight() {
  if (shines !== (shines = light())) tell({ theme: shines });
}
document.addEventListener("settings", tellLight);
night.addEventListener("change", tellLight);

addEventListener("message", ({ source, origin, data }) => {
  if (source !== parent || origin !== location.origin) return;
  if (Object.hasOwn(acts, data?.play)) play(data.play);
  if (data?.stop) stop();
  if (["light", "dark"].includes(data?.theme) && data.theme !== light()) {
    shines = data.theme;
    $("theme").click();
  }
});

// The app moves the keyboard along with what it shows. Here it may do that only while somebody is in this window:
// otherwise it would take the keyboard from the page around, and make that page jump.
for (const [kind, name] of [[HTMLElement, "focus"], [HTMLInputElement, "select"]]) {
  const real = kind.prototype[name];
  kind.prototype[name] = function (...how) { if (document.hasFocus()) real.apply(this, how); };
}

tell({ ready: true });
if (!calm.matches) first.observe($("go"));
