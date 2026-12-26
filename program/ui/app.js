// Starts the page and connects its parts: the link box, the program behind it and the window around it.

import { el, get, host, icon, keepFocus, listen, nameOf, post } from "./core.js";
import * as found from "./found.js";
import { drawHistory, notice, pointAt, showHistory } from "./history.js";
import { drawJobs, showJobs } from "./jobs.js";
import { announce, attempt, settle, toast } from "./message.js";
import { openSettings, showSettings, signIn } from "./settings.js";
import { change, isBusy, jobsOnShow, remember, state } from "./state.js";
import { mayPass, problem, setLanguage, t } from "./text.js";

const $ = id => document.getElementById(id);
const main = $("main"), link = $("link");
const night = matchMedia("(prefers-color-scheme: dark)");

// --- The link box -----------------------------------------------------------------------

let shown = "";       // the link that belongs to what is on show
let asked = "";       // the link that is being looked up right now
let failed = "";      // the link that was refused last
let wish = {};        // what is to be done with the last link once it is found
let refused = "";     // the link that needs somebody to sign in first
let turn = 0;         // counts look-ups, so that a late answer to an old one is ignored
let slow = false;     // whether this one takes longer than usual
let leave = new AbortController();  // hangs up when nobody waits for the answer any more: a browser has few connections
let trouble = null;   // says again what went wrong, in case the language changes

const view = () => main.dataset.view;

function say(text = "", { bad = false, button, detail } = {}) {
  const away = bad && view() !== "start" && el("button", { class: "tool", "aria-label": t("closeThis"), onclick: () => { calm(); link.focus(); } }, icon("close"));
  $("say").classList.toggle("bad", bad);
  $("say").replaceChildren(...[text && el("span", {}, text), button, away, detail && el("small", {}, detail)].filter(Boolean));
}

/** What the page says while a link is looked up, or while nothing special is going on. */
function hint() {
  const preparing = state.program.state === "preparing";
  if (state.program.state === "failed") return say(problem("not_ready"), { bad: true });
  if (asked) return say(preparing ? t("preparing") : slow ? t("slow") : view() === "glimpse" ? "" : t("looking"));
  if (trouble) return trouble();
  const names = { ask: "hint", video: "hintVideo", music: "hintMusic" };
  say(view() === "start" ? t(preparing ? "preparing" : names[state.settings.after_paste]) : "");
}

/** Puts away what went wrong. The box shows the link of what is on show again. */
function calm() {
  if (!trouble) return;
  if (link.value === failed) link.value = shown;
  trouble = null;
  hint();
  nameButtons();
}

const isList = text => /\/playlist\?/.test(text);

