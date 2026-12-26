// Short messages at the foot of the right side, some with a way back.

import { problem, t } from "./text.js";

const news = document.getElementById("news"), box = document.getElementById("toast"), text = box.firstElementChild, button = box.lastElementChild;
let timer, last = null;

function show(words, seconds, undo) {
  settle();
  text.textContent = words;
  announce(words);
  button.hidden = !undo;
  button.onclick = undo;
  box.hidden = false;
  pointed = false;
  timer = setTimeout(end, seconds * 1000);
}

/** Tells something to people who listen to the page. */
export function announce(words) {
  news.textContent = "";
  setTimeout(() => { news.textContent = words; }, 50);
}

/** A message stays while somebody points at it or is about to press its button, but not for a pointer that only rests there. */
function end() {
  if (document.hasFocus() && (pointed || box.matches(":focus-within"))) timer = setTimeout(end, 1500); else settle();
}
let pointed = false;
box.onpointermove = event => { pointed ||= Boolean(event.movementX || event.movementY); };
box.onpointerleave = () => { pointed = false; };

/** Ends the message on show. Whatever it could have undone is final from now on. */
export function settle() {
  clearTimeout(timer);
  box.hidden = true;
  const finish = last;
  last = null;
  return finish?.();
}

export const toast = words => show(words, 5);

/** Tells about something that is not final yet: either back() is called, or finish() once the message is gone. */
export function undoable(words, back, finish) {
  show(words, 7, () => { last = null; settle(); back(); });
  last = finish;
}

addEventListener("pagehide", settle);
document.addEventListener("keydown", event => {
  if (!event.ctrlKey || event.code !== "KeyZ" || !last || event.target.matches(".field, #link")) return;
  event.preventDefault();
  button.click();
});

/** Runs a request and tells what went wrong, if anything did. */
export async function attempt(action) {
  try {
    return await action();
  } catch (error) {
    if (!error.code) throw error;  // a mistake in this page, not an answer of the program
    toast(error.code === "stopped" ? t("stopped") : problem(error.code));
  }
}
