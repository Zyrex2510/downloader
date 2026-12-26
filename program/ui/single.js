// One video: its cover and title, everything it can be saved as, and a way to save only a part of it.

import { capital, clock, cover, doing, el, icon, languageName, picture, post, size, walk } from "./core.js";
import { open } from "./history.js";
import { attempt, settle } from "./message.js";
import { strip } from "./part.js";
import { sign, sizeSign } from "./signs.js";
import { dropped, jobsOnShow, lookUp, refresh, state } from "./state.js";
import { t } from "./text.js";

const NOTES = { 4320: "note4320", 2160: "note2160", 1440: "note1440", 1080: "note1080", 720: "note720", 480: "note480", 360: "note360" };
const lines = choice => parseInt(choice.label) || 0;
const canCut = choice => choice.kind === "video" || choice.kind === "music";

/** The cover with the frame around it, the title and where it comes from. */
export function about({ title, author, site, url, seconds, tall }, images, ...more) {
  return el("section", { class: "about", "data-tall": tall },
    el("div", { class: "picture", "data-picture": true }, images, el("span", { class: "marks" })),
    el("div", {},
      el("div", { "data-in": true, "data-known": true },
        el("h1", { tabindex: "-1", title }, title),
        el("p", { class: "facts" }, author && el("span", {}, author),
          site && el("a", { href: url, target: "_blank", rel: "noreferrer", "data-tip": t("openOnSite", { site }) }, site),
          seconds && el("time", {}, clock(seconds)))),
      ...more));
}