/** The empty frame takes the shape of what the link most likely leads to. */
function shape(text) {
  const many = isList(text) || (text.match(/https?:\/\//g) ?? []).length > 1;
  $("slot").dataset.shape = many ? "pile" : /\/shorts\/|instagram\.com\/(reel|tv)/.test(text) ? "tall" : "wide";
}

function look(text) {
  asked = text;
  main.classList.toggle("busy", Boolean(text));
  $("content").inert = Boolean(text) && view() !== "glimpse";
  nameButtons();
}

/** Whether somebody is writing or choosing something else, so that the keyboard has to stay where it is. */
const occupied = () => link.value !== (asked || failed) || document.querySelector("dialog[open], :popover-open") || document.activeElement?.closest(".settings, input:not([type=checkbox], [type=radio], #link)");

/** Ends the look-up that is running. Its answer is not wanted any more. */
function drop() {
  leave.abort();
  leave = new AbortController();
  slow = false;
  return ++turn;
}

/** Opens a link. `wanted` says whether it may be `save`d at once, as the settings ask for, and what to save `again`. */
async function lookUp(text, wanted = {}) {
  const mine = drop(), clean = text.trim().split(/\s+/).join(" "), { save = true, again } = wish = wanted;
  found.back();  // a glimpse of the last link has nothing to do with this one
  failed = refused = "";
  trouble = null;
  link.value = clean;
  look(clean);
  hint();
  glimpse(text, mine);
  const late = setTimeout(() => { if (mine === turn) { slow = true; hint(); } }, 9000);
  try {
    const answer = await post("look-up", { text }, leave.signal);
    if (mine !== turn) return;
    const busy = occupied();
    shown = clean;
    look("");
    say();
    found.show(answer, !busy, again);
    nameButtons();
    if (save && state.settings.after_paste !== "ask") found.saveAtOnce(state.settings.after_paste);
  } catch (error) {
    if (!error.code) throw error;
    if (mine === turn) refuse(error, text);
  } finally {
    clearTimeout(late);
  }
}

/** Shows title and cover as soon as they are known, while the qualities are still being looked up. */
async function glimpse(text, mine) {
  const seen = await post("glimpse", { text }, leave.signal).catch(() => ({}));
  if (!seen.title) return;
  const show = await found.glimpse(seen, isList(text));
  if (mine !== turn || !asked) return;
  show(!occupied());
  look(asked);
  hint();
}

function refuse(error, text) {
  const busy = occupied();
  failed = asked;
  look("");
  found.back();
  refused = ["login", "hidden"].includes(error.code) && host.present ? text : "";
  trouble = () => say(error.code === "stopped" ? t("stopped") : problem(error.code), {
    bad: true,
    button: refused ? el("button", { class: "edged", onclick: signIn }, t("signIn")) : mayPass(error.code) && el("button", { class: "edged", onclick: () => lookUp(text, wish) }, t("tryAgain")),
    detail: ["unknown", "refused"].includes(error.code) && error.detail,
  });
  trouble();
  nameButtons();
  if (!busy) link.select();
}

const isNew = typed => Boolean(typed) && ![asked, shown, failed].includes(typed);

let reading = false;

/** Opens what was typed. With an empty box, or a link that was opened already, it pastes. */
async function press() {
  const typed = link.value.trim();
  if (isNew(typed)) return lookUp(typed);
  if (reading) return;
  reading = true;
  const copied = await navigator.clipboard.readText().catch(() => null);
  reading = false;
  if (copied?.trim()) return lookUp(copied);
  link.select();
  say(t(copied === null ? "pressPaste" : "nothingCopied"));
}

/** Stops the search, or closes what is on show. */
function clear() {
  drop();
  if (asked) found.back(); else if (view() !== "start") found.show(null);
  if (view() === "start") shown = "";
  link.value = shown;
  refused = failed = "";
  trouble = null;
  look("");
  hint();
  nameButtons();
  link.focus();
}

function nameButtons() {
  const typed = link.value.trim(), opens = isNew(typed), name = t(opens ? "open" : "paste");
  if ($("go").textContent !== name) $("go").replaceChildren(icon(opens ? "find" : "paste"), el("span", {}, name));
  $("go").disabled = Boolean(asked) && !opens;
  $("clear").hidden = !typed && !asked && view() === "start";
  $("clear").setAttribute("aria-label", t(asked ? "stop" : view() === "start" ? "clearLink" : "closeThis"));
  shape(typed);
}

$("link-box").onsubmit = event => { event.preventDefault(); if (!asked || isNew(link.value.trim())) press(); };
$("clear").onclick = clear;
link.oninput = nameButtons;
link.onkeydown = event => {
  if (event.key !== "Enter" || !failed || link.value.trim() !== failed) return;
  event.preventDefault();  // the button pastes the next link, but Enter tries this one again
  lookUp(failed, wish);
};
$("content").addEventListener("click", calm);
document.addEventListener("look-up", ({ detail }) => lookUp(detail.url, { save: false, again: detail.again }));

const isLink = text => /https?:\/\/|\w\.[a-z]{2}/i.test(text);

document.addEventListener("paste", event => {
  const text = event.clipboardData.getData("text/plain").trim(), typing = event.target.closest?.("input:not([type=checkbox], [type=radio], [type=range])");
  if (!text || (typing && !($("sheet").contains(typing) && isLink(text)))) return;  // words, and anything for the other boxes, go where the cursor is
  event.preventDefault();
  lookUp(text);
});

for (const type of ["dragover", "dragleave", "drop"]) {
  document.addEventListener(type, event => {
    event.preventDefault();
    main.classList.toggle("drop", type === "dragover");
    if (type !== "drop") return;
    const text = event.dataTransfer.getData("text/uri-list") || event.dataTransfer.getData("text/plain");
    if (text.trim()) lookUp(text);
  });
}

document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !$("closing").open && !$("menu").matches(":popover-open")) {
    if (!$("settings").hidden) openSettings(false);
    else if (!asked && trouble) calm();
    else if (asked || (view() !== "start" && !event.target.matches(".field"))) clear();
  }
  if (event.ctrlKey && event.code === "KeyF") {
    event.preventDefault();
    if (!$("settings").hidden) openSettings(false);
    $("search").select();
  }
});

