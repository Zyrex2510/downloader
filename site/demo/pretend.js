// The pretend program. On a PC the app's page talks to a small server of its own, program/app.py. On the app's home page there is none,
// so this file answers instead: a few sample videos, downloads that only count to 100, and a history that is forgotten when the page
// closes. Nothing is fetched, saved or sent. ../app.py makes core.js take Problem, get, post, cover and listen from here.

// --- The samples: films by Blender Studio, CC BY -----------------------------------

const STUDIO = "Blender Studio", SPOKEN = [["en-orig", "English", true]];
const TRANSLATED = [["en", "English"], ["ru", "Russian"], ["fr", "French"], ["de", "German"], ["es", "Spanish"]];

/** `largest` is the best quality there is, and `weight` how large the files are compared with those of other films. */
const film = (id, title, author, seconds, largest, weight = 1, subtitles = []) =>
  ({ id, url: `https://www.youtube.com/watch?v=${id}`, site: "YouTube", title, author, seconds, largest, weight, subtitles, tall: false, picture: id });

/** The reels are cut out of two of the films. There are no such posts on Instagram. */
const reel = (id, seconds, picture) =>
  ({ ...film(id, "Video by blender.studio", "blender.studio", seconds, 720, 1.45), url: `https://www.instagram.com/reel/${id}/`, site: "Instagram", tall: true, picture });

const films = [
  film("_cMxraX_5RE", "Sprite Fright - Blender Open Movie", STUDIO, 630, 2160, .87, TRANSLATED),
  film("UXqq0ZvbOnk", "CHARGE - Blender Open Movie", STUDIO, 263, 2160, 1, SPOKEN),
  film("u9lj-c29dxI", "WING IT! - Blender Open Movie", STUDIO, 238, 2160, 1, SPOKEN),
  film("R7TLwKwixZA", "Spring - Blender Open Movie Showreel", STUDIO, 189, 1080),
  film("eRsGyueVLvQ", "Sintel - Open Movie by Blender Foundation", "Blender", 888, 1080, .8, TRANSLATED),
  film("OHOpb2fS-cM", "Tears of Steel in 4k - Official Blender Foundation release", "Blender", 734, 2160, 1.1, TRANSLATED),
  film("X4MXWcx4jUA", "Sprite Fright - Blender Open Movie Showreel", STUDIO, 141, 1080),
  film("pNPPVCPuWG8", "Making of CHARGE - Blender Open Movie", STUDIO, 679, 1080, .9, SPOKEN),
  film("nI0sv-a3ZX4", "20121014 10:00 #bconf12 Screening of making-of documentary \"Tears of Steel\"", "Blender", 3106, 480, .95),
];
const playlist = { ...film("PLBlenderOpenMovies", "Blender open movies", STUDIO, null), url: "https://www.youtube.com/playlist?list=PLBlenderOpenMovies", films };
const sources = new Map([...films, playlist, film("C7l3ojbeRZY", "Blender Animation - Sprite Fright on Ice", STUDIO, 10030, 1080, .5),
  reel("BlenderReel", 27, "reel1"), reel("BlenderFilm", 41, "reel2")].map(source => [source.id, source]));

/** The samples that the hand in tour.js asks for by name. */
const SAMPLES = { video: "UXqq0ZvbOnk", playlist: "PLBlenderOpenMovies", reel: "BlenderReel", old: "R7TLwKwixZA" };

/** The history in the beginning: which links were opened so many days ago, and what was saved from them. */
const BEFORE = [
  { days: 0, id: "u9lj-c29dxI", saved: ["1080"] },
  { days: 0, id: "OHOpb2fS-cM", saved: ["mp3"] },
  { days: 1, id: "_cMxraX_5RE", saved: ["2160"] },
  { days: 1, id: "pNPPVCPuWG8", saved: ["m4a"] },
  { days: 1, id: "nI0sv-a3ZX4", saved: ["480"], missing: true },
  { days: 6, id: "BlenderFilm", saved: ["720", "mp3"] },
  { days: 6, id: "X4MXWcx4jUA", saved: ["720"] },
  { days: 13, id: "C7l3ojbeRZY", saved: [] },
  { days: 13, id: "R7TLwKwixZA", saved: ["1080"] },
];

const SIZES = [[2160, 1480], [1440, 650], [1080, 320], [720, 156], [480, 72], [360, 42]];  // a quality, and the kilobytes that one second of it takes

