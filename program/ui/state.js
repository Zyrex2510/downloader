// What the page knows about the program. app.js keeps it current; the other parts read it.

import { post } from "./core.js";

export const state = { settings: {}, history: [], jobs: [], batches: {}, finished: [], program: {}, signedIn: false, version: "" };

/** Downloads that were cancelled a moment ago and can still be brought back. */
export const dropped = new Set();

export const jobsOnShow = () => state.jobs.filter(job => !dropped.has(job.id));

/** What was saved out of a list since the program started: the list -> places in it. A playlist is known by its link, pasted links by their look-up. */
export const savedFrom = new Map();

export function remember(finished) {
  for (const { item, link, index } of finished) for (const list of [item, link]) savedFrom.set(list, (savedFrom.get(list) ?? new Set()).add(index));
}

export const isBusy = job => ["waiting", "starting", "downloading", "finishing"].includes(job.state);

/** Saves some settings. app.js hears about it and applies them. */
export async function change(settings) {
  state.settings = (await post("settings", settings)).settings;
  document.dispatchEvent(new Event("settings"));
}

/** Asks app.js to open a link, as if it had been pasted. With a lost file, that one is saved `again` at once. */
export const lookUp = (url, again) => document.dispatchEvent(new CustomEvent("look-up", { detail: { url, again } }));

/** Asks app.js to bring everything on show up to date, after something changed on this side of the program. */
export const refresh = () => document.dispatchEvent(new Event("refresh"));