// --- Language and light -------------------------------------------------------------------

let speaks = "";

function applySettings() {
  const { theme, language, folder } = state.settings;
  document.documentElement.dataset.theme = theme;
  if (language !== speaks) {
    speaks = document.documentElement.lang = language;
    setLanguage(language);
    for (const node of document.querySelectorAll("[data-t]")) node.textContent = t(node.dataset.t);
    for (const node of document.querySelectorAll("[data-label]")) node.setAttribute("aria-label", t(node.dataset.label));
    for (const node of document.querySelectorAll("[data-placeholder]")) node.placeholder = t(node.dataset.placeholder);
    nameButtons();
    found.draw();
    drawJobs();
    drawHistory();
  }
  hint();
  showSettings();
  $("theme").replaceChildren(icon(isDark() ? "sun" : "moon"), el("span", {}, t(isDark() ? "light" : "dark")));
  $("open-folder").lastElementChild.textContent = t("openNamed", { name: folder.split(/[\\/]/).filter(Boolean).at(-1) });
  tellColours();
}

// Many people double-click everything. The second press of such a pair is not a wish of its own,
// and by then something else may have moved under the pointer.
document.addEventListener("click", event => {
  if (event.detail < 2 || !event.target.closest("button, label:has([type=checkbox])")) return;
  event.preventDefault();
  event.stopPropagation();
}, true);

const isDark = () => state.settings.theme === "dark" || (state.settings.theme === "system" && night.matches);

$("theme").onclick = () => attempt(() => change({ theme: isDark() ? "light" : "dark" }));
$("open-folder").onclick = () => attempt(() => post("open", { what: "downloads" }));
document.addEventListener("settings", applySettings);
night.onchange = applySettings;

// --- News from the program -------------------------------------------------------------------

let seen = null;    // counters of the last news
let latest = 0;     // when the newest finished download was finished

async function onNews(news) {
  const first = !seen, library = first || news.library !== seen.library, settings = !first && news.settings !== seen.settings;
  const { jobs, batches } = state, signed = news.signed_in.instagram !== state.signedIn || news.program.engine !== state.program.engine;
  const ready = state.program.state === "preparing" && news.program.state !== "preparing";
  seen = news;
  Object.assign(state, { jobs: news.jobs, batches: news.batches, finished: news.finished, program: news.program, signedIn: news.signed_in.instagram });
  const done = news.finished.filter(one => one.at > latest);
  latest = Math.max(latest, ...done.map(one => one.at));
  if (settings) { state.settings = (await get("state")).settings; applySettings(); }
  remember(done);
  if (!first) tellEnds(jobs, batches, done);
  if (library && !first) await readHistory().catch(() => { seen.library = null; });  // the next news brings it
  if (!first && done.length) notice(done.at(-1).piece);
  refresh();
  if (library) showHistory();
  if (signed) showSettings();
  if (ready) hint();
}

let readings = 0;

async function readHistory() {
  const mine = ++readings;
  state.behind = true;  // a file is saved, but not in the history yet
  const { history } = await get("history");
  if (mine !== readings) return;  // the answer to an older question can come after a newer one
  state.history = history;
  state.behind = false;
}

document.addEventListener("files-changed", () => attempt(async () => {
  await readHistory();
  refresh();
  showHistory();
}));

let running = "";   // what the history says about the downloads

function refresh() {
  found.update();
  showJobs();
  tellProgress();
  if ($("closing").open) askToClose();
  const now = jobsOnShow().map(job => `${job.link} ${isBusy(job) || job.state}`).join();
  if (now !== running) { running = now; showHistory(); }
  keepFocus();
}

document.addEventListener("refresh", refresh);