/** Everything that can be saved from a film. */
const choices = ({ seconds, largest, weight, subtitles }) => [
  ...SIZES.filter(([lines]) => lines <= largest).map(([lines, rate]) => ({ kind: "video", choice: `${lines}`, label: `${lines}p`, fps: 24, size: Math.round(seconds * rate * weight * 1000) })),
  { kind: "music", choice: "mp3", label: "MP3", size: seconds * 30400, about: true },
  { kind: "music", choice: "m4a", label: "M4A", size: seconds * 16350 },
  { kind: "picture", choice: "jpg", label: "JPG" },
  ...subtitles.map(([choice, label, auto = false]) => ({ kind: "subtitles", choice, label, auto })),
];

const LIST_CHOICES = [
  ...["best", "1080", "720", "480"].map(choice => ({ kind: "video", choice, label: choice === "best" ? choice : `${choice}p` })),
  { kind: "music", choice: "mp3", label: "MP3" }, { kind: "music", choice: "m4a", label: "M4A" },
];

// --- What the demo has to say ---------------------------------------------------------

/** Words for the codes that only this file uses. ../app.py puts them beside those of the app in text.js. */
export const WORDS = {
  en: {
    demo_link: "This page only knows sample videos. The app opens yours.",
    demo_play: "In the app, this opens in your player.",
    demo_open: "In the app, this opens the file.",
    demo_folder: "In the app, this shows the file in its folder.",
    demo_downloads: "In the app, this opens your Downloads folder.",
    demo_change: "In the app, you can choose any folder here.",
    demo_post: "In the app, this opens the post on Instagram.",
  },
  ru: {
    demo_link: "На этой странице есть только видео для примера. Вашу ссылку откроет программа.",
    demo_play: "В программе файл откроется в вашем плеере.",
    demo_open: "В программе откроется этот файл.",
    demo_folder: "В программе откроется папка с этим файлом.",
    demo_downloads: "В программе откроется папка «Downloads».",
    demo_change: "В программе здесь можно выбрать любую папку.",
    demo_post: "В программе эта публикация откроется в Instagram.",
  },
  uz: {
    demo_link: "Bu sahifada faqat namuna videolar bor. Havolangizni dasturning oʻzi ochadi.",
    demo_play: "Dasturda bu fayl pleyeringizda ochiladi.",
    demo_open: "Dasturda bu fayl ochiladi.",
    demo_folder: "Dasturda shu fayl turgan papka ochiladi.",
    demo_downloads: "Dasturda “Downloads” papkasi ochiladi.",
    demo_change: "Dasturda bu yerda istalgan papkani tanlash mumkin.",
    demo_post: "Dasturda bu post Instagramda ochiladi.",
  },
};

// --- What the program remembers ---------------------------------------------------------

let made = 0;

const name = kind => `${kind}-${++made}`;
const now = () => Date.now() / 1000;
const wait = time => new Promise(done => setTimeout(done, time));
const isBusy = job => job.state !== "paused";

const file = ({ kind, choice, label, size = null, part = null }, at, missing = false) => ({ id: name("file"), kind, choice, label, size, part, at, files: 1, missing });

const entry = ({ id, url, site, title, author, seconds, tall, films }, at, saved) =>
  ({ id, url, site, title, author, seconds, tall, cover: true, at, list: Boolean(films), count: films?.length ?? 1, saved });

/** One entry of the history in the beginning. It is from shortly after midnight, so that whatever happens today is newer. */
function before({ days, id, saved, missing }, place) {
  const source = sources.get(id), day = new Date();
  day.setHours(0, 0, BEFORE.length - place);
  const at = day.setDate(day.getDate() - days) / 1000 + Math.random();  // never twice the same: the page knows a removed entry by its time
  return entry(source, at, choices(source).filter(one => saved.includes(one.choice)).map(one => file(one, at, missing)));
}

const { lang, dataset } = document.documentElement;  // address.js has put them there
const settings = { folder: "C:\\Users\\You\\Downloads", after_paste: "ask", theme: dataset.theme, language: lang, notify: true };
const items = new Map();     // what look-ups found, by its id
const opened = new Map();    // the item that belongs to a link that was looked up before
const spent = new Map();     // how long each download has been at work, in milliseconds
let links = BEFORE.map(before), jobs = [], batches = {}, finished = [];
let library = 1, changes = 1;  // the page reads the history or the settings again when these move

/** Puts a link at the top of the history. The same address always stays one entry. */
function remember(source) {
  const known = links.find(link => link.id === source.id), link = entry(source, now(), known?.saved ?? []);
  links = [link, ...links.filter(other => other !== known)];
  library++;
  return link;
}

// --- Downloads ----------------------------------------------------------------------------

const STEP = 100;  // how often running downloads move on, in milliseconds

