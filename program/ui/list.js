// Several videos: a playlist, a post with more than one, or a few links pasted together.

import { capital, clock, cover, el, icon, picture, post, thumb as small } from "./core.js";
import { attempt, settle } from "./message.js";
import { sign, sizeSign } from "./signs.js";
import { dropped, isBusy, jobsOnShow, savedFrom, state } from "./state.js";
import { mayPass, problem, t } from "./text.js";

const LARGEST = 2160;  // the sizes are drawn as parts of a 4K picture

/** The heading of a list, with its cover on a pile. */
export const pile = ({ title, author }, front, count) => el("header", { "data-known": true, "data-in": true }, front,
  el("div", {}, el("h1", { tabindex: "-1", title }, title), el("p", { class: "facts" }, author && el("span", {}, author), count && el("span", {}, count))));

export function list(item, seen) {
  const { videos } = item, usable = () => videos.filter(video => !video.problem);
  const mine = job => item.link ? job.link === item.link : job.item === item.id;  // a playlist may have been looked up again since
  const jobOf = video => jobsOnShow().find(job => mine(job) && job.index === video.index);
  const isSaved = video => savedFrom.get(item.link ?? item.id)?.has(video.index);
  let picked = new Set(videos.filter(video => !jobOf(video) && !isSaved(video)).map(video => video.index));
  let wanted = "video:1080";
  let updates = [], ordering = false, round = 0;
  const front = el("div", { class: "pile", "data-picture": true }, seen, item.cover && picture(cover({ item: item.id })));

  function draw() {
    updates = [];
    return [
      el("section", { class: "many" },
        pile({ title: item.title ?? count(), author: item.author }, front, item.title && count()),
        item.cut_short && el("p", { class: "advice", "data-in": true }, t("cutShort", { n: videos.length })),
        every(), el("ul", { class: "videos scrolls" }, videos.map(row))),
      el("div", { class: "how scrolls" }, qualities("video", "forAll"), qualities("music", "onlyMusicOf"), order()),
    ];
  }

  const count = () => t(item.url ? "videos" : "pastedLinks", { n: videos.length });

  const update = () => updates.forEach(run => run());

  // --- Which ones ---

  function every() {
    const tick = el("input", { class: "tick", type: "checkbox", onchange: () => {
      picked = new Set(tick.checked ? usable().map(video => video.index) : []);
      update();
    } });
    const chosen = el("span"), length = el("time");
    updates.push(() => {
      const total = videos.reduce((sum, video) => sum + (picked.has(video.index) ? video.seconds ?? 0 : 0), 0);
      tick.checked = picked.size > 0 && picked.size === usable().length;
      tick.indeterminate = picked.size > 0 && !tick.checked;
      chosen.textContent = t("picked", { a: picked.size, n: videos.length });
      length.textContent = total ? clock(total) : "";
    });
    return el("label", { class: "every", "data-in": true }, tick, chosen, length);
  }

  function row(video) {
    const tick = el("input", { class: "tick", type: "checkbox", onchange: () => {
      if (tick.checked) picked.add(video.index); else picked.delete(video.index);
      update();
    } });
    const thumb = el("span", { class: "thumb" }), name = el("span", { class: "name" }), why = el("small"), right = el("span", { class: "right" });
    const node = el("li", { "data-in": true }, el("label", {}, tick, thumb, el("span", {}, name, why), right));
    let last;
    updates.push(() => {
      tick.checked = picked.has(video.index);
      const job = jobOf(video), ready = !job && isSaved(video);
      if (last === (last = [video.title, video.problem, video.seconds, job?.state, Math.floor(job?.percent ?? 0), ready].join())) return;
      tick.disabled = Boolean(video.problem);
      node.dataset.state = video.problem ? "refused" : ready ? "saved" : job ? isBusy(job) ? "busy" : job.state : "";
      name.textContent = video.title ?? video.url;
      node.title = name.textContent;
      why.textContent = video.problem ? problem(video.problem) : "";
      if (video.known && video.cover && !thumb.hasChildNodes()) thumb.append(small(cover({ item: item.id, index: video.index })));
      right.replaceChildren(...job ? [{ waiting: t("queued"), paused: capital(t("paused")), failed: t("failed") }[job.state] ?? `${Math.floor(job.percent)}%`] : ready ? [icon("check"), el("span", {}, t("saved"))]
        : mayPass(video.problem) ? [el("button", { class: "text", onclick: () => find(video) }, t("tryAgain"))] : [video.seconds ? clock(video.seconds) : ""]);
    });
    return node;
  }

  /** Looks up the titles of pasted links, two at a time. */
  async function begin() {
    const waiting = videos.filter(video => !video.known && !video.problem), now = ++round;
    await Promise.all([1, 2].map(async () => {
      while (now === round && waiting.length) await find(waiting.shift());
    }));
  }

  async function find(video) {
    if (video.problem) picked.add(video.index);  // somebody asked to try it again
    video.problem = null;
    update();
    try {
      Object.assign(video, await post("look-up-entry", { item: item.id, index: video.index }));
      if (video.cover && !front.hasChildNodes()) front.append(picture(cover({ item: item.id, index: video.index })));
    } catch (error) {
      if (!error.code) throw error;
      video.problem = error.code;
      picked.delete(video.index);
    }
    update();
  }

  // --- As what ---

  function qualities(kind, heading) {
    return el("section", { role: "radiogroup", "aria-label": t(heading) }, el("h2", { "data-in": true }, t(heading)), item.choices.filter(choice => choice.kind === kind).map(choice => {
      const value = `${kind}:${choice.choice}`, lines = parseInt(choice.label);
      const radio = el("input", { class: "unseen", type: "radio", name: "quality", onchange: () => { wanted = value; update(); } });
      updates.push(() => { radio.checked = value === wanted; });
      return el("label", { class: "choice quality", "data-in": true }, radio,
        kind === "music" ? sign("music") : sizeSign(lines || LARGEST, LARGEST),
        el("b", {}, lines || kind === "music" ? choice.label : t("best")), icon("check"));
    }));
  }

  function order() {
    const note = el("p"), button = el("button", { class: "go", onclick: () => save() });
    updates.push(() => {
      const music = wanted.startsWith("music"), n = picked.size, jobs = videos.map(jobOf).filter(Boolean);
      note.textContent = music || wanted === "video:best" ? "" : t("nearest", { label: `${wanted.split(":")[1]}p` });
      button.disabled = !n;
      button.hidden = !usable().length;
      if (jobs.length) ordering = false;
      button.textContent = n ? t(music ? "saveMusic" : "saveVideos", { n }) : ordering || jobs.some(isBusy) ? t("nowTitle") : !jobs.length && videos.some(isSaved) && usable().every(isSaved) ? t("saved") : t("chooseVideos");
    });
    return el("div", { class: "order", "data-in": true }, note, button);
  }

  const save = () => attempt(async () => {
    const [kind, choice] = wanted.split(":"), indexes = [...picked].sort((a, b) => a - b);
    if (!indexes.length) return;
    picked = new Set();
    ordering = true;
    update();
    try {
      if (state.jobs.some(job => dropped.has(job.id) && mine(job))) await settle();  // some were cancelled a moment ago
      await post("download-list", { item: item.id, indexes, kind, choice });
    } catch (error) {
      picked = new Set(indexes);
      ordering = false;
      update();
      throw error;
    }
  });

  /** Pasted links are saved the way the settings ask for. For a playlist it is better to let people choose. */
  function saveAll(kind) {
    if (item.url) return;
    wanted = kind === "music" ? "music:mp3" : "video:1080";
    return save();
  }

  return { kind: "list", draw, update, begin, save: saveAll, end: () => { round++; } };
}