/** Windows tells about every order that has come to its end: one file, or all that were ordered together. */
function tellEnds(before, batches, done) {
  const order = job => job.batch ?? job.id, busy = new Set(state.jobs.filter(isBusy).map(order));
  for (const [id, jobs] of Map.groupBy(before.filter(isBusy), order)) {
    const saved = done.filter(one => jobs.some(job => job.id === one.job)), failed = state.jobs.filter(now => now.state === "failed" && jobs.some(job => job.id === now.id));
    if (busy.has(id) || !(saved.length || failed.length)) continue;  // still at work, or paused, or cancelled
    const { title, count } = batches[id] ?? {}, left = state.jobs.filter(job => job.batch === id).length, [one] = [...saved, ...failed];
    const words = count ? [left ? t("ofSaved", { a: count - left, n: count }) : t("saved"), title ?? t("pastedLinks", { n: count })]
      : saved.length ? [t("saved"), `${one.title} (${nameOf(one)})`] : [t("failed"), `${one.title}. ${problem(one.error)}`];
    announce(words.join(". "));
    if (state.settings.notify) host.send({ type: "notify", title: words[0], text: words[1], piece: saved.at(-1)?.piece });
  }
}

// --- The window ----------------------------------------------------------------------------

/** Windows' own title bar takes the colours of the page. */
function tellColours() {
  const hex = colour => "#" + colour.match(/\d+/g).slice(0, 3).map(part => Number(part).toString(16).padStart(2, "0")).join("");
  const { backgroundColor, color } = getComputedStyle(document.body);
  host.send({ type: "look", dark: isDark(), colour: hex(backgroundColor), text: hex(color) });
}

let told = "";

/** The button in the taskbar fills up like the bars on the page. */
function tellProgress() {
  const busy = jobsOnShow().filter(isBusy), value = Math.round(busy.reduce((sum, job) => sum + job.percent, 0) / (busy.length || 1));
  const now = `${busy.length} ${value}`;
  if (now === told) return;
  told = now;
  host.send({ type: "busy", count: busy.length });
  host.send({ type: "progress", state: busy.length ? "normal" : "none", value });
}

/** Asks what to do with the downloads. If they come to their end meanwhile, there is nothing to ask any more. */
function askToClose() {
  const n = jobsOnShow().filter(isBusy).length;
  if (!n) return close(state.jobs.some(job => job.state === "failed") ? "stay" : "now");
  $("closing-title").textContent = t("closing", { n });
  if (!$("closing").open) $("closing").showModal();
}
async function close(how) {
  $("closing").close();
  if (how === "now") await settle();  // or what was cancelled a moment ago would be back the next time
  host.send({ type: "close", how });
}
host.on("closing", () => jobsOnShow().some(isBusy) ? askToClose() : close("now"));
$("closing").onclick = ({ target }) => target.value && close(target.value);
$("closing").oncancel = () => close("stay");
host.on("signed-in", ({ ok }) => {
  if (!ok) return;
  toast(t("signedIn"));
  if (refused) lookUp(refused, wish);
});
host.on("notify-click", ({ piece }) => {
  if (!$("settings").hidden) openSettings(false);
  pointAt(piece);
});

// --- Names of the small buttons, shown while the pointer rests on them ---------------------------

let rest;

function showTip(button) {
  const tip = $("tip"), box = button.getBoundingClientRect();
  tip.textContent = button.dataset.tip ?? button.getAttribute("aria-label");
  tip.hidden = false;
  tip.style.left = `${Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, box.x + box.width / 2 - tip.offsetWidth / 2))}px`;
  tip.style.top = `${box.bottom + 8 + tip.offsetHeight > innerHeight ? box.top - tip.offsetHeight - 6 : box.bottom + 6}px`;
}
function hideTip() {
  clearTimeout(rest);
  $("tip").hidden = true;
}
const named = event => event.target.closest?.(".tool, [data-tip]");
document.addEventListener("pointerover", event => { hideTip(); if (named(event)) rest = setTimeout(showTip, 450, named(event)); });
document.addEventListener("focusin", event => { if (event.target.matches(":focus-visible") && named(event)) showTip(named(event)); });
for (const type of ["pointerdown", "focusout", "scroll", "keydown"]) document.addEventListener(type, hideTip, true);

// --- Start -----------------------------------------------------------------------------------

const { signed_in, ...start } = await get("state");
Object.assign(state, start, { signedIn: signed_in.instagram });
latest = Math.max(0, ...state.finished.map(one => one.at));
remember(state.finished);
applySettings();
listen(onNews, () => {
  state.jobs = [];
  refresh();
  trouble = () => say(t("stopped"), { bad: true });
  trouble();
});
