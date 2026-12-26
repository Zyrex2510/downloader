// Talks to the program and to the window around the page, and formats numbers and dates.

import { IN_UZBEK, language, t } from "./text.js";

const key = document.querySelector("meta[name=key]").content;
const withKey = path => `/api/${path}${path.includes("?") ? "&" : "?"}key=${encodeURIComponent(key)}`;

// --- The program ---------------------------------------------------------------

export class Problem extends Error {
  constructor(code, detail = "") {
    super(code);
    this.code = code;
    this.detail = detail;
  }
}

async function read(request) {
  const reply = await request.catch(() => { throw new Problem("stopped"); });
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw new Problem(data.error ?? "unknown", data.detail);
  return data;
}

export const get = path => read(fetch(withKey(path)));

export const post = (path, body = {}, signal) => read(fetch(`/api/${path}`, {
  method: "POST",
  headers: { "Content-Type": "application/json", "X-Key": key },
  body: JSON.stringify(body),
  signal,
  keepalive: path === "history" || path === "jobs",  // these may be sent while the window closes
}));

export const cover = query => withKey(`cover?${new URLSearchParams(query)}`);

/** Calls onChange with every update the program pushes, and onLost once it stays silent. */
export function listen(onChange, onLost) {
  const source = new EventSource(withKey("events"));
  let lost;
  source.onmessage = event => {
    clearTimeout(lost);
    lost = undefined;
    onChange(JSON.parse(event.data));
  };
  source.onerror = () => {
    lost ??= setTimeout(() => { source.close(); onLost(); }, 6000);
  };
}

// --- The window ----------------------------------------------------------------
// Downloader.exe shows this page in its own window. In a normal browser there is
// no window to talk to, and the features that need one stay hidden.

const view = window.chrome?.webview;
const handlers = new Map();

export const host = {
  present: Boolean(view),
  send: message => view?.postMessage(message),
  on: (type, handler) => handlers.set(type, handler),
  /** Sends a message and waits for the answer of the given type. */
  ask: (message, answer) => new Promise(resolve => {
    handlers.set(answer, resolve);
    view.postMessage(message);
  }),
};

view?.addEventListener("message", event => handlers.get(event.data?.type)?.(event.data));

// --- Numbers, dates and names ----------------------------------------------------

export const capital = text => text[0].toUpperCase() + text.slice(1);

const unit = (value, name, digits) => new Intl.NumberFormat(language(), {
  style: "unit", unit: name, maximumFractionDigits: digits, minimumFractionDigits: digits,
}).format(value).replace(" ", "\u00a0");  // number and unit stay together in one line

export function size(bytes) {
  if (!bytes) return "";
  if (bytes >= 1e9) return unit(bytes / 1e9, "gigabyte", 1);
  return bytes < 1e5 ? unit(Math.ceil(bytes / 1e3), "kilobyte", 0) : unit(bytes / 1e6, "megabyte", bytes >= 1e7 ? 0 : 1);
}

export const speed = bytes => bytes < 1e5 ? unit(bytes / 1e3, "kilobyte-per-second", 0) : unit(bytes / 1e6, "megabyte-per-second", 1);

export function clock(seconds) {
  const whole = Math.max(0, Math.round(seconds));
  const [h, m, s] = [Math.floor(whole / 3600), Math.floor(whole / 60) % 60, whole % 60];
  const two = n => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

/** Reads "1:05", "1.05", "1 05", "65" or "1:02:03" as seconds; NaN when it is not a time. */
export function readClock(text) {
  const parts = text.trim().split(/\s*[:.,\s]\s*/);
  if (parts.length > 3 || !parts.every(part => /^\d+$/.test(part))) return NaN;
  return parts.reduce((total, part) => total * 60 + Number(part), 0);
}

export function day(epoch) {
  const date = new Date(epoch * 1000), now = new Date();
  const midnight = d => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const ago = Math.round((midnight(now) - midnight(date)) / 86400000);
  if (ago <= 0) return t("today");
  if (ago === 1) return t("yesterday");
  const parts = { day: "numeric", month: "long" };
  if (date.getFullYear() !== now.getFullYear()) parts.year = "numeric";
  return date.toLocaleDateString(language(), parts);
}

const names = new Map();

/** The name of a subtitle language in the language of the interface. */
export function languageName(code, fallback) {
  if (language() === "uz") {
    const [main, ...place] = code.split("-"), name = IN_UZBEK[main];
    return name ? [name, ...place.map(part => `(${IN_UZBEK[part] ?? part})`)].join(" ") : fallback;
  }
  if (!names.has(language())) names.set(language(), new Intl.DisplayNames(language(), { type: "language" }));
  try {
    const name = names.get(language()).of(code);
    return name && name !== code ? capital(name) : fallback;
  } catch {
    return fallback;
  }
}

/** What a download or a saved file is called: "1080p", "MP3, 1:00 to 1:15", "Subtitles, English". */
export function nameOf({ kind, choice, label, part }) {
  const name = kind === "picture" ? t("picture") : kind === "subtitles" ? `${t("subtitles")}, ${languageName(choice.replace(/-orig$/, ""), label)}` : label === "best" ? t("best") : label;
  return part ? `${name}, ${t("range", { from: clock(part[0]), to: clock(part[1]) })}` : name;
}

/** What a download is doing right now. */
export function doing({ state, part, choice }) {
  if (state === "finishing") return t(part ? "cutting" : choice === "mp3" ? "converting" : "finishing");
  return t(state === "downloading" ? "saving" : state);
}

// --- Building the page -------------------------------------------------------------

/** el("button", {class: "row", onclick}, "text", child) makes an element; text is never read as HTML. */
export function el(tag, attributes = {}, ...children) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) made[name] = value;
    else if (name === "css") Object.entries(value).forEach(([property, set]) => made.style.setProperty(property, set));
    else made.setAttribute(name, value === true ? "" : value);
  }
  made.append(...children.flat().filter(child => child !== undefined && child !== null && child !== false));
  return made;
}

