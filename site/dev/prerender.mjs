// Put the first example into index.html, for visitors without JavaScript and for the
// moment before the recordings have loaded. Run it after changing the package or roll.js.
//
//     node site/dev/prerender.mjs

import { readFile, writeFile } from "node:fs/promises";
import { Rng, decodeLibrary, generate } from "../humankeys.js";
import {
  factsHtml,
  fixedDelay,
  personSentence,
  rollHtml,
  rulerHtml,
  splicesHtml,
} from "../roll.js";
import { seeded } from "./seeded.mjs";

const at = (path) => new URL(path, import.meta.url);
const people = await decodeLibrary(await readFile(at("../assets/typing.bin")));
let page = await readFile(at("../index.html"), "utf8");
const text = page.match(/<textarea[^>]*>([^<]*)/)[1];
const wpm = Number(page.match(/type="range"[^>]* value="(\d+)"/)[1]);
const typos = Number(page.match(/name="typos" value="(\d+)" checked/)[1]);

const typing = generate(people, text, { wpm, typos, rng: new Rng(seeded(14)) });
const fixed = fixedDelay(text, typing.strokes);
const seconds = Math.max(...typing.strokes.map(({ up }) => up)) + 1;
const parts = {
  roll: rollHtml(typing.strokes),
  facts: factsHtml(typing.strokes, text.length),
  fixed: rollHtml(fixed),
  "fixed facts": factsHtml(fixed, text.length),
  ruler: rulerHtml(seconds),
  who: personSentence(typing.person, people.length),
  splices: splicesHtml(typing),
};
for (const [name, html] of Object.entries(parts)) {
  const [start, end] = [`<!-- ${name} -->`, `<!-- /${name} -->`];
  const from = page.indexOf(start) + start.length;
  const to = page.indexOf(end);
  if (to < 0) throw new Error(`index.html has no place for ${name}`);
  page = page.slice(0, from) + html + page.slice(to);
}
page = page.replace(/--seconds:[\d.]+/, `--seconds:${seconds.toFixed(2)}`);
await writeFile(at("../index.html"), page);
