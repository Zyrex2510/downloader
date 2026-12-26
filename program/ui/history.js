// The videos and links that were opened before, by day, with a search and a small menu for each.

import { capital, clock, cover, day, el, icon, keep, keepFocus, nameOf, post, size, thumb, walk } from "./core.js";
import { attempt, toast, undoable } from "./message.js";
import { isBusy, jobsOnShow, lookUp, state } from "./state.js";
import { language, t } from "./text.js";

const $ = id => document.getElementById(id);
const STEP = 60;              // this many entries at a time
const plays = piece => piece.kind === "video" || piece.kind === "music";

const removed = new Map();    // entries that can still be brought back: id -> when they were used last
let rows = new Map();
let limit = STEP, filter = "all";
let news = null;              // the file that was saved last, to point at it

export function showHistory() {
  const words = $("search").value.toLowerCase().split(/\s+/).filter(Boolean), known = state.history.filter(link => removed.get(link.id) !== link.at);
  const wanted = known.filter(link => {
    const text = `${link.title} ${link.author} ${link.url}`.toLowerCase();
    if (!words.every(word => text.includes(word))) return false;
    return filter === "all" || (filter === "links" ? !link.saved.length : link.saved.some(piece => piece.kind === filter));
  });
  const lines = new Map();
  let today;
  for (const link of wanted.slice(0, limit)) {
    if (today !== (today = day(link.at))) lines.set(`day ${today}`, today);
    lines.set(link.id, link);
  }
  if (wanted.length > limit) lines.set("more", null);
  if (!wanted.length) lines.set(`none ${known.length ? words.join(" ") || "filter" : "yet"}`, known.length ? words : null);
  keep($("days"), rows, lines, value => typeof value === "string" ? heading(value) : value?.id ? entry(value) : value || !known.length ? nothing(value) : more());
  $("history").classList.toggle("fresh", !known.length);
  news = null;
  if (owner && place(owner) !== at) menu.hidePopover();
  keepFocus();
}

/** Draws every row again, after a change of the language. */
export function drawHistory() {
  rows = new Map();
  $("days").replaceChildren();
  $("filter").replaceChildren(...Object.entries({ all: "all", video: "filterVideo", music: "filterMusic", links: "filterLinks" }).map(([value, name]) => el("label", {},
    el("input", { class: "unseen", type: "radio", name: "filter", id: `filter-${value}`, checked: value === filter, onchange: () => { filter = value; limit = STEP; showHistory(); } }), t(name))));
  showHistory();
}

const heading = name => ({ node: el("li", { class: "day" }, el("h3", {}, name)) });

const more = () => ({ node: el("li", { class: "nothing" }, el("button", { class: "edged", onclick: ({ target }) => {
  const entry = target.closest("li").previousElementSibling;
  limit += STEP;
  showHistory();
  entry.nextElementSibling?.querySelector(".name")?.focus({ preventScroll: true });
} }, t("more"))) });

function nothing(words) {
  if (!words) return { node: el("li", { class: "nothing" }, t("empty")) };
  return { node: el("li", { class: "nothing" }, el("p", {}, words.length ? t("nothingFound", { text: $("search").value.trim() }) : t("nothingHere")), el("button", { class: "edged", onclick: reset }, t("showAll"))) };
}

function reset() {
  $("search").value = "";
  filter = "all";
  $("filter-all").checked = true;
  showHistory();
}

// --- One entry ---------------------------------------------------------------------------

function entry() {
  const node = el("li", { class: "item" });
  let last;
  return { node, update(link) {
    const files = link.saved.filter(piece => !piece.missing), jobs = files.length ? [] : jobsOnShow().filter(job => job.link === link.id);
    const now = jobs.some(isBusy) ? t("nowTitle") : jobs.some(job => job.state === "paused") ? capital(t("paused")) : jobs.length ? t("failed") : "";
    if (files.some(piece => piece.id === news)) flash(node);
    if (last === (last = JSON.stringify([link, now]))) return;
    draw(node, link, files, now);
  } };
}

function draw(node, link, files, now) {
  const latest = files.findLast(plays) ?? files.at(-1), gone = link.saved.length > 0 && !latest, act = () => latest ? open(latest) : again(link);
  const [mark, main] = !latest ? ["get", t(gone ? "saveAgain" : "choose")] : latest.files > 1 ? ["folder", t("showInFolder")] : plays(latest) ? ["play", t("play")] : [latest.kind, t("open")];
  const length = link.list ? link.count : link.seconds ? clock(link.seconds) : "", told = (sign, words) => el("span", {}, icon(sign), words), was = link.saved.at(-1);
  const about = now || (gone ? [told(was.kind, nameOf(was)), told("lost", t("missing"))] : !latest ? t("notSaved") : pieces(files).map(piece => told(piece.kind, said(piece, files))));
  node.dataset.state = gone ? "gone" : latest ? "saved" : "";
  node.replaceChildren(
    el("button", { class: "thumb", tabindex: "-1", "aria-label": `${main}, ${link.title}`, "data-tip": main, onclick: act },
      link.cover && thumb(cover({ link: link.id })), el("span", { class: "round" }, icon(mark)),
      length && el("span", { class: "length" }, link.list && icon("pile"), length)),
    el("button", { class: "name", "aria-haspopup": "menu", onclick: event => openMenu(event, node, options(link, files, gone, act)), ondblclick: () => { if (pressed === node) { menu.hidePopover(); act(); } } },
      el("b", {}, link.title), el("span", { class: "meta" }, about)),
    icon("dots"));
  node.oncontextmenu = event => { event.preventDefault(); openMenu(event, node, options(link, files, gone, act), event.clientX); };
  if (owner === node) menu.hidePopover();  // its choices may be out of date
}