/** Tries one address after the other. A picture shows once it is there, so that nothing broken is ever seen. */
async function load(image, addresses) {
  for (const address of addresses) {
    const there = await new Promise(done => { image.onload = () => done(true); image.onerror = () => done(false); image.src = address; });
    if (there) return image.classList.add("there");
  }
}

/** A cover, from the first address that has one. */
export function picture(...addresses) {
  const image = el("img", { alt: "", draggable: "false" });
  load(image, addresses);
  return image;
}

const waiting = [];
let loading = 0;

/** The same for one of many. Only two of them load at a time: a browser has few connections, and a button that is pressed needs one. */
export function thumb(...addresses) {
  const image = el("img", { alt: "", draggable: "false" });
  waiting.push([image, addresses]);
  setTimeout(loadNext);  // by then it has its place on the page
  return image;
}

async function loadNext() {
  if (loading > 1 || !waiting.length) return;
  const [image, addresses] = waiting.shift();
  loading++;
  if (image.isConnected) await load(image, addresses);  // or else its list was closed
  loading--;
  loadNext();
}

/** Lets the arrow keys walk through the buttons in a box. */
export function walk(box, buttons = "button") {
  box.addEventListener("keydown", event => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key], all = [...box.querySelectorAll(buttons)].filter(one => one.offsetParent);
    if (!step || !all.includes(event.target)) return;
    event.preventDefault();
    all[(all.indexOf(event.target) + step + all.length) % all.length].focus();
  });
  return box;
}

/** Keeps one row for everything in `wanted`, a map, and in its order. Rows that are there already stay as they are. */
export function keep(box, rows, wanted, make) {
  for (const [key, row] of rows) {
    if (wanted.has(key)) continue;
    row.node.remove();
    rows.delete(key);
  }
  let next = box.firstElementChild;
  for (const [key, value] of wanted) {
    if (!rows.has(key)) rows.set(key, make(value));
    const { node, update } = rows.get(key);
    update?.(value);
    if (node === next) next = next.nextElementSibling; else box.insertBefore(node, next);
  }
}

// --- The keyboard --------------------------------------------------------------------

let last = null, around = [];  // what has the keyboard, and the boxes around it with its place in each of them

document.addEventListener("focusin", ({ target }) => {
  last = target;
  around = [];
  for (let node = target; node.parentElement; node = node.parentElement) around.push([node.parentElement, [...node.parentElement.children].indexOf(node)]);
});
document.addEventListener("focusout", ({ target }) => setTimeout(() => {
  if (target === last && document.activeElement === document.body && target.checkVisibility()) last = null;  // somebody pressed beside it
}));

/** When a button goes away while it has the keyboard, its neighbour takes over, or else the link box. */
export function keepFocus() {
  if (!last || last.checkVisibility()) return;
  for (const [box, place] of around) {
    if (box.matches("main, body")) break;
    if (!box.checkVisibility()) continue;
    const all = [...box.querySelectorAll("button:not([tabindex='-1'], :disabled)")].filter(one => one.checkVisibility());
    const next = all.find(one => box.children[place]?.compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING) ?? (box.matches("aside") ? null : all.at(-1));
    if (next) return next.focus({ preventScroll: true });
  }
  document.getElementById("link").focus({ preventScroll: true });
}

/** A copy of one of the drawings in index.html. */
export const icon = name => svg("svg", { class: "icon", "aria-hidden": "true" }, svg("use", { href: `#i-${name}` }));

/** The same as el(), for drawings. */
export function svg(tag, attributes = {}, ...children) {
  const made = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) made.setAttribute(name, value);
  made.append(...children);
  return made;
}
