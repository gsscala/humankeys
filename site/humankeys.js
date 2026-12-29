// JavaScript port of the humankeys Python package (keyboard.py, library.py, stitching.py
// and typist.py), used by the demo on this page.
// dev/port.mjs checks it against the Python original.

const NEARBY = 3;
const STRETCH = 50;

const CONTEXT = 2;
const TEMPO = 5;
const TOUCH = 5;
const OTHER_PAIR = 1.5;
const CONTINUE = 2.5;
const ENOUGH = 6;
const CANDIDATES = 40;

const SPEED_MATCH = 0.12;
const HOLD_SHARE = 0.35;
const GAP_NOISE = 0.05;
const HOLD_NOISE = 0.04;
const SHORTEST_HOLD = 0.01;
const CLEARANCE = 0.005;
const NAMES = { "\n": "Enter", "\t": "Tab" };

const clamp = (value, low, high) => Math.max(low, Math.min(high, value));

function median(values) {
  const sorted = Float64Array.from(values).sort();
  const middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

/** Same algorithms as Python's random.Random, on top of any uniform source. */
export class Rng {
  constructor(uniform = Math.random) {
    this.random = uniform;
    this.spare = null;
  }
  below(n) {
    const steps = 2 ** 53;
    const limit = (steps - (steps % n)) / steps;
    let r = this.random();
    while (r >= limit) r = this.random();
    return Math.floor(r * steps) % n;
  }
  choice(values) {
    return values[this.below(values.length)];
  }
  weighted(values, weights) {
    let total = 0;
    const cumulative = weights.map((weight) => (total += weight));
    const drawn = this.random() * total;
    const index = cumulative.findIndex((sum) => sum > drawn);
    return values[index < 0 ? values.length - 1 : index];
  }
  sample(values, count) {
    const n = values.length;
    const small = 21 + (count > 5 ? 4 ** Math.ceil(Math.log(count * 3) / Math.log(4)) : 0);
    if (n <= small) {
      const pool = [...values];
      return Array.from({ length: count }, (_, i) => {
        const j = this.below(n - i);
        const picked = pool[j];
        pool[j] = pool[n - i - 1];
        return picked;
      });
    }
    const seen = new Set();
    return Array.from({ length: count }, () => {
      let j = this.below(n);
      while (seen.has(j)) j = this.below(n);
      seen.add(j);
      return values[j];
    });
  }
  gauss() {
    let z = this.spare;
    this.spare = null;
    if (z === null) {
      const angle = this.random() * 2 * Math.PI;
      const radius = Math.sqrt(-2 * Math.log(1 - this.random()));
      z = Math.cos(angle) * radius;
      this.spare = Math.sin(angle) * radius;
    }
    return z;
  }
}

// ---- keyboard.py ----

const FINGERS = ["`1qaz", "2wsx", "3edc", "45rtfgvb", "", "67yuhjnm", "8ik,", "9ol.", "0-=p[]\\;'/"];
const SPACE = " ";
const SHIFTED = new Map(
  [...'~!@#$%^&*()_+{}|:"<>?'].map((character, i) => [character, "`1234567890-=[]\\;',./"[i]]),
);

export const baseKey = (character) => SHIFTED.get(character) ?? character.toLowerCase();
export const needsShift = (character) =>
  SHIFTED.has(character) || /^[A-Z]$/.test(character);

/** 0 to 3 from the left little finger to the index finger, 4 thumb, 5 to 8 right hand. */
export function fingerOf(key) {
  if (key === SPACE) return 4;
  const finger = FINGERS.findIndex((keys) => keys.includes(key));
  return finger < 0 ? null : finger;
}

const isLetter = (key) => /^\p{L}+$/u.test(key);

function relation(first, second) {
  if (first === second) return "repeat";
  if (first === SPACE || second === SPACE) {
    const kind = isLetter(first === SPACE ? second : first) ? "letter" : "symbol";
    return first === SPACE ? `space-${kind}` : `${kind}-space`;
  }
  const [a, b] = [fingerOf(first), fingerOf(second)];
  if (a === null || b === null) return "unknown";
  if (!isLetter(first) || !isLetter(second)) return "symbol";
  if (a === b) return "finger";
  return a < 4 === b < 4 ? "hand" : "alternate";
}

// ---- library.py ----

const pairOf = (first, second) => [baseKey(first), needsShift(second), baseKey(second)];

function append(map, key, ...values) {
  if (!map.has(key)) map.set(key, []);
  for (const value of values) map.get(key).push(value);
}

class Effects {
  constructor(keys, values) {
    this.keys = keys;
    this.values = values;
  }
  of(first, second) {
    return this.values[this.#index(first) * this.keys.length + this.#index(second)];
  }
  #index(character) {
    const key = baseKey(character);
    const index = this.keys.indexOf(/^[\p{Nd}¹²³]$/u.test(key) ? "0" : key);
    return index >= 0 ? index : this.keys.indexOf("?");
  }
}

class Person {
  constructor(fields) {
    Object.assign(this, fields);
    const typed = this.gaps.filter((gap) => gap);
    const speeds = [];
    for (let start = 0; start + STRETCH <= typed.length; start += STRETCH) {
      const time = typed.slice(start, start + STRETCH).reduce((sum, gap) => sum + gap, 0);
      speeds.push((12 * STRETCH) / time);
    }
    this.wpm = median(speeds);
    this.slipRate = this.slips.length / this.text.length;
  }

  /** The rest takes some milliseconds per person, so it waits until somebody is picked. */
  prepare() {
    if (this.pairs) return;
    this.slipsByCharacter = new Map();
    for (const slip of this.slips) append(this.slipsByCharacter, slip.meant, slip);
    this.pairs = new Map();
    const parts = new Map();
    for (let i = 0; i + 1 < this.gaps.length; i++) {
      if (!this.gaps[i]) continue;
      const pair = pairOf(this.text[i], this.text[i + 1]);
      append(this.pairs, pair.join(), i);
      parts.set(pair.join(), pair);
    }
    this.relations = new Map();
    for (const [key, indices] of this.pairs) {
      const [first, shifted, second] = parts.get(key);
      append(this.relations, `${relation(first, second)},${shifted}`, ...indices);
    }
    this.tempo = this.#localLevel(this.gaps, this.gapEffects);
    this.touch = this.#localLevel(this.holds, this.holdEffects);
  }

  #localLevel(times, effects) {
    const { text } = this;
    const excess = times.map((time, i) =>
      time && i + 1 < text.length ? Math.log(time) - effects.of(text[i], text[i + 1]) : null,
    );
    const usual = median(excess.filter((value) => value !== null));
    return excess.map((_, i) => {
      let sum = 0;
      let count = 0;
      for (let j = Math.max(0, i - NEARBY); j < Math.min(excess.length, i + NEARBY); j++) {
        if (excess[j] === null) continue;
        sum += clamp(excess[j] - usual, -1, 1);
        count++;
      }
      return count ? sum / count : 0;
    });
  }
}