/** How long a download pretends to take: to start, to download, and to put the file together. */
function pace({ batch, size, part }) {
  if (batch) return [100, 600 + size / 300000, 200];
  if (!size) return [100, 300, 100];  // a cover picture or subtitles
  return [200, Math.min(5000, (part ? 600 : 1800) + 140 * Math.sqrt(size / 1e6)), part ? 700 : 600];
}

function start(item, film, { kind, choice, label, size = null }, { index = null, part = null, batch = null } = {}) {
  const same = jobs.find(job => job.item === item.id && job.index === index && job.kind === kind && job.choice === choice && `${job.part}` === `${part}`);
  if (same) {
    if (!isBusy(same)) same.state = "waiting";
    return same;
  }
  const share = part ? (part[1] - part[0]) / film.seconds : 1;
  const job = { id: name("job"), item: item.id, index, batch, link: item.link, kind, choice, label, title: film.title, seconds: film.seconds, part, state: "waiting",
    percent: 0, speed: null, left: null, size: size && Math.round(size * share), error: null, detail: "" };
  jobs.push(job);
  return job;
}

/** Lets a moment pass for a download. From a list three run at a time, as in the real program; a single one never has to wait here. */
function advance(job) {
  if (job.batch && job.state === "waiting" && jobs.filter(other => other.batch && isBusy(other) && other.state !== "waiting").length >= 3) return;
  const [begin, load, end] = pace(job), time = (spent.get(job.id) ?? 0) + STEP, share = Math.min(1, Math.max(0, (time - begin) / load));
  spent.set(job.id, time);
  if (time >= begin + load + end) return finish(job);
  const state = time < begin ? "starting" : share < 1 ? "downloading" : "finishing", loads = state === "downloading" && job.size;
  Object.assign(job, { state, percent: Math.round(share * 1000) / 10, speed: loads ? Math.round(job.size / load * 1000) : null, left: loads ? Math.ceil(load * (1 - share) / 1000) : null });
}

function finish(job) {
  const { id, item, index, link, batch, kind, choice, label, part, size, title } = job, { saved } = remember(sources.get(link)), at = now();
  const same = saved.find(old => old.kind === kind && old.choice === choice && `${old.part}` === `${part}`);
  let piece = same;
  if (batch && same) Object.assign(same, { files: same.files + 1, size: same.size + size, at });  // the files of a list are kept together
  else {
    if (same?.missing) saved.splice(saved.indexOf(same), 1);
    saved.push(piece = file({ ...job, label: batch ? LIST_CHOICES.find(one => one.choice === choice).label : label }, at));
  }
  finished = [...finished, { job: id, item, index, link, piece: piece.id, kind, choice, label, part, title, at }].slice(-30);
  remove(job, true);
}

function remove(job, saved = false) {
  const { batch } = job;
  jobs = jobs.filter(other => other !== job);
  spent.delete(job.id);
  if (!batch) return;
  if (saved) batches[batch].saved++; else batches[batch].count--;
  if (!jobs.some(other => other.batch === batch)) delete batches[batch];
}

// --- Telling the page -----------------------------------------------------------------------

let tell = null, timer;

const live = () => ({ jobs, batches, finished, program: { state: "ready", engine: "2026.12.12" }, signed_in: { instagram: false } });

/** The page hears about every change a moment later, and while something is being saved ten times a second. */
function changed(after = 20) {
  clearTimeout(timer);
  timer = setTimeout(() => {
    jobs.filter(isBusy).forEach(advance);
    tell?.();
    if (jobs.some(isBusy)) changed(STEP);
  }, after);
}

export function listen(onChange) {
  tell = () => onChange(structuredClone({ ...live(), library, settings: changes }));
  changed();
}

// --- Answering the page -----------------------------------------------------------------------

export class Problem extends Error {
  constructor(code, detail = "") {
    super(code);
    this.code = code;
    this.detail = detail;
  }
}

export const get = async path => structuredClone(path === "history" ? { history: links } : { settings, history: links, version: "2.0", ...live() });

export async function post(path, body = {}, signal) {
  if (!Object.hasOwn(answers, path)) throw new Problem("bad_request", path);
  return structuredClone(await answers[path](body, signal) ?? {});
}

/** The address of a cover. All of them lie beside this file. */
export function cover({ link, glimpse, item, index }) {
  const source = sources.get(link ?? glimpse ?? items.get(item).link), { picture } = source.films?.[index ?? 0] ?? source;
  return `covers/${picture}.webp`;
}

const find = text => [...sources.values()].find(source => text.includes(source.id));

