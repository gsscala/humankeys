// Check the JavaScript port against the Python package.
//
//     python site/dev/make_fixture.py && node site/dev/port.mjs

import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { Rng, decodeLibrary, generate } from "../humankeys.js";

const read = (path) => readFile(new URL(path, import.meta.url));
const file = await read("../assets/typing.bin");
assert.ok(
  file.equals(await read("../../src/humankeys/data/typing.bin")),
  "typing.bin differs from the package's",
);

const people = await decodeLibrary(file);
const { wpm, cases } = JSON.parse(await read("fixture.json"));
assert.equal(people.length, wpm.length);
people.forEach((person, i) => assert.ok(Math.abs(person.wpm - wpm[i]) < 1e-9, `speed of ${i}`));

let worst = 0;
let count = 0;
for (const [number, expected] of cases.entries()) {
  let used = 0;
  const { strokes } = generate(people, expected.text, {
    ...expected.options,
    person: people[expected.person],
    rng: new Rng(() => expected.uniform[used++]),
  });
  assert.equal(used, expected.uniform.length, `case ${number}: random numbers used`);
  assert.deepEqual(
    strokes.map(({ key }) => key),
    expected.strokes.map(([key]) => key),
    `case ${number}: keys`,
  );
  strokes.forEach(({ down, up }, i) => {
    const [, expectedDown, expectedUp] = expected.strokes[i];
    for (const difference of [down - expectedDown, up - expectedUp]) {
      assert.ok(Math.abs(difference) < 1e-8, `case ${number}, keystroke ${i}: ${difference}`);
      worst = Math.max(worst, Math.abs(difference));
    }
  });
  count += strokes.length;
}
console.log(
  `${cases.length} cases with ${count} keystrokes agree; largest difference ${worst.toExponential(1)} s`,
);
