import { decodeLibrary, generate } from "./humankeys.js";
import {
  bandsHtml,
  barHtml,
  escape,
  factsHtml,
  fixedDelay,
  laneOf,
  personSentence,
  rollHtml,
  rulerHtml,
  splicesHtml,
} from "./roll.js";

const $ = (selector) => document.querySelector(selector);
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

const KEEP_IN_VIEW = 0.7; // Where the playhead stays while the roll moves.
const NEW_ATTEMPT = 4; // Seconds without a key after which a visitor starts over.
const LONGEST_ATTEMPT = 90;
const ENOUGH_TO_MEASURE = 15; // Characters.

const endOf = (strokes) => Math.max(0, ...strokes.map(({ down, up }) => up ?? down));

/** One of the two rows of lanes: its bars, and the facts beside it. */
class Strip {
  constructor(strip, info) {
    this.roll = strip.querySelector(".roll");
    this.facts = info.querySelector(".facts");
    this.strokes = [];
  }

  show(strokes, characters) {
    this.strokes = strokes;
    this.roll.innerHTML = rollHtml(strokes);
    this.facts.innerHTML = factsHtml(strokes, characters);
    this.bands = [...this.roll.querySelectorAll(".band")];
    this.bars = [...this.roll.querySelectorAll(".key")];
    // Bars and bands with their times, to uncover them during playback.
    this.parts = [...this.bands, ...this.bars].map((element) => {
      const read = (name) => Number(element.style.getPropertyValue(name));
      return { element, down: read("--down"), hold: read("--hold"), done: true };
    });
  }

  /** Show only what has happened by a time. Keys that are still down keep growing. */
  uncover(now) {
    for (const part of this.parts) {
      const { element, down, hold } = part;
      if (part.done && now >= down + hold) continue;
      element.hidden = now < down;
      const shown = Math.min(hold, Math.max(0, now - down));
      element.style.setProperty("--hold", shown.toFixed(4));
      part.done = now >= down + hold;
    }
  }
}

