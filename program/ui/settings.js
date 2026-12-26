// The settings, which take the place of the history while they are open.

import { el, host, post, svg } from "./core.js";
import { attempt, toast } from "./message.js";
import { change, state } from "./state.js";
import { LANGUAGES, t } from "./text.js";

const $ = id => document.getElementById(id);
const button = (name, onclick, id, kind = "edged") => el("button", { class: kind, id, onclick }, t(name));

export function showSettings() {
  if ($("settings").hidden || document.activeElement?.id === "folder-path") return;
  const { settings } = state, held = document.activeElement?.id;
  $("settings-list").replaceChildren(...[
    folder(settings),
    options("afterPaste", "after_paste", "radio", { ask: t("pasteAsk"), video: t("pasteVideo"), music: t("pasteMusic") }),
    options("theme", "theme", "look", { light: t("light"), dark: t("dark"), system: t("system") }),
    options("language", "language", "radio", LANGUAGES),
    host.present && el("label", { class: "radio" }, el("input", { class: "tick", type: "checkbox", id: "notify", checked: settings.notify, onchange: event => save({ notify: event.target.checked }) }), t("notify")),
    host.present && account(),
    clearing(),
    el("p", { class: "note" }, [t("version", { version: state.version }), state.program.engine && t("engine", { engine: state.program.engine })].filter(Boolean).join(" ")),
  ].filter(Boolean));
  if (held) $(held)?.focus({ preventScroll: true });
}

const save = settings => attempt(() => change(settings));

function options(title, name, kind, names) {
  return el("fieldset", { class: `${kind}s` }, el("legend", {}, t(title)), el("div", {}, Object.entries(names).map(([value, text]) => el("label", { class: kind },
    el("input", { type: "radio", name, id: `${name}-${value}`, checked: state.settings[name] === value, onchange: () => save({ [name]: value }) }),
    kind === "look" && svg("svg", { viewBox: "0 0 96 54", "aria-hidden": "true" }, svg("use", { href: `#look-${value}` })), text))));
}

function folder(settings) {
  const typed = el("input", { class: "field", id: "folder-path", "aria-label": t("folder"), spellcheck: "false", value: settings.folder });
  const pick = async () => {
    const path = host.present ? (await host.ask({ type: "pick-folder", start: settings.folder, title: t("chooseFolder") }, "folder")).path : typed.value.trim();
    if (path) save({ folder: path });
  };
  return el("section", {}, el("h3", {}, t("folder")), host.present ? el("p", { class: "path" }, settings.folder) : typed,
    el("div", { class: "beside" }, button("change", pick, "change-folder"), button("openFolder", () => attempt(() => post("open", { what: "downloads" })), "see-folder")));
}

export const signIn = () => host.send({ type: "sign-in", site: "instagram", title: t("signInTitle") });

const account = () => el("section", {}, el("h3", {}, t("instagram")), el("p", { class: "note" }, t(state.signedIn ? "signedIn" : "instagramNote")),
  el("div", { class: "beside" }, state.signedIn ? button("signOut", () => host.send({ type: "sign-out", site: "instagram" }), "sign") : button("signIn", signIn, "sign")));

function clearing() {
  const box = el("section", {}, button("clearHistory", ask, "clear-history"));
  function ask() {
    box.replaceChildren(el("h3", {}, t("clearAsk")), el("p", { class: "note" }, t("clearNote")), el("div", { class: "beside" },
      button("clearHistory", async () => {
        await attempt(async () => { await post("history", { action: "clear" }); toast(t("cleared")); });
        showSettings();
        $("clear-history").focus();
      }, "clear-yes"),
      button("clearNo", () => { showSettings(); $("clear-history").focus(); }, "clear-no", "plain")));
    $("clear-no").focus();
  }
  return box;
}

export function openSettings(open) {
  $("settings").hidden = !open;
  $("history").hidden = open;
  $("open-settings").setAttribute("aria-expanded", open);
  showSettings();
  $(open ? "close-settings" : "open-settings").focus({ preventScroll: true });
}

$("open-settings").onclick = () => openSettings($("settings").hidden);
$("close-settings").onclick = () => openSettings(false);
