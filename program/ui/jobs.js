// What is being saved right now. Videos that were ordered together share one row, which opens on request.

import { capital, clock, cover, doing, el, icon, keep, nameOf, post, speed, thumb } from "./core.js";
import { attempt, undoable } from "./message.js";
import { openSettings } from "./settings.js";
import { dropped, isBusy, jobsOnShow, refresh, state } from "./state.js";
import { problem, t } from "./text.js";

const $ = id => document.getElementById(id);
const stopped = job => job.state === "paused" || job.state === "failed";

let rows = new Map();  // download or batch -> its row

export function showJobs() {
  const jobs = jobsOnShow(), running = jobs.some(job => !stopped(job));
  keep($("jobs"), rows, Map.groupBy(jobs, job => job.batch ?? job.id), ([first]) => first.batch ? group(first.batch) : single(first));
  $("running").hidden = !jobs.length;
  $("running-title").replaceChildren(running ? t("nowTitle") : jobs.some(job => job.state === "paused") ? capital(t("paused")) : t("failed"), " ", el("span", {}, jobs.length > 1 ? String(jobs.length) : ""));
  $("pause-all").hidden = $("cancel-all").hidden = rows.size < 2;  // a single row has these buttons itself
  turn($("pause-all"), running ? "pause" : "play", running ? "pauseAll" : "resumeAll", () => ask(running ? "pause" : "resume", jobs));
  $("cancel-all").onclick = () => cancel(jobsOnShow());
}

/** Draws every row again, after a change of the language. */
export function drawJobs() {
  rows = new Map();
  $("jobs").replaceChildren();
  showJobs();
}

const ask = (action, jobs) => attempt(() => post("jobs", { action, jobs: jobs.map(job => job.id) }));

/** Takes downloads away, with a few seconds to change one's mind. Until then they only pause. */
function cancel(jobs) {
  const ran = jobs.filter(isBusy);
  jobs.forEach(job => dropped.add(job.id));
  if (ran.length) ask("pause", ran);
  refresh();
  undoable(t("cancelled", { n: jobs.length }), async () => {
    if (ran.length) await ask("resume", ran);
    jobs.forEach(job => dropped.delete(job.id));
    refresh();
  }, () => ask("cancel", jobs));
}

/** Gives a button another sign, name and meaning. With a title it says aloud what it belongs to. */
function turn(button, sign, name, onclick, title = "") {
  button.onclick = onclick;
  if (button.dataset.tip === t(name)) return;
  button.dataset.tip = t(name);
  button.setAttribute("aria-label", [t(name), title].filter(Boolean).join(", "));
  button.replaceChildren(icon(sign));
}

const tool = (sign, name, onclick) => el("button", { class: "tool", "aria-label": t(name), "data-tip": t(name), onclick }, icon(sign));

/** What all rows have: a cover, a name, a line that tells what is going on, and a bar. */
function card(image, ...buttons) {
  const name = el("p", { class: "name" }), told = el("p", { class: "told" }), percent = el("span", { class: "percent" });
  const bar = el("div", { class: "bar", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100 }, el("i"));
  const node = el("li", { class: "job" }, el("span", { class: "thumb" }, image), el("div", {}, el("div", { class: "line" }, name, buttons), el("div", { class: "line" }, told, percent), bar));
  let last;
  return { node, show(state, title, words, share, action) {
    if (last === (last = [state, title, words, share].join("|"))) return;
    node.dataset.state = state;
    name.textContent = name.title = title;
    for (const button of buttons) button.setAttribute("aria-label", `${button.dataset.tip}, ${title}`);
    told.replaceChildren(...words.filter(Boolean).map(word => el("span", {}, word)), action || "");
    percent.textContent = state === "downloading" || (state === "paused" && share) ? `${Math.floor(share * 100)}%` : "";
    bar.style.setProperty("--p", share);
    bar.setAttribute("aria-valuenow", Math.floor(share * 100));
    bar.setAttribute("aria-label", title);
  } };
}

function single({ id, item, index, link }) {
  const saved = link && cover({ link }), found = cover({ item, index: index ?? 0 });
  const image = thumb(...index === null ? [saved || found, found] : [found, saved].filter(Boolean));  // after a restart only one of them is known
  const go = tool("pause", "pause"), { node, show } = card(image, go, tool("close", "cancel", () => cancel(state.jobs.filter(job => job.id === id))));
  return { node, update([job]) {
    const rest = stopped(job);
    show(job.state, job.title || t("looking"), words(job), job.percent / 100, ["disk_full", "folder_unusable"].includes(job.error) && el("button", { class: "text", onclick: () => openSettings(true) }, t("settings")));
    go.hidden = job.state === "finishing";
    turn(go, job.state === "failed" ? "again" : rest ? "play" : "pause", job.state === "failed" ? "tryAgain" : rest ? "resume" : "pause", () => {
      ask(rest ? "resume" : "pause", [job]);
      if (job.state === "failed") node.animate([{ opacity: .4 }, { opacity: 1 }], 400);  // it may fail again at once
    }, job.title);
    node.title = job.state === "failed" ? job.detail : "";
  } };
}

/** The most important words first: where there is no room, the last ones are left out. */
function words(job) {
  if (job.state === "failed") return [problem(job.error)];
  if (job.state !== "downloading") return [nameOf(job), doing(job)];
  return [nameOf(job), job.left ? t("left", { left: job.left > 2 ? clock(job.left) : t("soon") }) : doing(job), job.speed && speed(job.speed)];
}

function group(id) {
  const list = el("ul", { hidden: true }), inside = new Map(), mine = () => jobsOnShow().filter(job => job.batch === id);
  const [{ item, link }] = mine(), image = thumb(...[cover({ item }), link && cover({ link })].filter(Boolean));
  const go = tool("pause", "pauseAll"), opener = el("button", { class: "tool turns", "aria-expanded": "false", "data-tip": t("showEach"), onclick: () => {
    list.hidden = !list.hidden;
    opener.setAttribute("aria-expanded", !list.hidden);
    showJobs();
  } }, icon("more"));
  const { node, show } = card(image, opener, go, tool("close", "cancelAll", () => cancel(mine())));
  node.append(list);
  return { node, update(jobs) {
    const { title, count, saved } = state.batches[id] ?? { count: jobs.length, saved: 0 };
    const rest = jobs.every(stopped), failed = jobs.filter(job => job.state === "failed"), over = failed.length === jobs.length, named = title ?? t("pastedLinks", { n: count });
    const share = (saved + jobs.reduce((sum, job) => sum + job.percent / 100, 0)) / Math.max(count, jobs.length + saved);
    show(over ? "failed" : rest ? "paused" : "downloading", named, [t("ofSaved", { a: saved, n: count }), failed.length ? t("someFailed", { n: failed.length }) : nameOf(jobs[0]), over && problem(failed[0].error)], share);
    turn(go, over ? "again" : rest ? "play" : "pause", over ? "tryAgain" : rest ? "resumeAll" : "pauseAll", () => ask(rest ? "resume" : "pause", mine()), named);
    if (!list.hidden) keep(list, inside, new Map(jobs.map(job => [job.id, [job]])), ([job]) => single(job));
  } };
}