/** Decode typing.bin: one line of JSON, then a zlib stream of consecutive arrays. */
export async function decodeLibrary(buffer) {
  const bytes = new Uint8Array(buffer);
  const newline = bytes.indexOf(10);
  const header = JSON.parse(new TextDecoder().decode(bytes.subarray(0, newline)));
  const stream = new Blob([bytes.subarray(newline + 1)])
    .stream()
    .pipeThrough(new DecompressionStream("deflate"));
  const view = new DataView(await new Response(stream).arrayBuffer());

  let position = 0;
  const take = (count, size, read) =>
    Array.from({ length: count }, () => {
      const value = read(position);
      position += size;
      return value;
    });
  const characters = (count) =>
    take(count, 1, (at) => String.fromCharCode(view.getUint8(at))).join("");
  const seconds = (count) => take(count, 2, (at) => view.getUint16(at, true) / 1000);
  const split = (values, counts) => {
    let start = 0;
    return counts.map((count) => values.slice(start, (start += count)));
  };
  const total = (counts) => counts.reduce((sum, count) => sum + count, 0);

  const { keystrokes } = header;
  const text = characters(total(keystrokes));
  const holds = seconds(text.length);
  const gaps = seconds(text.length);
  const leads = seconds(total(header.shifts));
  const rests = seconds(leads.length);
  const shifts = leads.map((lead, i) => [lead, rests[i]]);

  const count = total(header.slips);
  const labels = characters(3 * count);
  const lengths = take(count, 1, (at) => view.getUint8(at));
  const waits = split(seconds(total(lengths) + count), lengths.map((n) => n + 1));
  const presses = split(seconds(total(lengths)), lengths);
  const slips = waits.map((wait, i) => {
    const [kind, meant, typed] = labels.slice(3 * i, 3 * i + 3);
    return { kind, meant, typed, waits: wait, holds: presses[i] };
  });

  const { keys } = header;
  const [holdEffects, gapEffects] = [0, 1].map(
    () => new Effects(keys, take(keys.length ** 2, 1, (at) => view.getInt8(at) / header.effect_scale)),
  );

  const parts = [text, holds, gaps].map((values) => split(values, keystrokes));
  const ownShifts = split(shifts, header.shifts);
  const ownSlips = split(slips, header.slips);
  return keystrokes.map(
    (_, i) =>
      new Person({
        number: i + 1,
        text: parts[0][i],
        holds: parts[1][i],
        gaps: parts[2][i],
        shifts: ownShifts[i].length ? ownShifts[i] : shifts,
        slips: ownSlips[i],
        holdEffects,
        gapEffects,
      }),
  );
}