function setUpDemo() {
  const input = $("#text");
  const ghost = $(".ghost");
  const play = $(".play");
  const speed = $(".speed input");
  const example = $(".samples select");
  const scroller = $(".scroller");
  const track = $(".track");
  const playhead = $(".playhead");
  const status = $(".status");
  const other = $(".strip.other");
  const comparedInfo = $(".compared");
  const match = $(".match");
  const modes = [...document.querySelectorAll(".modes button")];
  const main = new Strip($(".strip.main"), $(".strip-info.ours"));
  const compared = new Strip(other, comparedInfo);

  let people = null;
  let typing = null; // { text, person, strokes } by humankeys.
  let own = null; // What the visitor typed: { strokes, origin, characters }.
  let mode = "fixed";
  let playing = null; // { start, events, end, next, typed, following }
  let frame = 0;
  let idle = 0;

  $(".controls").hidden = false;
  $(".modes").hidden = false;
  $(".sheet > label").textContent += " Write your own here to see how you type it.";
  $(".compared h2").classList.add("hidden");

  const second = () => parseFloat(getComputedStyle(track).getPropertyValue("--second"));
  const lanesWidth = () => parseFloat(getComputedStyle(main.roll).marginLeft);

  // ---- both strips ----

  function layOut() {
    const end = Math.max(endOf(main.strokes), endOf(compared.strokes));
    track.style.setProperty("--seconds", (end + 1).toFixed(2));
    $(".ruler").innerHTML = rulerHtml(end + 1);
  }

  function showCompared() {
    for (const button of modes) button.ariaPressed = String(button.value === mode);
    other.dataset.mode = mode;
    const strokes = mode === "you" ? (own?.strokes ?? []) : [];
    if (mode === "fixed" && typing?.text)
      strokes.push(...fixedDelay(typing.text, typing.strokes));
    compared.show(strokes, mode === "you" ? (own?.characters ?? 0) : [...(typing?.text ?? "")].length);
    $(".hint").hidden = mode !== "you" || strokes.length > 0;
    match.hidden = mode !== "you" || !ownSpeed();
    layOut();
  }

  function renew() {
    const { value: text } = input;
    play.disabled = !people || !text;
    if (!people) return;
    const typos = Number($("[name=typos]:checked").value);
    typing = { text, person: null, strokes: [] };
    if (text) Object.assign(typing, generate(people, text, { wpm: Number(speed.value), typos }));
    main.show(typing.strokes, [...text].length);
    showCompared();
    status.textContent = "";
    if (!text) return;
    $(".who").textContent = personSentence(typing.person, people.length);
    $(".splices ol").innerHTML = splicesHtml(typing);
  }

  // ---- playback ----

  function start() {
    clearTimeout(idle);
    release();
    renew();
    if (!typing.strokes.length) return;
    if (reducedMotion.matches) {
      scroller.scrollLeft = 0;
      announce();
      return;
    }
    playing = {
      start: performance.now(),
      events: typing.strokes.filter(({ key }) => key !== "Shift"),
      end: Math.max(endOf(typing.strokes), mode === "fixed" ? endOf(compared.strokes) : 0) + 0.25,
      next: 0,
      typed: [],
      following: true,
    };
    play.textContent = "Stop";
    playhead.hidden = false;
    input.classList.add("covered");
    scroller.scrollLeft = 0;
    step();
  }

  function step() {
    cancelAnimationFrame(frame);
    const now = (performance.now() - playing.start) / 1000;
    if (now >= playing.end) {
      stop();
      announce();
      return;
    }
    const { events, typed } = playing;
    const before = playing.next;
    for (; events[playing.next]?.down <= now; playing.next++) {
      const { key } = events[playing.next];
      if (key === "Backspace") typed.pop();
      else typed.push({ Enter: "\n", Tab: "\t" }[key] ?? key);
    }
    if (playing.next !== before || !before) drawText(typed);
    main.uncover(now);
    if (mode === "fixed") compared.uncover(now);

    const x = lanesWidth() + now * second();
    playhead.style.translate = `${x}px`;
    if (playing.following) scroller.scrollLeft = x - scroller.clientWidth * KEEP_IN_VIEW;
    frame = requestAnimationFrame(step);
  }

  /** The text so far, with mistakes marked, on top of what is left to type. */
  function drawText(typed) {
    const text = [...typing.text];
    let right = 0;
    while (right < typed.length && typed[right] === text[right]) right++;
    ghost.innerHTML =
      escape(typed.slice(0, right).join("")) +
      `<mark>${escape(typed.slice(right).join(""))}</mark><span class="caret"></span>` +
      `<span class="rest">${escape(text.slice(typed.length).join(""))}</span> `;
  }

  function stop() {
    if (!playing) return;
    cancelAnimationFrame(frame);
    playing = null;
    main.uncover(Infinity);
    compared.uncover(Infinity);
    playhead.hidden = true;
    play.textContent = "Type it again";
    input.classList.remove("covered");
    sizeInput();
  }

  function announce() {
    const seconds = typing.strokes.at(-1).up.toFixed(1);
    const typos = new Set(typing.strokes.map(({ slip }) => slip).filter(Boolean)).size;
    const count = typos ? ` with ${typos} ${typos === 1 ? "typo" : "typos"}` : "";
    status.textContent = `Typed in ${seconds} s${count}. ${personSentence(typing.person, people.length)}`;
  }

  /** The hidden copy of the text gives the box its height. */
  function sizeInput() {
    if (!playing) ghost.textContent = `${input.value} `;
  }

  // ---- the visitor's own typing ----

  let shift = null; // A Shift that is down before the first character.

  function ownSpeed() {
    if (!own || own.characters < ENOUGH_TO_MEASURE) return 0;
    const presses = own.strokes.filter(({ key }) => key !== "Shift");
    const time = presses.at(-1).down - presses[0].down;
    return time > 0 ? (12 * (own.characters - 1)) / time : 0;
  }

  /** Name the key by its place on a US keyboard, so that fingers fit other layouts too. */
  function laneOfEvent({ code, key }) {
    const place =
      code.match(/^(?:Key|Digit)(.)$/)?.[1].toLowerCase() ??
      { Comma: ",", Period: ".", Slash: "/", Semicolon: ";", Quote: "'", Minus: "-", Equal: "=",
        BracketLeft: "[", BracketRight: "]", Backslash: "\\", Backquote: "`" }[code];
    return laneOf(place ?? key);
  }

  function recordDown(event) {
    const { key } = event;
    const recordable = [...key].length === 1 || ["Shift", "Backspace", "Enter"].includes(key);
    if (!recordable || event.isComposing || event.ctrlKey || event.metaKey || event.repeat) return;
    if (event.altKey && !event.getModifierState("AltGraph")) return;
    const time = event.timeStamp / 1000;
    const stroke = { key, code: event.code, lane: laneOfEvent(event), down: time, up: null };
    const last = own?.strokes.at(-1);
    const over = !last || time - own.origin - (last.up ?? last.down) > NEW_ATTEMPT;
    if (over || own.strokes[0].down + time - own.origin > LONGEST_ATTEMPT) {
      // A lone Shift may just be on the way to another control.
      if (key === "Shift") shift = stroke;
      if (key === "Shift" || key === "Backspace") return;
      const held = shift && time - shift.down < 2 ? [shift] : [];
      own = { origin: held[0]?.down ?? time, characters: 0, strokes: held };
      if (held.length) shift.down = 0;
      mode = "you";
      scroller.scrollLeft = 0;
    }
    stroke.down = time - own.origin;
    // Some systems swallow a release, but a key has to come up before it goes down again.
    const stuck = own.strokes.findLast(({ code, up }) => up === null && code === event.code);
    if (stuck) stuck.up = stroke.down;
    own.strokes.push(stroke);
    if (key === "Backspace") own.characters = Math.max(0, own.characters - 1);
    else if (key !== "Shift") own.characters++;
    showOwn(stroke.down);
  }

  function recordUp(event) {
    if (event.key === "Shift") shift = null;
    const stroke = own?.strokes.findLast(({ code, up }) => up === null && code === event.code);
    if (!stroke) return;
    stroke.up = Math.max(stroke.down + 0.001, event.timeStamp / 1000 - own.origin);
    showOwn(stroke.up);
  }

  function showOwn(now) {
    if (mode !== "you") return;
    // Keys that are still down are drawn up to now.
    const strokes = own.strokes.map((stroke) => ({
      ...stroke,
      up: stroke.up ?? Math.max(now, stroke.down + 0.02),
    }));
    for (const button of modes) button.ariaPressed = String(button.value === mode);
    other.dataset.mode = mode;
    compared.strokes = strokes;
    compared.roll.innerHTML = bandsHtml(strokes) + strokes.map(barHtml).join("");
    compared.facts.innerHTML = factsHtml(own.strokes, own.characters);
    $(".hint").hidden = true;
    match.hidden = !ownSpeed();
    layOut();
    scroller.scrollLeft = lanesWidth() + now * second() - scroller.clientWidth * KEEP_IN_VIEW;
  }

  function release() {
    if (!own) return;
    for (const stroke of own.strokes) stroke.up ??= stroke.down + 0.1;
  }

  // ---- controls ----

  play.addEventListener("click", () => (playing ? stop() : start()));
  speed.addEventListener("input", () => {
    $(".speed output").textContent = `${speed.value} wpm`;
    stop();
    renew();
  });
  for (const radio of document.querySelectorAll("[name=typos]"))
    radio.addEventListener("change", () => (stop(), renew()));
  example.addEventListener("change", () => {
    input.value = example.value;
    own = null;
    mode = "fixed";
    stop();
    sizeInput();
    if (people) start();
  });
  for (const button of modes)
    button.addEventListener("click", () => {
      stop();
      mode = button.value;
      showCompared();
      if (mode === "you" && !own) {
        input.focus();
        input.select();
      }
    });
  match.addEventListener("click", () => {
    speed.value = ownSpeed();
    $(".speed output").textContent = `${speed.value} wpm`;
    renew();
  });

  input.addEventListener("focus", stop);
  input.addEventListener("keydown", recordDown);
  input.addEventListener("keyup", recordUp);
  input.addEventListener("blur", release);
  input.addEventListener("input", () => {
    stop();
    sizeInput();
    example.value = [...example.options].some(({ value }) => value === input.value) ? input.value : "";
    play.disabled = !people || !input.value;
    play.textContent = "Type it";
    clearTimeout(idle);
    idle = setTimeout(() => (release(), renew()), 900);
  });
  for (const type of ["wheel", "pointerdown", "keydown"])
    scroller.addEventListener(type, () => playing && (playing.following = false), { passive: true });

  sizeInput();
  fetch("assets/typing.bin")
    .then((response) => {
      if (!response.ok) throw new Error(response.statusText);
      return response.arrayBuffer();
    })
    .then(decodeLibrary)
    .then((decoded) => {
      people = decoded;
      play.disabled = !input.value;
      // Whoever is already typing should not be interrupted.
      if (document.activeElement !== input && scrollY < innerHeight / 2) start();
      else if (input.value) renew();
    })
    .catch(() => {
      status.textContent =
        "The recordings did not load, so the demo cannot run. Reload the page to try again.";
    });
}

/** The narrow layout turns rows into grids, which would hide the table from screen readers. */
function setUpTable() {
  const table = $(".comparison table");
  const roles = { thead: "rowgroup", tbody: "rowgroup", tr: "row", td: "cell" };
  table.role = "table";
  for (const [tag, role] of Object.entries(roles))
    for (const element of table.querySelectorAll(tag)) element.role = role;
  for (const element of table.querySelectorAll("th"))
    element.role = element.scope === "col" ? "columnheader" : "rowheader";
}

function setUpCopy() {
  const button = $(".copy");
  if (!navigator.clipboard) return;
  button.hidden = false;
  button.addEventListener("click", async () => {
    await navigator.clipboard.writeText("pip install humankeys");
    button.textContent = "Copied";
    setTimeout(() => (button.textContent = "Copy"), 2000);
  });
}

setUpCopy();
setUpTable();
setUpDemo();