/** Opens the link again. If its file was lost, that one is saved again. */
const again = link => lookUp(link.url, link.list ? undefined : link.saved.at(-1));

/** The files of an entry without repetitions, the newest of each. */
const pieces = files => files.filter((piece, i) => files.findLastIndex(other => nameOf(other) === nameOf(piece)) === i);

const said = (piece, files) => pieces(files).length > 1 ? nameOf(piece) : [nameOf(piece), size(piece.size)].filter(Boolean).join(", ");

/** Opens a saved file. Several files, such as a saved playlist, are shown in their folder. */
export const open = (piece, what = piece.files > 1 ? "folder" : "file") => attempt(async () => {
  try {
    await post("open", { what, piece: piece.id });
  } catch (error) {
    if (error.code === "file_missing") document.dispatchEvent(new Event("files-changed"));
    throw error;
  }
});

/** The entry that was pressed last. When something above the history goes away, the second press of a pair may land on an entry. */
let pressed = null;
document.addEventListener("click", event => { if (event.detail < 2) pressed = event.target.closest(".item"); }, true);

function flash(node) {
  node.classList.remove("new");
  void node.offsetWidth;  // starts the animation again
  node.classList.add("new");
}

// --- The menu of an entry ------------------------------------------------------------------

const menu = walk($("menu"));
const place = node => node.getBoundingClientRect().top;
let owner = null, at = 0;     // the entry whose menu is open, and where it was then
let last = null, closed = 0;  // the one before, and when its menu was closed

function options(link, files, gone, act) {
  const single = pieces(files).filter(piece => piece.files === 1).reverse().slice(0, 5);
  const naming = piece => single.length > 1 ? t(plays(piece) ? "playThis" : "openThis", { name: nameOf(piece) }) : t(plays(piece) ? "play" : "open");
  return [
    ...single.map(piece => [plays(piece) ? "play" : piece.kind, naming(piece), () => open(piece)]),
    files.length && ["folder", t("showInFolder"), () => open(files.at(-1), "folder")],
    [gone ? "again" : "get", t(files.length ? "another" : gone ? "saveAgain" : "choose"), () => gone ? again(link) : lookUp(link.url)],
    ["copy", t("copyLink"), () => navigator.clipboard.writeText(link.url).then(() => toast(t("copied")), () => {})],
    ["close", t("remove"), () => remove(link, files)],
  ].filter(Boolean);
}

/** Opens under its entry, or above it at the foot of the window, so that it never lies under the pointer. */
function openMenu(event, node, items, x) {
  if (last === node && closed >= event.timeStamp) return;  // this press has just closed it
  menu.replaceChildren(...items.map(([sign, name, run]) => el("button", { role: "menuitem", onclick: () => { menu.hidePopover(); run(); } }, icon(sign), name)));
  menu.showPopover();
  const box = node.getBoundingClientRect(), { offsetWidth: width, offsetHeight: height } = menu, above = box.bottom + height + 8 > innerHeight;
  menu.style.left = `${Math.max(8, Math.min(innerWidth - width - 8, x ?? box.right - width))}px`;
  menu.style.top = `${Math.max(8, above ? box.top - height - 2 : box.bottom + 2)}px`;
  node.classList.add("open");
  menu.firstElementChild.focus({ preventScroll: true });
  owner = node;
  at = place(node);
}

menu.addEventListener("beforetoggle", event => {
  if (event.newState !== "closed") return;
  closed = performance.now();
  owner?.classList.remove("open");
  last = owner;
  owner = null;
});
menu.addEventListener("keydown", event => { if (event.key === "Tab") menu.hidePopover(); });
for (const type of ["scroll", "resize"]) addEventListener(type, () => { if (owner && place(owner) !== at) menu.hidePopover(); }, true);  // it would hang beside another entry

function remove(link, files) {
  removed.set(link.id, link.at);
  showHistory();
  undoable(t(files.length ? "removedFile" : "removed"), () => {
    removed.delete(link.id);
    showHistory();
    rows.get(link.id)?.node.querySelector(".name").focus({ preventScroll: true });
  }, async () => {
    if (!state.history.some(one => one.id === link.id && one.at === link.at)) return removed.delete(link.id);  // it was opened again meanwhile
    await attempt(() => post("history", { action: "remove", link: link.id }));
  });
}

// --- Pointing at a file ----------------------------------------------------------------------

/** Points at a file that was just saved, the next time the history is drawn. */
export const notice = piece => { news = piece; };

/** Scrolls to a saved file, after a click on its Windows notification. */
export function pointAt(piece) {
  const at = state.history.findIndex(link => link.saved.some(one => one.id === piece));
  if (at < 0) return;
  limit = Math.max(limit, at + 1);
  reset();
  const node = rows.get(state.history[at].id)?.node;
  if (!node) return;  // it was removed a moment ago
  node.scrollIntoView({ block: "center" });
  flash(node);
}

walk($("days"), ".name");
$("search").oninput = () => { limit = STEP; showHistory(); };
addEventListener("focus", showHistory);  // it may be another day by now