// ---- stitching.py ----

/**
 * For each character but the last, the index of a recorded keystroke to use for it. A
 * generator, as in Python, so that random numbers are drawn in the same order.
 */
function* stitch(person, text, rng) {
  let expected = null;
  for (let i = 0; i + 1 < text.length; i++) {
    const pair = pairOf(text[i], text[i + 1]);
    const candidates = findCandidates(person, pair, rng);
    if (expected !== null && person.gaps[expected]) {
      const recorded = pairOf(person.text[expected], person.text[expected + 1]);
      if (recorded.join() === pair.join()) candidates.push([expected, -CONTINUE]);
    }
    const weights = candidates.map(([source, start]) => {
      let cost = start + CONTEXT * differingNeighbors(person.text, source, text, i);
      if (expected !== null) {
        cost +=
          TEMPO * Math.abs(person.tempo[source] - person.tempo[expected]) +
          TOUCH * Math.abs(person.touch[source] - person.touch[expected]);
      }
      return Math.exp(-cost);
    });
    const [source] = rng.weighted(candidates, weights);
    yield source;
    expected = Math.min(source + 1, person.text.length - 1);
  }
}

function findCandidates(person, pair, rng) {
  const some = (sources) =>
    sources.length > CANDIDATES ? rng.sample(sources, CANDIDATES) : sources;
  const exact = person.pairs.get(pair.join()) ?? [];
  const candidates = some(exact).map((source) => [source, 0]);
  if (exact.length < ENOUGH) {
    const [first, shifted, second] = pair;
    const kind = relation(first, second);
    const similar =
      person.relations.get(`${kind},${shifted}`) ??
      person.relations.get(`${kind},false`) ??
      person.relations.get("alternate,false");
    for (const source of some(similar)) candidates.push([source, OTHER_PAIR]);
  }
  return candidates;
}

function differingNeighbors(recorded, source, text, index) {
  const key = (characters, position) => baseKey(characters[position] ?? SPACE);
  return [-1, 2].filter((offset) => key(recorded, source + offset) !== key(text, index + offset))
    .length;
}

// ---- typist.py ----

export function choosePerson(people, wpm, rng = new Rng()) {
  if (!wpm) return rng.choice(people);
  const distances = people.map((person) => Math.abs(Math.log(person.wpm / wpm)) / SPEED_MATCH);
  const nearest = Math.min(...distances);
  return rng.weighted(
    people,
    distances.map((distance) => Math.exp(-0.5 * (distance - nearest) ** 2)),
  );
}

/**
 * Keystrokes with which one of `people` could have typed `text`, as { key, down, up }.
 *
 * They also have the index of the recorded keystroke they are based on as `source`, or the
 * recorded typo as `slip` if they correct one. The Python package does not report these.
 */
export function generate(people, text, options = {}) {
  const { wpm = null, typos = 0, variability = 1, rng = new Rng() } = options;
  const person = options.person ?? choosePerson(people, wpm, rng);
  person.prepare();
  const hand = new Hand(person, wpm ? person.wpm / wpm : 1, variability, rng);
  for (const [passage, slip] of withSlips([...text], person, typos, rng)) {
    hand.type(passage);
    if (slip) hand.correct(slip);
  }
  return { person, strokes: hand.finish() };
}

function* withSlips(text, person, typos, rng) {
  let passage = [];
  for (let i = 0; i < text.length; i++) {
    const slips = person.slipsByCharacter.get(text[i]);
    if (typos && slips && rng.random() < typos * person.slipRate) {
      const slip = rng.choice(slips);
      const mistake = mistakeOf(slip, text.slice(i));
      if (mistake) {
        yield [[...passage, ...mistake], slip];
        passage = [];
      }
    }
    passage.push(text[i]);
  }
  yield [passage, null];
}

