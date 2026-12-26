// Runs before anything is painted, so that nobody first sees the wrong light or the wrong language. page.js uses it too.

const page = document.documentElement;
const night = matchMedia("(prefers-color-scheme: dark)");

/** What was chosen on this page. Some browsers forbid to keep anything; then the page forgets it, and that is all. */
const memory = {
  get(name) { try { return localStorage.getItem(name); } catch { return null; } },
  set(name, value) { try { localStorage.setItem(name, value); return true; } catch { return false; } },
};

let theme = memory.get("theme") ?? "system";  // light, dark, or whatever the system has

/** Shows the page in the light that was chosen. Everything that differs hangs on this one attribute, so it all changes at once. */
function shine() {
  const dark = theme === "dark" || (theme === "system" && night.matches);
  page.dataset.theme = dark ? "dark" : "light";
  document.querySelector("meta[name=theme-color]").content = dark ? "#1e2522" : "#e4eae7";
}

shine();
night.addEventListener("change", shine);

// Somebody who opens / for the first time is sent to the language of the browser. From then on the choice at the top counts.
if (location.pathname === "/") {
  const spoken = navigator.languages.map(name => name.split("-")[0]).find(name => ["en", "uz", "ru"].includes(name));
  const language = memory.get("language") ?? spoken ?? "en";
  if (memory.set("language", language) && language !== "en") {
    page.classList.add("leaving");
    location.replace(`/${language}/${location.search}${location.hash}`);
  }
}

// What style.css shows depends on what this browser can do.
page.classList.add("scripts");
if (CSS.supports("color", "light-dark(red, red)") && "popover" in page) page.classList.add("live");  // else the app would not run here, and its picture stays
if (matchMedia("(pointer: coarse)").matches && !navigator.userAgent.includes("Windows")) page.classList.add("phone");