export function single(item, seen, again) {
  const since = performance.now();
  const ordered = new Set();  // choices that were pressed a moment ago and have no download yet
  const shared = new Set();   // downloads that were on their way already, ordered from a playlist, and their files
  const some = kind => item.choices.filter(choice => choice.kind === kind);
  let part = again?.part ?? null;  // [from, to] in seconds, or null for all of it
  let unfolded = false;       // the languages of the subtitles
  let updates = [];

  function draw() {
    updates = [];
    const videos = some("video");
    return [
      about(item, [seen, item.cover && picture(cover({ item: item.id }))],
        videos.length > 0 && el("p", { class: "advice", "data-in": true }, t(videos.length === 1 ? "pickOne" : lines(videos[0]) > 1080 ? "pickLarge" : "pick")),
        item.playlist && el("p", { class: "advice", "data-in": true }, t("inPlaylist"), " ", el("button", { class: "text", onclick: () => lookUp(item.playlist) }, t("showPlaylist")))),
      walk(el("div", { class: "choices" }, video(videos), music(), extras()), ".press"),
      item.seconds > 2 && el("section", { class: "part", "data-in": true }, strip(item.seconds, part, now => { part = now; update(); })),
    ].filter(Boolean);
  }
  function update() {
    for (const one of state.finished) if (shared.has(one.job)) shared.add(one.piece);
    updates.forEach(run => run());
  }

  // --- The choices ---

  function heading(whole, cut) {
    const title = el("h2", { "data-in": true });
    updates.push(() => { title.textContent = part ? t(cut, { from: clock(part[0]), to: clock(part[1]) }) : t(whole); });
    return title;
  }

  function video(choices) {
    const largest = Math.max(...choices.map(lines));
    return choices.length > 0 && el("section", {}, heading("saveVideo", "savePart"), choices.map(choice => row(choice,
      sizeSign(lines(choice) || largest || 1, largest || 1, item.tall),
      choice.label === "best" ? t("bestQuality") : choice.label + (choice.fps >= 50 ? choice.fps : ""),
      choices.length > 1 && NOTES[lines(choice)] ? t(NOTES[lines(choice)]) : "")));
  }

  function music() {
    const notes = { mp3: t("mp3Note"), m4a: t("m4aNote") }, choices = some("music");
    if (!choices.length && !item.silent) return false;
    return el("section", {}, heading("onlyMusic", "onlyMusicPart"),
      choices.length ? choices.map(choice => row(choice, sign("music"), choice.label, notes[choice.choice])) : el("p", { class: "silent", "data-in": true }, t("silent")));
  }

  function extras() {
    const spoken = some("subtitles"), rows = some("picture").map(choice => row(choice, sign("picture"), t("picture"), "", choice.label));
    const language = choice => languageName(choice.choice.replace(/-orig$/, ""), choice.label), automatic = choice => choice.auto ? t("automatic") : "";
    if (spoken.length === 1) rows.push(row(spoken[0], sign("subtitles"), t("subtitles"), [language(spoken[0]), automatic(spoken[0])].filter(Boolean)));
    if (spoken.length > 1) {
      const languages = el("div", { class: "languages", hidden: !unfolded }, spoken.map(choice => row(choice, el("span"), language(choice), automatic(choice))));
      const opener = el("button", { class: "press", "aria-expanded": String(unfolded), onclick: () => {
        unfolded = !unfolded;
        languages.hidden = !unfolded;
        opener.setAttribute("aria-expanded", unfolded);
        if (unfolded) languages.children[Math.min(3, spoken.length - 1)].scrollIntoView({ block: "nearest" });
      } }, sign("subtitles"), el("b", {}, t("subtitles")), el("span", { class: "words" }, t("languages", { n: spoken.length })), el("span", { class: "right" }), icon("more"));
      rows.push(el("div", { class: "choice", "data-in": true }, opener), languages);
    }
    return rows.length > 0 && el("section", {}, el("h2", { "data-in": true }, t("extras")), rows);
  }

  /** One choice: saves when it is pressed, shows how far that is, and opens the file once it is there. */
  function row(choice, drawing, name, note = [], kind = "") {
    const words = el("span", { class: "words" }), right = el("span", { class: "right" }), end = el("span", { class: "end" });
    const press = el("button", { class: "press", onclick: () => performance.now() - since > 450 && attempt(() => save(choice)) }, drawing, el("b", {}, name), words, right, end);
    const folder = el("button", { class: "tool", "aria-label": t("showInFolder"), onclick: () => open(status(choice).file, "folder") }, icon("folder"));
    const node = el("div", { class: "choice", "data-in": true }, press, folder);
    let last;
    updates.push(() => {
      const { job, file } = status(choice), amount = weight(choice) || kind, percent = Math.floor(job?.percent ?? 0);
      const now = job?.state ?? (ordered.has(mark(choice)) ? "starting" : file ? "saved" : arrives(choice) ? "finishing" : "ready");
      if (last === (last = [now, percent, amount, file?.id].join())) return;
      const [said, beside, picture] = {
        ready: [note, amount, "get"],
        paused: [capital(t("paused")), `${percent}%`, "play"],
        failed: [t("failed"), t("tryAgain"), "again"],
        saved: [t("saved"), t(choice.kind === "video" || choice.kind === "music" ? "play" : "open"), "play"],
        downloading: [capital(t("saving")), `${percent}%`],
        waiting: [t("queued"), ""],
      }[now] ?? [capital(doing(job ?? { state: now })), ""];
      node.dataset.state = now;
      node.style.setProperty("--p", job ? job.percent / 100 : 0);
      words.replaceChildren(...now === "saved" ? [icon("check")] : [], ...[said].flat().map(word => el("span", {}, word)));
      right.textContent = beside;
      end.replaceChildren(...picture ? [icon(picture)] : []);
      folder.hidden = now !== "saved";
      press.setAttribute("aria-label", now === "ready" ? [t("saveThis", { label: name }), note, amount].flat().filter(Boolean).join(", ") : [name, said, now !== "downloading" && beside].filter(Boolean).join(", "));
    });
    return node;
  }

  const range = choice => canCut(choice) ? part : null;
  const mark = choice => [choice.kind, choice.choice, range(choice)].join();
  const fits = choice => other => other.kind === choice.kind && other.choice === choice.choice && String(other.part ?? "") === String(range(choice) ?? "");
  const mine = job => job.link === item.link || shared.has(job.id ?? job.job);

  /** The download or the saved file that belongs to a choice, with the part that is selected now. */
  function status(choice) {
    const files = state.history.flatMap(link => link.id === item.link ? link.saved : link.saved.filter(piece => shared.has(piece.id)));
    return {
      job: jobsOnShow().find(job => mine(job) && fits(choice)(job)),
      file: files.findLast(piece => !piece.missing && fits(choice)(piece)),
    };
  }

  /** Whether it is saved, but the history does not know it yet. */
  const arrives = choice => state.behind && state.finished.some(one => mine(one) && fits(choice)(one));

  function weight(choice) {
    if (!choice.size) return "";
    const share = range(choice) ? (part[1] - part[0]) / item.seconds : 1;
    return (choice.about || share < 1 ? "~" : "") + size(choice.size * share);
  }

  // --- Saving ---

  async function save(choice) {
    const { job, file } = status(choice);
    if (job) return ["paused", "failed"].includes(job.state) ? post("jobs", { action: "resume", jobs: [job.id] }) : undefined;
    if (file) return open(file);
    if (ordered.has(mark(choice)) || arrives(choice)) return;
    const key = mark(choice), asked = { kind: choice.kind, choice: choice.choice, part: range(choice) };
    ordered.add(key);
    update();
    try {
      if (state.jobs.some(job => dropped.has(job.id) && mine(job) && fits(choice)(job))) await settle();  // it was cancelled a moment ago
      const made = await order(asked);
      if (made.link !== item.link) shared.add(made.id);
      if (!state.jobs.some(job => job.id === made.id) && !state.finished.some(one => one.job === made.id)) state.jobs.push(made);
    } finally {
      ordered.delete(key);
      refresh();
    }
  }

  async function order(asked) {
    try {
      return await post("download", { item: item.id, ...asked });
    } catch (error) {
      if (error.code !== "expired") throw error;
      item.id = (await post("look-up", { text: item.url })).id;
      return post("download", { item: item.id, ...asked });
    }
  }

  /** Saves the way the settings ask for, without a click. */
  function saveBest(kind) {
    const videos = some("video"), choice = kind === "music" ? some("music")[0] : videos.find(choice => lines(choice) <= 1080) ?? videos.at(-1);
    if (choice && !status(choice).job && !status(choice).file) attempt(() => save(choice));
  }

  /** Saves a file that was lost once more, the way it was. If that quality is gone, the others are there to choose from. */
  function begin() {
    const choice = again && item.choices.find(one => one.kind === again.kind && one.choice === again.choice);
    again = null;
    if (choice && !status(choice).job && !status(choice).file) attempt(() => save(choice));
  }

  return { kind: "single", draw, update, begin, save: saveBest };
}
