// What the sheet shows: nothing yet, a first glimpse, one video, or a list of them.

import { cover, el, picture } from "./core.js";
import { list, pile } from "./list.js";
import { appear, change } from "./motion.js";
import { about, single } from "./single.js";
import { t } from "./text.js";

const main = document.getElementById("main"), content = document.getElementById("content");

let view = null;     // what is on show: { kind, draw(), update(), save(), begin(), end() }
let before = null;   // what a glimpse took the place of, in case nothing comes of it

/** Shows what a look-up found, or closes the sheet again. With `focus`, the keyboard goes on from there. */
export function show(answer, focus = false, again) {
  const seen = answer && view?.kind === "glimpse" ? view.image : null;  // its picture is there already
  before = null;
  put(answer && (answer.kind === "list" ? list(answer, seen) : single(answer, seen, again)), focus, Boolean(seen));
  view?.begin?.();
}

/** Title and cover are known long before the qualities, so they are shown first. */
export async function glimpse(seen, many) {
  const image = picture(cover(Object.fromEntries(new URLSearchParams(seen.cover))));
  await Promise.race([image.decode().catch(() => {}), new Promise(done => setTimeout(done, 700))]);
  return focus => {
    before = view;
    put({ kind: "glimpse", image, draw: () => first(seen, image, many) }, focus);
  };
}

/** Puts a glimpse away. What was there before comes back. */
export function back() {
  if (view?.kind !== "glimpse") return;
  put(before);
  before = null;
  view?.begin?.();
}

function put(next, focus, known = false) {
  view?.end?.();
  change(() => { view = next; draw(false); }, { closes: !next });
  if (known) appear(content.querySelectorAll("[data-in]:not([data-known])"));
  if (focus) content.querySelector("h1")?.focus({ preventScroll: true });
}

/** Draws everything, or draws it `again` after a change of the language. */
export function draw(again = true) {
  const place = again ? content.scrollTop : 0;
  main.dataset.view = view?.kind ?? "start";
  content.hidden = !view;
  content.replaceChildren(...view?.draw() ?? []);
  update();
  content.scrollTop = place;
}

export const update = () => view?.update?.();

export const saveAtOnce = kind => view.save(kind);

/** Room for what is still being looked up. */
function first(seen, image, many) {
  const blank = (count, kind) => el("ul", { class: kind, "data-in": true, "aria-hidden": "true" },
    Array.from({ length: count }, (_, i) => el("li", { css: { "--i": i } }, el("i"), el("b"), el("s"))));
  if (many) return [el("section", { class: "many" }, pile(seen, el("div", { class: "pile", "data-picture": true }, image)), blank(7, "blank wide")), el("div", { class: "how" }, el("h2", { "data-in": true }, t("lookingSizes")), blank(5, "blank"))];
  return [about(seen, [image]), el("div", { class: "choices" }, el("section", {}, el("h2", { "data-in": true }, t("lookingSizes")), blank(6, "blank")))];
}
