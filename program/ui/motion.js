// The moment when the sheet opens around what was found, changes, or closes again.
// Nothing depends on it: with animations switched off everything is simply there.

const $ = id => document.getElementById(id);
const main = $("main"), sheet = $("sheet"), content = $("content"), link = $("link"), go = $("go");
const frame = sheet.querySelector(".slot .marks:not(.behind)");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(.2, .8, .2, 1)";

let moving = [], rest;

const px = number => `${number}px`;
const middle = box => box.y + box.h / 2;
const move = (node, frames, options) => moving.push(node.animate(frames, { easing: EASE, fill: "backwards", ...options }));

/** Draws something new in the sheet and lets it grow or shrink to its new size. */
export function change(draw, { closes = false } = {}) {
  const opens = main.dataset.view === "start", before = look();
  settle();
  const ghost = closes && !opens && !calm.matches && leave();
  draw();
  if (calm.matches || document.hidden || (opens && closes)) return;

  const after = look(), time = { duration: opens ? 420 : 260 };
  sheet.classList.add("moving");
  content.style.width = px(content.offsetWidth);
  content.style.height = px(content.offsetHeight);
  move(sheet, [
    { width: px(before.box.width), height: px(before.box.height), marginBottom: px(after.box.height - before.box.height), translate: `0 ${px(before.box.top - after.box.top)}` },
    { width: px(after.box.width), height: px(after.box.height), marginBottom: "0px", translate: "0 0" },
  ], time);
  if (opens) open(before, after, time);
  if (ghost) close(ghost);
  rest = setTimeout(settle, time.duration + 60);
}

/** Where the parts of the sheet are now, seen from its corner. */
function look() {
  const box = sheet.getBoundingClientRect(), picture = content.querySelector("[data-picture]");
  const place = node => {
    const { left, top, width, height } = node.getBoundingClientRect();
    return { x: left - box.left, y: top - box.top, w: width, h: height };
  };
  const corners = picture?.querySelector(".marks") ?? picture;
  return { box, link: place(link), go: place(go), frame: place(frame), picture: picture && place(picture), corners: corners && place(corners), type: parseFloat(getComputedStyle(link).fontSize) };
}

/** The cover appears in the waiting frame, then the frame and everything around it grow together. */
function open(before, after, time) {
  const zoom = before.type / after.type, right = before.link.x - after.link.x, down = middle(before.link) - middle(after.link);
  const spare = Math.max(0, after.link.w - before.link.w / zoom);  // nothing of the text may run out of the box
  move(link, [
    { translate: `${px(right)} ${px(down)}`, scale: zoom, clipPath: `inset(0 ${px(spare)} 0 0)`, easing: "cubic-bezier(.2, .8, .4, 1)" },
    { translate: `${px(right)} 0`, scale: 1 + (zoom - 1) * .3, clipPath: `inset(0 ${px(spare * .65)} 0 0)`, offset: .3, easing: "cubic-bezier(.4, .2, .2, 1)" },
    { translate: "0 0", scale: 1, clipPath: "inset(0 0 0 0)" },
  ], { ...time, easing: "linear" });
  move(go, [
    { transform: `translate(${px(before.go.x + before.go.w - after.go.x - after.go.w)}, ${px(middle(before.go) - middle(after.go))}) scale(${before.go.h / after.go.h})` },
    { transform: "none" },
  ], time);

  move(link.form, [{ borderColor: "transparent" }, { borderColor: "transparent" }], { duration: 160 });
  move($("clear"), [{ opacity: 0 }, { opacity: 1 }], { duration: 160, delay: 200 });

  const picture = content.querySelector("[data-picture]"), corners = picture.querySelector(".marks"), end = after.picture, last = after.corners;
  move(picture, [
    { transform: `translate(${px(before.frame.x - end.x)}, ${px(before.frame.y - end.y)}) scale(${before.frame.h / end.h})` },
    { transform: "none" },
  ], time);
  move(picture, [{ opacity: 0 }, { opacity: 1 }], { duration: 120 });
  const flying = document.createElement("span"), at = spot => ({ left: px(spot.x), top: px(spot.y), width: px(spot.w), height: px(spot.h) });
  flying.className = "marks";
  sheet.append(flying);
  move(flying, [{ ...at(before.frame), color: "var(--act)" }, { ...at(last), color: "#fff" }], { ...time, fill: "both" });
  if (corners) move(corners, [{ opacity: 0 }, { opacity: 0 }], time);
  else move(flying, [{ opacity: 1 }, { opacity: 1, offset: .5 }, { opacity: 0 }], { ...time, fill: "both" });

  content.querySelectorAll("[data-in]").forEach((part, i) => move(part, [{ opacity: 0, translate: "0 8px" }, { opacity: 1, translate: "0 0" }],
    { duration: 200, delay: 120 + Math.min(i, 14) * 12, easing: "ease-out" }));
}

/** What was on show stays for a moment, so that it can fade. */
function leave() {
  const ghost = content.cloneNode(false), scrolled = content.scrollTop;
  ghost.removeAttribute("id");
  ghost.inert = true;
  ghost.classList.add("ghost");
  for (const side of ["Top", "Width", "Height"]) ghost.style[side.toLowerCase()] = px(content[`offset${side}`]);
  ghost.append(...content.childNodes);
  sheet.append(ghost);
  ghost.scrollTop = scrolled;
  return ghost;
}

function close(ghost) {
  move(ghost, [{ opacity: 1 }, { opacity: 0 }], { duration: 110, easing: "ease-out", fill: "both" });
  for (const part of [frame.parentElement, link, go, $("say"), $("ask")]) move(part, [{ opacity: 0 }, { opacity: 1 }], { duration: 160, delay: 90, easing: "ease-out" });
}

/** New parts of something that is already on show fade in. */
export function appear(parts) {
  if (calm.matches || document.hidden) return;
  [...parts].forEach((part, i) => move(part, [{ opacity: 0 }, { opacity: 1 }], { duration: 180, delay: Math.min(i, 14) * 12, easing: "ease-out" }));
}

/** Ends whatever is still moving and clears what only the movement needed. */
function settle() {
  clearTimeout(rest);
  moving.splice(0).forEach(one => one.cancel());
  sheet.querySelectorAll(":scope > .marks, :scope > .ghost").forEach(node => node.remove());
  sheet.classList.remove("moving");
  content.style.width = content.style.height = "";
}