function mistakeOf(slip, text) {
  const [first, second, ...rest] = text;
  const after = text.slice(1);
  const typed = {
    w: () => [slip.typed, ...after],
    s: () => after,
    x: () => (second === undefined ? [first] : [second, first, ...rest]),
    a: () => [slip.typed, ...text],
  }
    [slip.kind]()
    .slice(0, slip.holds.length);
  const whole = typed.length === slip.holds.length && typed[0] !== first;
  return whole && !typed.includes("\n") ? typed : null;
}

class Hand {
  constructor(person, slowdown, variability, rng) {
    Object.assign(this, { person, slowdown, variability, rng, now: 0, strokes: [] });
  }

  type(passage) {
    if (!passage.length) return;
    const { person } = this;
    const { text, holdEffects, gapEffects } = person;
    const keys = passage.map((character) => (/^\s$/.test(character) ? SPACE : character));
    let i = 0;
    for (const source of stitch(person, keys, this.rng)) {
      const fitted = (time, effects) =>
        time *
        Math.exp(effects.of(keys[i], keys[i + 1]) - effects.of(text[source], text[source + 1]));
      const hold = fitted(person.holds[source], holdEffects);
      const gap = fitted(person.gaps[source], gapEffects);
      this.#press(passage[i++], hold, gap, { source });
    }
    this.#press(passage.at(-1), this.rng.choice(person.holds), 0, {});
  }

  correct(slip) {
    this.now += slip.waits[0] * this.slowdown;
    slip.holds.forEach((hold, i) => this.#press("Backspace", hold, slip.waits[i + 1], { slip }));
  }

  #press(key, hold, gap, origin) {
    hold *= this.slowdown ** HOLD_SHARE * this.#vary(HOLD_NOISE);
    this.strokes.push({ key, down: this.now, up: this.now + hold, ...origin });
    this.now += gap * this.slowdown * this.#vary(GAP_NOISE);
  }

  #vary(scale) {
    return Math.exp(clamp(this.rng.gauss(), -2.5, 2.5) * scale * this.variability);
  }

  finish() {
    const strokes = separateRepeats(this.strokes);
    const typed = [...strokes, ...this.#shifts(strokes)].sort((a, b) => a.down - b.down);
    const start = typed[0]?.down ?? 0;
    return typed.map((stroke) => ({
      ...stroke,
      key: NAMES[stroke.key] ?? stroke.key,
      down: stroke.down - start,
      up: stroke.up - start,
    }));
  }

  #shifts(strokes) {
    const shifts = [];
    let held = false;
    strokes.forEach((stroke, i) => {
      if (!isShifted(stroke)) {
        held = false;
        return;
      }
      const [lead, rest] = this.rng.choice(this.person.shifts);
      let down = stroke.down - Math.max(CLEARANCE, lead * this.slowdown);
      let up = stroke.down + Math.max(SHORTEST_HOLD, rest * this.slowdown ** HOLD_SHARE);
      if (i) down = Math.max(down, justAfter(strokes[i - 1], stroke));
      if (i + 1 < strokes.length && !isShifted(strokes[i + 1]))
        up = Math.min(up, justBefore(strokes[i + 1], stroke));
      if (held && down <= shifts.at(-1).up + CLEARANCE) shifts.at(-1).up = up;
      else shifts.push({ key: "Shift", down, up });
      held = true;
    });
    return shifts;
  }
}

const justAfter = (earlier, later) =>
  earlier.down + Math.min(CLEARANCE, (later.down - earlier.down) / 2);
const justBefore = (later, earlier) =>
  later.down - Math.min(CLEARANCE, (later.down - earlier.down) / 2);

const isShifted = ({ key }) => [...key].length === 1 && needsShift(key);

function separateRepeats(strokes) {
  const separated = [...strokes];
  const latest = new Map();
  strokes.forEach((stroke, i) => {
    const key = baseKey(stroke.key);
    if (latest.has(key)) {
      const earlier = separated[latest.get(key)];
      const up = Math.min(earlier.up, justBefore(stroke, earlier));
      separated[latest.get(key)] = { ...earlier, up };
    }
    latest.set(key, i);
  });
  return separated;
}
