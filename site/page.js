// The page around the app: the list that plays it, the light that both share, and the two main buttons.
// The app runs in a frame. Page and app talk through messages, see tour.js for the other side.

/* global page, memory, theme:writable, shine -- from first.js */

const $ = id => document.getElementById(id);

// --- The app in its window -----------------------------------------------------------

const wide = matchMedia("(min-width: 820px)");  // on a phone a picture takes its place, see style.css
let app = null, ready = false;
let wanted = null;  // an act that somebody asked for before the app was there

function open() {
  if (app || !wide.matches || !page.classList.contains("live")) return;
  app = document.createElement("iframe");
  app.title = $("app").dataset.title;
  app.src = `/app/?${new URLSearchParams({ language: page.lang, theme })}`;
  $("app").append(app);
}

const tell = message => app?.contentWindow.postMessage(message, location.origin);

addEventListener("message", ({ origin, source, data }) => {
  if (origin !== location.origin || source !== app?.contentWindow) return;
  if (data.ready) {
    ready = true;
    follow(app.contentDocument.documentElement);
    tell({ theme });
    if (wanted) tell({ play: wanted });
  }
  if ("act" in data) show(data.act, data.done);
});

wide.addEventListener("change", open);
open();

// --- The list beside it --------------------------------------------------------------

const acts = [...document.querySelectorAll(".act")];

/** Fills the row of the act that is being played, like a quality that is being saved in the app. */
function show(name, done = 0) {
  for (const row of acts) {
    const plays = row.dataset.act === name;
    row.classList.toggle("plays", plays);
    row.style.setProperty("--done", plays ? done : 0);
    if (plays) row.setAttribute("aria-describedby", "playing"); else row.removeAttribute("aria-describedby");
  }
}

for (const row of acts) {
  row.addEventListener("click", () => {
    wanted = row.dataset.act;
    if (ready) tell({ play: wanted });
    show(wanted);
    document.querySelector(".window").scrollIntoView({ block: "nearest" });
  });
}

addEventListener("keydown", ({ key }) => { if (key === "Escape") tell({ stop: true }); });

// --- Light and language ----------------------------------------------------------------

function choose(wanted) {
  theme = wanted;
  memory.set("theme", theme);
  shine();
}

/** The app has a switch for the light as well. Whichever is pressed, the page changes in the same moment as the app does. */
function follow(html) {
  new MutationObserver(() => choose(html.dataset.theme)).observe(html, { attributeFilter: ["data-theme"] });
}

$("look").addEventListener("click", () => {
  const wanted = page.dataset.theme === "dark" ? "light" : "dark";
  if (ready) tell({ theme: wanted }); else choose(wanted);  // the app changes, and the page follows it
});

for (const link of document.querySelectorAll(".languages a")) {
  for (const press of ["click", "auxclick"]) link.addEventListener(press, () => memory.set("language", link.lang));
}

// --- The two main buttons ----------------------------------------------------------------

/** Two texts share one place, so that nothing jumps when one takes over from the other. */
function swap(first, second) {
  first.classList.add("later");
  second.classList.remove("later");
}

/** For people who listen to the page. */
const say = node => { $("news").textContent = node.textContent; };

$("get").addEventListener("click", () => {
  swap($("fits"), $("coming"));
  say($("coming"));
});

$("send").addEventListener("click", async () => {
  const address = document.querySelector("link[rel=canonical]").href, [send, copied] = $("send").children;
  try {
    await navigator.share({ title: document.title, url: address });
  } catch (error) {
    if (error.name === "AbortError") return;  // the sheet was closed again
    await copy(address);
    swap(send, copied);
    say(copied);
    setTimeout(swap, 3000, copied, send);
  }
});

/** The browser inside a chat app often has neither a share sheet nor a clipboard, but this old way works there. */
async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const field = document.createElement("textarea");
    field.value = text;
    field.className = "unseen";
    document.body.append(field);
    field.select();
    document.execCommand("copy");
    field.remove();
  }
}