const answers = {
  async glimpse({ text }) {
    const source = find(text);
    if (!source || (source.site !== "YouTube" && !links.some(link => link.id === source.id))) return;  // Instagram shows nothing that early
    await wait(250);
    return { title: source.title, author: source.author, tall: source.tall, cover: `glimpse=${source.id}` };
  },

  async "look-up"({ text }, signal) {
    const source = find(text);
    await wait(!source ? 400 : opened.has(source.id) ? 250 : 1000);  // a link that was looked up before is still known
    if (signal?.aborted) throw new Problem("stopped");
    if (!source) throw new Problem(/https?:\/\/|\w\.\w/.test(text) ? "demo_link" : "bad_link");
    if (!opened.has(source.id)) {
      const { id: link, url, site, title, author, seconds, tall, films } = source, id = name("item"), about = { id, link, url, site, title, author, cover: true };
      opened.set(link, id);
      items.set(id, films
        ? { ...about, kind: "list", cut_short: false, choices: LIST_CHOICES,
          videos: films.map(({ url, title, author, seconds }, index) => ({ index, url, title, author, seconds, cover: true, known: true })) }
        : { ...about, kind: "single", seconds, tall, playlist: null, silent: false, choices: choices(source) });
    }
    if (queue.includes(source.id)) queue = [...queue.filter(id => id !== source.id), source.id];
    remember(source);
    changed();
    return items.get(opened.get(source.id));
  },

  download({ item: id, kind, choice, part }) {
    const item = items.get(id), job = start(item, sources.get(item.link), item.choices.find(one => one.kind === kind && one.choice === choice), { part });
    changed();
    return job;
  },

  "download-list"({ item: id, indexes, kind, choice }) {
    const item = items.get(id), { films } = sources.get(item.link), batch = name("batch");
    const fits = one => one.kind === kind && (kind === "music" ? one.choice === choice : choice === "best" || Number(one.choice) <= Number(choice));  // the next lower one, if need be
    batches[batch] = { title: item.title, link: item.link, count: indexes.length, saved: 0 };
    for (const index of indexes) start(item, films[index], { ...choices(films[index]).find(fits), choice }, { index, batch });
    changed();
    return { jobs: indexes.length };
  },

  jobs({ action, jobs: ids }) {
    for (const job of jobs.filter(one => ids.includes(one.id))) {
      if (action === "cancel") remove(job);
      if (action === "pause" && isBusy(job)) Object.assign(job, { state: "paused", speed: null, left: null });
      if (action === "resume" && !isBusy(job)) job.state = "waiting";
    }
    changed();
  },

  history({ action, link }) {
    if (action === "clear") links = [];
    if (action === "remove") links = links.filter(one => one.id !== link);
    library++;
    changed();
  },

  /** There are no files here, so the page says what the app would do. */
  open({ what, piece }) {
    if (what !== "file") throw new Problem(what === "folder" ? "demo_folder" : "demo_downloads");
    const { kind } = links.flatMap(link => link.saved).find(file => file.id === piece);
    throw new Problem(kind === "video" || kind === "music" ? "demo_play" : "demo_open");
  },

  settings(wanted) {
    if ("folder" in wanted) throw new Problem("demo_change");
    Object.assign(settings, wanted);
    changes++;
    changed();
    return { settings };
  },
};

document.addEventListener("click", async event => {
  if (!event.target.closest("a[href*='instagram.com']")) return;
  event.preventDefault();
  const { attempt } = await import("./message.js");
  attempt(() => { throw new Problem("demo_post"); });
});

// --- The clipboard ------------------------------------------------------------------------------
// “Paste” finds a sample link, a different one each time, or the link that was copied in the app just before.
// What the visitor has on the real clipboard is nobody's business.

const clipboard = navigator.clipboard;
let queue = [SAMPLES.video, SAMPLES.playlist, SAMPLES.reel], copied = null;

Object.defineProperty(navigator, "clipboard", { value: {
  async readText() {
    const text = copied ?? sources.get(queue[0]).url;
    copied = null;
    return text;
  },
  async writeText(text) {
    copied = text;
    await clipboard?.writeText(text);
  },
} });

// --- For the hand in tour.js -----------------------------------------------------------------------

/** Copies the link of a sample, as if somebody had done that on YouTube or Instagram. */
export const copy = sample => { copied = sources.get(SAMPLES[sample]).url; };

/** Makes a sample as it was in the beginning, whatever has happened to it since. */
export function rewind(sample) {
  const id = SAMPLES[sample];
  jobs.filter(job => job.link === id).forEach(job => remove(job));
  opened.delete(id);
  links = [...links.filter(link => link.id !== id), ...BEFORE.map(before).filter(link => link.id === id)].sort((a, b) => b.at - a.at);
  library++;
  changed();
}
