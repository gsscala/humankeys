// Run a JavaScript typing generator on a virtual clock. Started by generators.py:
//   node generators_js.mjs typerr
// Every input line is a task with a seed, and is answered with the key events the tool
// sent: [[seconds, 'down' | 'up', key], ...]
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'

const bundles = createRequire(new URL('work/rivals/npm/', import.meta.url))

// ---- virtual clock ----

let now = 0

// The tools await one timer at a time, so waiting only has to advance the clock.
globalThis.setTimeout = (callback, delay = 0, ...args) => {
    now += Math.max(0, Number(delay) || 0)
    queueMicrotask(() => callback(...args))
    return { ref() {}, unref() {} }
}
globalThis.performance.now = () => now
globalThis.Date = class extends Date {
    constructor(...args) {
        super(...(args.length ? args : [now]))
    }
    static now() {
        return now
    }
}

function seedMathRandom(seed) {
    let state = seed >>> 0
    Math.random = () => {
        // mulberry32
        state = (state + 0x6d2b79f5) | 0
        let t = Math.imul(state ^ (state >>> 15), 1 | state)
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296
    }
}

// ---- keyboard of a Puppeteer or Playwright page ----

let events = []
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

const keyboard = {
    async down(key) {
        events.push([now / 1000, 'down', key])
    },
    async up(key) {
        events.push([now / 1000, 'up', key])
    },
    async press(key, { delay = 0 } = {}) {
        await keyboard.down(key)
        if (delay) await sleep(delay)
        await keyboard.up(key)
    },
    async type(text, options) {
        for (const character of text) await keyboard.press(character, options)
    },
    sendCharacter: (text) => keyboard.type(text),
    insertText: (text) => keyboard.type(text),
}

// What Puppeteer types for the key codes that typerr presses.
const CODES = {
    Space: ' ', Backquote: '`', Minus: '-', Equal: '=', BracketLeft: '[',
    BracketRight: ']', Backslash: '\\', Semicolon: ';', Quote: "'", Comma: ',',
    Period: '.', Slash: '/',
}
const keyOfCode = (code) =>
    CODES[code] ?? code.replace(/^(?:Key|Digit)(.)$/, (_, key) => key.toLowerCase())

// ---- tools ----

const TOOLS = {
    // Its speed settings are terms of Fitts's law, so it keeps its own speed.
    typerr() {
        const { Keyboard } = bundles('./typerr.cjs')
        const page = {
            keyboard: {
                ...keyboard,
                down: (code) => keyboard.down(keyOfCode(code)),
                up: (code) => keyboard.up(keyOfCode(code)),
                press: (code) => keyboard.press(keyOfCode(code)),
            },
        }
        return (task) => new Keyboard(page, { typoProbability: 0 }).type(task.text)
    },

    // It has ranges for the pauses after each kind of key but no speed.
    'puppeteer-humanize'() {
        const { typeInto } = bundles('./puppeteer-humanize.cjs')
        const element = {
            hover: async () => {},
            click: ({ delay }) => sleep(delay),
            type: keyboard.type,
            press: keyboard.press,
        }
        return (task) => typeInto(element, task.text, { mistakes: { chance: 0 } })
    },

    'definitely-not-a-robot'() {
        const { createHuman } = bundles('./definitely-not-a-robot.cjs')
        const driver = {
            name: 'recorder',
            keyDown: keyboard.down,
            keyUp: keyboard.up,
            insertText: keyboard.insertText,
            viewport: async () => ({ width: 1280, height: 720 }),
            scrollOffset: async () => ({ x: 0, y: 0, maxX: 0, maxY: 0 }),
            locate: () => null,
        }
        return ({ text, wpm, seed }) =>
            createHuman({}, { driver, seed, typing: { wpm } }).type(text)
    },

    // As its Playwright package does: wait, then press, with the default personality.
    // "speed" multiplies the delays, so it is the typical delay asked for over its own.
    humanjs() {
        const { createRng, planTypeKeystrokes, resolvePersonality } =
            bundles('./humanjs.cjs')
        const { typing } = resolvePersonality('careful')
        const profile = { ...typing, typoProbability: 0 }
        return async ({ text, wpm, seed }) => {
            const options = { personalitySpeed: 12000 / wpm / typing.baseDelayMs }
            const plan = planTypeKeystrokes(text, profile, createRng(seed), options)
            for (const { key, delayBeforeMs } of plan) {
                await sleep(delayBeforeMs)
                await keyboard.press(key)
            }
        }
    },

    hero() {
        const { default: Emulator } = bundles('./hero.cjs')
        // What Hero's Interactor does with a typing step.
        const run = async (step) => {
            for (const { string } of step.keyboardCommands) {
                for (const character of string) {
                    await keyboard.press(character, { delay: step.keyboardKeyupDelay })
                    if (step.keyboardDelayBetween) await sleep(step.keyboardDelayBetween)
                }
            }
        }
        return ({ text, wpm }) => {
            Emulator.wordsPerMinuteRange = [wpm, wpm]
            const step = { command: 'type', keyboardCommands: [{ string: text }] }
            return new Emulator().playInteractions([[step]], run, {})
        }
    },
}

// ---- main ----

const type = TOOLS[process.argv[2]]()
for await (const line of createInterface({ input: process.stdin })) {
    const task = JSON.parse(line)
    seedMathRandom(task.seed)
    now = 0
    events = []
    await type(task)
    process.stdout.write(`${JSON.stringify(events)}\n`)
}
