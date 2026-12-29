// Draws typing as a roll: one lane per finger, one bar per key. Returns markup, so that
// dev/prerender.mjs can put the first example into index.html with the same code.

import { baseKey, fingerOf } from "./humankeys.js";

const ICONS = new Set(["Shift", "Backspace", "Enter", "Tab"]);
const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };
const RIGHT_LITTLE_FINGER = 8;

export const escape = (text) => text.replace(/[&<>"]/g, (character) => ESCAPES[character]);

const icon = (key) => `<svg aria-hidden="true"><use href="#${key.toLowerCase()}"/></svg>`;
const face = (key) => (ICONS.has(key) ? icon(key) : escape(key));

/** Shift has the first lane, because the recordings do not say which of the two it was. */
export function laneOf(key) {
  if (key === "Shift") return 0;
  if (key === "Tab") return 1;
  return 1 + (fingerOf(baseKey(key)) ?? RIGHT_LITTLE_FINGER);
}

export function barHtml({ key, down, up, lane = laneOf(key) }) {
  const tapped = up === down ? " tapped" : "";
  return `<i class="key${tapped}" style="--lane:${lane};--down:${down.toFixed(4)};--hold:${(up - down).toFixed(4)}"><b>${face(key)}</b></i>`;
}

/** Times during which two keys are down, leaving out Shift, which is meant to overlap. */
export function overlaps(strokes) {
  const found = [];
  let latest = -Infinity;
  for (const { key, down, up } of strokes) {
    if (key === "Shift") continue;
    if (down < latest) found.push([down, Math.min(latest, up)]);
    latest = Math.max(latest, up);
  }
  return found;
}

export const bandsHtml = (strokes) =>
  overlaps(strokes)
    .map(
      ([from, to]) =>
        `<i class="band" style="--down:${from.toFixed(4)};--hold:${(to - from).toFixed(4)}"></i>`,
    )
    .join("");

export const rollHtml = (strokes) => bandsHtml(strokes) + strokes.map(barHtml).join("");

export function rulerHtml(seconds) {
  return Array.from(
    { length: Math.floor(seconds) + 1 },
    (_, second) => `<span style="--down:${second}">${second} s</span>`,
  ).join("");
}

/** The same text at the same speed from a loop that sends a key and waits. */
export function fixedDelay(text, strokes) {
  const characters = [...text];
  const presses = strokes.filter(({ key }) => key !== "Shift").map(({ down }) => down);
  const delay = (presses.at(-1) - presses[0]) / Math.max(1, characters.length - 1);
  return characters.map((character, i) => ({
    key: { "\n": "Enter", "\t": "Tab" }[character] ?? character,
    down: i * delay,
    up: i * delay,
  }));
}

export function factsHtml(strokes, characters) {
  const keys = strokes.filter(({ key, up }) => key !== "Shift" && up !== null);
  if (keys.length < 2) return "";
  const holds = keys.map(({ down, up }) => Math.round(1000 * (up - down)));
  const [shortest, longest] = [Math.min(...holds), Math.max(...holds)];
  const speed = Math.round((12 * (characters - 1)) / (keys.at(-1).down - keys[0].down));
  const count = overlaps(strokes).length;
  return [
    speed > 0 && Number.isFinite(speed) ? `${speed} words per minute` : "",
    longest ? `Keys held ${shortest} to ${longest} ms` : "Keys released at once",
    count === 1 ? "1 overlap" : `${count || "No"} overlaps`,
  ]
    .filter(Boolean)
    .map((fact) => `<li>${fact}</li>`)
    .join("");
}

// ---- where the keystrokes come from ----

const show = (text) => escape(text).replaceAll(" ", '<span class="space"> </span>');

const correction = ({ kind, meant, typed }) => {
  const [m, t] = [meant, typed].map((key) => `<b>${key === " " ? "space" : show(key)}</b>`);
  return { w: `${t} for ${m}`, s: `left out ${m}`, a: `extra ${t}`, x: "swapped two" }[kind];
};

/** Cut typing where it jumps from one place in the recordings to another. */
function pieces(strokes) {
  const found = [];
  for (const stroke of strokes) {
    if (stroke.key === "Shift") continue;
    const last = found.at(-1);
    const { source, slip } = stroke;
    // The last key before a break has no keystroke of its own. It is the end of a pair.
    const follows = slip
      ? last?.slip === slip
      : last && !last.slip && (source === undefined || source === last.source + last.keys.length);
    if (follows) last.keys.push(stroke.key);
    else found.push({ keys: [stroke.key], source, slip });
  }
  return found;
}

export function splicesHtml({ person, strokes }) {
  return pieces(strokes)
    .map(({ keys, source, slip }) => {
      const typed = keys
        .map((key) => (key === " " ? '<span class="space"> </span>' : face(key)))
        .join("");
      let origin = "";
      if (slip) origin = correction(slip);
      else if (source !== undefined) {
        const end = source + keys.length;
        const { text } = person;
        origin =
          escape(text.slice(Math.max(0, source - 4), source)) +
          `<b>${show(text.slice(source, end))}</b>` +
          escape(text.slice(end, end + 4));
      }
      return `<li${slip ? ' class="slip"' : ""}><span class="piece">${typed}</span><span class="origin">${origin}</span></li>`;
    })
    .join("");
}

export const personSentence = (person, count) =>
  `This was person ${person.number} of ${count}, who usually types ${Math.round(person.wpm)} words per minute.`;
