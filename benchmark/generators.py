"""Adapters that run each typing generator on the same tasks.

``GENERATORS[name](dataset)`` returns a function from a task to a list of
``[key, down, up]`` rows. Libraries are imported from ``work/rivals`` on first use.

Every tool runs its own code on a virtual clock and a recording keyboard, with its default
settings except that

* it is told the speed of the task, if it has a setting for that. A setting in
  milliseconds per key gets ``12000 / wpm``;
* typos are switched off where there is an option for it, because the recorded people made
  none. ``HumanTyping``, ``humantype``, ``human-keyboard`` and ``pydoll`` have none that
  goes to zero and keep theirs;
* tools that model different people keep one person per user.

Tools that press and release a key in one call get an ``up`` equal to ``down``, as a page
would see it.
"""

from __future__ import annotations

import asyncio
import json
import random
import subprocess
import sys
import time
import types
from collections import defaultdict
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import numpy as np
from work import HERE, RIVALS, WORK

GENERATORS = {}


def generator(name: str):
    def register(load):
        GENERATORS[name] = load
        return load

    return register


# ---- recording keyboard ----

_UNSHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./", strict=True))
_SHIFTED = {plain: shifted for shifted, plain in _UNSHIFTED.items()}
_NAMES = {
    "backspace": "Backspace",
    "enter": "Enter",
    "shift": "Shift",
    "shiftleft": "Shift",
    "space": " ",
    "tab": "Tab",
}


def _physical(key: str) -> str:
    """The key that types ``key``, whether or not Shift is down."""
    return _UNSHIFTED.get(key, key.lower())


class Keyboard:
    """Records key events on a virtual clock and pairs them into keystrokes."""

    def __init__(self) -> None:
        self.now = 0.0
        self.rows: list[list] = []

    def install_clock(self) -> None:
        """Replace every way of sleeping and reading the time in this process."""
        time.sleep = self.sleep
        asyncio.sleep = self._sleep_async
        time.time = time.monotonic = time.perf_counter = lambda: self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(0.0, float(seconds))

    async def _sleep_async(self, seconds: float, result=None):
        self.sleep(seconds)
        return result

    def _is_down(self, key: str) -> bool:
        return any(row[0] == key and row[2] is None for row in self.rows)

    def down(self, key: str) -> None:
        if len(key) > 1:
            key = _NAMES[key.lower()]
        elif self._is_down("Shift"):
            key = _SHIFTED.get(key, key.upper())
        self.rows.append([key, self.now, None])

    def up(self, key: str) -> None:
        if len(key) > 1:
            key = _NAMES[key.lower()]
        for row in self.rows:
            if row[2] is None and _physical(row[0]) == _physical(key):
                row[2] = self.now
                return
        raise ValueError(f"{key!r} was released without being pressed")

    def tap(self, key: str) -> None:
        self.down(key)
        self.up(key)

    def play(self, events: Iterable[tuple[float, bool, str]]) -> None:
        """Send ``(time, is_press, key)`` events."""
        for self.now, is_press, key in events:
            (self.down if is_press else self.up)(key)

    def record(self, action: Callable[[], object]) -> list[list]:
        """Run ``action`` and return the keys it pressed."""
        self.now = 0.0
        self.rows = []
        action()
        return _from_first_press(self.rows)


def _from_first_press(rows: Iterable) -> list[list]:
    rows = sorted(rows, key=lambda row: row[1])
    start = rows[0][1]
    return [[key, float(down - start), float(up - start)] for key, down, up in rows]


# ---- helpers ----


def _package_without_init(name: str, folder: Path) -> None:
    """Register a package so that its modules load without running ``__init__.py``."""
    package = types.ModuleType(name)
    package.__path__ = [str(folder)]
    sys.modules[name] = package


def _fake_module(name: str, **attributes) -> None:
    module = types.ModuleType(name)
    vars(module).update(attributes)
    sys.modules[name] = module


def _run(coroutine) -> None:
    """Finish a coroutine that never really waits, since sleeping is virtual."""
    try:
        coroutine.send(None)
    except StopIteration:
        return
    raise RuntimeError("the generator waited for something other than the clock")


def _seed() -> int:
    return random.getrandbits(32)


@contextmanager
def _seeded(seed: int):
    """Draw from the global generators as if they had just been seeded."""
    states = random.getstate(), np.random.get_state()
    random.seed(seed)
    np.random.seed(seed)
    try:
        yield
    finally:
        random.setstate(states[0])
        np.random.set_state(states[1])


class _Process:
    """A program that answers every line written to it with another."""

    def __init__(self, *command: str | Path) -> None:
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )

    def ask(self, line: str) -> str:
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()
        answer = self.process.stdout.readline()
        if not answer:
            raise RuntimeError(f"{self.process.args} stopped")
        return answer


@generator("humankeys")
def _humankeys(_dataset):
    sys.path.insert(0, str(HERE.parent / "src"))
    import humankeys

    rng = random.Random(1)
    return lambda task: humankeys.generate(task["text"], wpm=task["wpm"], rng=rng)


# ---- tools that press keys ----


@generator("HumanTyping")
def _humantyping(_dataset):
    # Lax3n/HumanTyping. It always makes typos and corrects them, and draws a speed around
    # the requested one for every text.
    sys.path.insert(0, str(RIVALS / "HumanTyping"))
    from humantyping import HumanTyper

    keyboard = Keyboard()
    keyboard.install_clock()

    class Element:
        async def press(self, key):
            keyboard.tap(key)

    def generate(task):
        typer = HumanTyper(wpm=task["wpm"])
        return keyboard.record(lambda: _run(typer.type(Element(), task["text"])))

    return generate


@generator("human-keyboard")
def _human_keyboard(_dataset):
    # luishacm/human-keyboard. It raises an error rate of zero to 1%. The traits it draws
    # when created are the person's.
    keyboard = Keyboard()
    keyboard.install_clock()

    def send(hotkey):
        keys = hotkey.split("+", 1) if len(hotkey) > 1 else [hotkey]
        for key in keys:
            keyboard.down(key)
        for key in reversed(keys):
            keyboard.up(key)

    _fake_module("keyboard", write=keyboard.tap, send=send, press_and_release=send)
    sys.path.insert(0, str(RIVALS / "human-keyboard"))
    from human_keyboard.human_keyboard import HumanKeyboard

    def generate(task):
        def action():
            with _seeded(task["user"]):
                typist = HumanKeyboard(wpm=task["wpm"], error_rate=0)
            typist.type_text(task["text"])

        return keyboard.record(action)

    return generate


@generator("cloakbrowser-human")
def _cloakbrowser_human(_dataset):
    # evelaa123/cloakbrowser-human. Its delay runs from a release to the next press, so the
    # hold comes off it. Its spread is scaled along, to keep the default variability.
    # Symbols on shifted keys are inserted, with a press and release event at once.
    folder = RIVALS / "cloakbrowser-human/python/cloakbrowser_human"
    _package_without_init("cloakbrowser_human", folder)
    from cloakbrowser_human.config import resolve_config
    from cloakbrowser_human.keyboard import human_type

    keyboard = Keyboard()
    keyboard.install_clock()

    class Raw:
        down = staticmethod(keyboard.down)
        up = staticmethod(keyboard.up)
        insert_text = staticmethod(lambda text: None)

    class Page:
        evaluate = staticmethod(lambda script, key: keyboard.tap(key))

    default = resolve_config("default")
    hold = sum(default.key_hold) / 2

    def generate(task):
        delay = max(1.0, 12000 / task["wpm"] - hold)
        spread = default.typing_delay_spread * delay / default.typing_delay
        config = replace(default, typing_delay=delay, typing_delay_spread=spread)
        return keyboard.record(lambda: human_type(Page, Raw, task["text"], config))

    return generate


@generator("CloakBrowser")
def _cloakbrowser(_dataset):
    # CloakHQ/CloakBrowser with humanize=True. The delay is the median time between
    # presses. Its spread is scaled along, to keep the default variability.
    class Error(Exception):
        pass

    for name in ("playwright", "playwright._impl"):
        _fake_module(name, __path__=[])
    _fake_module("playwright._impl._errors", Error=Error, TimeoutError=Error)
    _fake_module("playwright._impl._js_handle", JSHandle=object)
    _package_without_init("cloakbrowser", RIVALS / "CloakBrowser/cloakbrowser")
    _package_without_init(
        "cloakbrowser.human", RIVALS / "CloakBrowser/cloakbrowser/human"
    )
    from cloakbrowser.human.config import resolve_config
    from cloakbrowser.human.engine import CursorState, Human

    keyboard = Keyboard()
    keyboard.install_clock()

    class PageKeyboard:
        async def down(self, key):
            keyboard.down(key)

        async def up(self, key):
            keyboard.up(key)

        async def insert_text(self, text):
            keyboard.tap(text)

    class Session:
        async def send(self, _method, event):
            press = event["type"] == "keyDown"
            (keyboard.down if press else keyboard.up)(event["key"])

    class Worlds:
        """The page has nothing to read, which also keeps mistypes off."""

        async def session(self):
            return Session()

        async def call(self, *_):
            raise Error("no page")

    page = types.SimpleNamespace(
        keyboard=PageKeyboard(), mouse=None, main_frame=None, on=lambda *_: None
    )
    default = resolve_config("default")

    def generate(task):
        delay = 12000 / task["wpm"]
        spread = default.typing_delay_spread * delay / default.typing_delay
        config = replace(
            default, typing_delay=delay, typing_delay_spread=spread, mistype_chance=0
        )
        human = Human(page, config, CursorState())
        human.worlds = Worlds()
        return keyboard.record(lambda: _run(human.keyboard_type(task["text"])))

    return generate


@generator("human-input-0.1")
def _human_input_first(_dataset):
    # Purgso/human-input 0.1.0. Its speed is a factor, so it gets the requested speed over
    # that of its default interval, a log-normal with a mean of 280 ms.
    keyboard = Keyboard()
    keyboard.install_clock()
    fake = types.ModuleType("keyboard")
    fake.__getattr__ = lambda name: None  # It re-exports the whole module.
    fake.press, fake.release = keyboard.down, keyboard.up
    sys.modules["keyboard"] = fake
    sys.path.insert(0, str(RIVALS / "human-input-0.1/src"))
    from human_input import keyboard as human_keyboard
    from human_input import settings

    options = settings.settings
    mean = np.exp(options.default_float_mu + options.default_float_sigma**2 / 2)

    def generate(task):
        human_keyboard._rng.seed(_seed())
        settings.speed = replace(
            settings.NORMAL, keyboard_scaling=float(mean * task["wpm"] / 12000)
        )
        return keyboard.record(lambda: human_keyboard.write(task["text"]))

    return generate


@generator("human-input-0.2")
def _human_input_second(_dataset):
    # gsscala/human-input 0.2.0. A persona has a tempo and a key hold; the tempo is left
    # average because the requested speed is already the person's.
    sys.path[:0] = [
        str(RIVALS / "human-input-0.2/src"),
        str(RIVALS / "typingnorm/src"),
    ]
    from human_input import keystrokes, settings

    keyboard = Keyboard()

    def play(text):
        for timestamp, action, key in keystrokes.typing_events(text):
            keyboard.now = timestamp
            {"press": keyboard.down, "release": keyboard.up, "text": keyboard.tap}[
                action
            ](key)

    def generate(task):
        persona = settings.Persona.sample(random.Random(task["user"]))
        settings.persona = replace(persona, typing_tempo=0.0)
        settings.settings.typing_wpm = task["wpm"]
        return keyboard.record(lambda: play(task["text"]))

    return generate


@generator("nothingtoseehere")
def _nothingtoseehere(_dataset):
    # Super-44/nothingtoseehere. Its interval runs from a release to the next press, so
    # the hold comes off it. Its spread is scaled along.
    keyboard = Keyboard()
    keyboard.install_clock()
    _fake_module(
        "pyautogui",
        keyDown=keyboard.down,
        keyUp=keyboard.up,
        position=lambda: (0, 0),
        size=lambda: (1920, 1080),
    )
    sys.path.insert(0, str(RIVALS / "nothingtoseehere"))
    from nothingtoseehere.neuromotor_input import (
        KeyboardTimingParams,
        NeuromotorKeyboard,
    )

    default = KeyboardTimingParams()

    def generate(task):
        interval = max(0.001, 12 / task["wpm"] - default.hold_duration_mu)
        spread = default.base_interval_sigma * interval / default.base_interval_mu
        typist = NeuromotorKeyboard(
            replace(default, base_interval_mu=interval, base_interval_sigma=spread)
        )
        return keyboard.record(
            lambda: _run(typist.type_text(task["text"], with_typos=False))
        )

    return generate


@generator("bumblebee")
def _bumblebee(_dataset):
    # arpan404/bumblebee. It fails on a text that starts with a space unless it has typed
    # something before, so there it is told that a letter came first.
    keyboard = Keyboard()

    class Key(type):
        def __getattr__(cls, name):
            return name

    class Controller:
        press = staticmethod(keyboard.down)
        release = staticmethod(keyboard.up)

    _fake_module("pynput", __path__=[])
    _fake_module("pynput.keyboard", Controller=Controller, Key=Key("Key", (), {}))
    _package_without_init("bumblebee", RIVALS / "bumblebee/src/bumblebee")
    from bumblebee.keyboard import Keyboard as Typist

    def generate(task):
        typist = Typist(
            controller=Controller(), rng=random.Random(_seed()), sleep=keyboard.sleep
        )
        if task["text"].startswith(" "):
            typist._last_typed_char = "e"
        return keyboard.record(
            lambda: typist.type(task["text"], wpm=task["wpm"], typo_rate=0)
        )

    return generate


@generator("pydoll")
def _pydoll(_dataset):
    # autoscrape-labs/pydoll with humanize=True. It has no speed setting, and its typo rate
    # of 2% is a constant.
    _package_without_init("pydoll", RIVALS / "pydoll/pydoll")
    from pydoll.interactions.keyboard import Keyboard as Typist

    keyboard = Keyboard()
    keyboard.install_clock()

    class Tab:
        async def _execute_command(self, command):
            event = command["params"]
            press = str(getattr(event["type"], "value", event["type"])) != "keyUp"
            (keyboard.down if press else keyboard.up)(event["key"])

    def generate(task):
        typist = Typist(Tab())
        return keyboard.record(
            lambda: _run(typist.type_text(task["text"], humanize=True))
        )

    return generate


@generator("emunium")
def _emunium(_dataset):
    # DedInc/emunium takes whole characters per minute, from 60 to 900.
    _package_without_init("emunium", RIVALS / "emunium/emunium")
    from emunium._element_interactor import ElementInteractor

    keyboard = Keyboard()

    class Backend:
        write = press = staticmethod(lambda key, _pause: keyboard.tap(key))

    def generate(task):
        typist = ElementInteractor(
            backend=Backend(),
            platform="linux",
            keyboard=None,
            sleep=keyboard.sleep,
            clock=lambda: keyboard.now,
            rng=random.Random(_seed()),
        )
        speed = min(900, max(60, round(task["wpm"] * 5)))
        return keyboard.record(
            lambda: typist.type_text(task["text"], characters_per_minute=speed)
        )

    return generate


# ---- tools that plan keystrokes ----


@generator("humantype")
def _humantype(_dataset):
    # namaygupta/humantype. It takes the duration of the whole run, with the preparation
    # before the first key and the hold of the last; both are added as planned for the
    # same seed without a deadline. It rejects durations its movements do not fit in, and
    # gets the shortest it accepts then, to within 3%. Typos are part of its model. Its
    # person is drawn from the seed that also draws the typing, so each text gets its own.
    sys.path.insert(0, str(RIVALS / "humantype"))
    from humantype import simulate

    def generate(task):
        text, seed = task["text"], _seed()
        free = simulate(text, seed=seed)
        events = free["events"]
        presses = [event["down_us"] for event in events]
        around = free["duration_us"] - (max(presses) - min(presses))
        duration = around / 1e6 + 12 * len(text) / task["wpm"]
        while True:
            try:
                events = simulate(text, duration=duration, seed=seed)["events"]
                break
            except ValueError:
                duration *= 1.03
        return _from_first_press(
            (event["text"] or "Backspace", event["down_us"] / 1e6, event["up_us"] / 1e6)
            for event in events
        )

    return generate


@generator("humaninput")
def _humaninput(_dataset):
    # towa0/humaninput with the profile of its quick start. wpm_target only labels a
    # profile; the interval sets the speed, so both are scaled from their 75 WPM.
    sys.path.insert(0, str(RIVALS / "humaninput"))
    from humaninput import Typist, profiles

    default = profiles.load("touch_typist")

    def generate(task):
        interval = replace(
            default.interval,
            mu_ms=default.interval.mu_ms * default.wpm_target / task["wpm"],
        )
        profile = replace(default, wpm_target=task["wpm"], interval=interval)
        stream = Typist(profile, seed=_seed()).type(task["text"], errors=False)
        keyboard = Keyboard()
        events = [
            (event.t_ms / 1000, "down" in str(event.action).lower(), event.key)
            for event in stream.events
        ]
        return keyboard.record(lambda: keyboard.play(events))

    return generate


@generator("clack")
def _clack(_dataset):
    # ThisWasAryan/clack, compiled by fetch_rivals.py. It writes bytes to a terminal, so
    # there are no releases.
    engine = _Process(RIVALS / "clack/target/release/examples/benchmark")

    def generate(task):
        answer = engine.ask(f"{task['wpm']} {_seed()} {task['text']}")
        now, rows = 0, []
        for pair in answer.split():
            delay, byte = map(int, pair.split(","))
            now += delay
            rows.append((chr(byte), now / 1000, now / 1000))
        return _from_first_press(rows)

    return generate


@generator("human-kinematics")
def _human_kinematics(_dataset):
    # konradschrein-star/human-kinematics with one persona per user. Its speed is a
    # multiple of the persona's, at most 3, which it keeps within human limits.
    sys.path.insert(0, str(RIVALS / "human-kinematics/src"))
    from human_kinematics.keystroke import _SKILL_SPEEDUP, type_plan
    from human_kinematics.persona import apply_typing_speed, persona_params

    def generate(task):
        persona = persona_params(f"user-{task['user']}")
        interval = persona.iki_base * (1 - _SKILL_SPEEDUP * persona.skill)
        persona = apply_typing_speed(persona, min(3.0, interval * task["wpm"] / 12000))
        plan = type_plan(
            task["text"], params=replace(persona, error_rate=0.0), seed=_seed()
        )
        return _from_first_press((key.char, key.down_t, key.up_t) for key in plan)

    return generate


@generator("typingnorm")
def _typingnorm(_dataset):
    # gba3124/typingnorm 0.2.0, whose dual_capital_rate is a kind of typo. It drops spaces
    # at the ends of a text, so excerpts that have them get a letter there, which is left
    # out of the recording.
    sys.path.insert(0, str(RIVALS / "typingnorm/src"))
    from typingnorm import simulate

    names = {
        simulate.Key.shift: "Shift",
        simulate.Key.space: " ",
        simulate.Key.enter: "Enter",
        simulate.Key.backspace: "Backspace",
    }

    def generate(task):
        clock = simulate.Clock(real=False)
        recorder = simulate.RecordKeyboard(clock)
        typist = simulate.HumanTypist(
            recorder,
            simulate.NullMouse(),
            clock,
            target_wpm=task["wpm"],
            error_rate=0.0,
            dual_capital_rate=0.0,
        )
        text = task["text"]
        before, after = text.startswith(" "), text.endswith(" ")
        typist.type_text("a" * before + text + "a" * after)
        keyboard = Keyboard()
        events = [
            (at, kind == "D", names.get(key, key)) for at, kind, key in recorder.events
        ]
        rows = keyboard.record(lambda: keyboard.play(events))
        return _from_first_press(rows[before : len(rows) - after])

    return generate


@generator("myuri")
def _myuri(_dataset):
    # JWriter20/Myuri, which also types for Camoufox. The person's own speed factor is left
    # out because the requested speed is already theirs.
    _fake_module("cursory", generate_trajectory=None)  # Only for its mouse.
    sys.path.insert(0, str(RIVALS / "myuri/python/src"))
    from myuri import make_rng, plan_type, profile_from_seed

    def generate(task):
        person = profile_from_seed(task["user"])
        steps = plan_type(
            task["text"],
            make_rng(_seed()),
            wpm=task["wpm"],
            mistake_multiplier=0,
            pauses=person.typing.pauses,
        )
        keyboard = Keyboard()
        return keyboard.record(
            lambda: keyboard.play(
                (at / 1000, kind == "down", key) for at, kind, key in steps
            )
        )

    return generate


# ---- JavaScript tools, see generators_js.mjs ----


def _javascript(name: str):
    def load(_dataset):
        node = _Process("node", HERE / "generators_js.mjs", name)

        def generate(task):
            events = json.loads(node.ask(json.dumps({**task, "seed": _seed()})))
            keyboard = Keyboard()
            return keyboard.record(
                lambda: keyboard.play(
                    (at, kind == "down", key) for at, kind, key in events
                )
            )

        return generate

    generator(name)(load)


for _name in (
    "typerr",
    "puppeteer-humanize",
    "definitely-not-a-robot",
    "humanjs",
    "hero",
):
    _javascript(_name)


# ---- Python port of lsia/ksdsld ----


class _FiniteContexts:
    """Values of one feature after every context of up to seven previous keys.

    A port of the parts of ksdsld (C#) behind its HISTOGRAM and NSHISTOGRAM methods. The
    context starts anew, with a start symbol, after every interval of over 1.5 s.
    """

    LONGEST_CONTEXT = 7
    FEWEST_OBSERVATIONS = 10

    def __init__(self) -> None:
        self.values = defaultdict(list)

    def _contexts(self, keys: str, breaks: set[int]):
        context = (None,)
        for position, key in enumerate(keys):
            if position in breaks:
                context = (None,)
            longest = min(self.LONGEST_CONTEXT, len(context))
            yield [(key, context[len(context) - n :]) for n in range(longest + 1)]
            context = (*context[-self.LONGEST_CONTEXT :], key)

    def add(self, keys: str, breaks: set[int], values: list[int | None]) -> None:
        for contexts, value in zip(self._contexts(keys, breaks), values, strict=True):
            if value is not None:
                for context in contexts:
                    self.values[context].append(value)

    def find(self, keys: str, breaks: set[int] = frozenset()) -> list[list | None]:
        """For each key, the values after its longest context that has enough of them."""
        return [
            next(
                (
                    self.values[context]
                    for context in reversed(contexts)
                    if len(self.values.get(context, ())) >= self.FEWEST_OBSERVATIONS
                ),
                None,
            )
            for contexts in self._contexts(keys, breaks)
        ]


def _ksdsld(dataset: str, non_stationary: bool):
    """Synthesize holds and press-to-press intervals like people other than the user.

    The original keys are key codes, with Shift among them. The recordings have no Shift,
    so here a capital is the same key as its lower-case letter, timed as in the training
    data. It has no speed setting and one general population.
    """
    longest = 1500

    def clean(milliseconds: float) -> int:
        return int(milliseconds) if 0 <= milliseconds <= longest else longest

    sessions = []
    for recording in json.loads((WORK / dataset / "profile.json").read_text()):
        keys = "".join(_physical(row[0]) for row in recording if len(row[0]) == 1)
        rows = [row for row in recording if len(row[0]) == 1]
        presses = [round(down * 1000) for _, down, _ in rows]
        gaps = [b - a for a, b in pairwise(presses)]
        breaks = {n for n, gap in enumerate(gaps, 1) if gap > longest}
        intervals = [None] + [
            None if n in breaks else clean(gap) for n, gap in enumerate(gaps, 1)
        ]
        holds = [clean((up - down) * 1000) for _, down, up in rows]
        sessions.append((keys, breaks, {"hold": holds, "interval": intervals}))

    models, offsets = {}, {}
    for feature in ("hold", "interval"):
        model = models[feature] = _FiniteContexts()
        for keys, breaks, features in sessions:
            model.add(keys, breaks, features[feature])
        means = {name: sum(v) / len(v) for name, v in model.values.items()}
        by_values = {id(v): means[name] for name, v in model.values.items()}
        differences = []
        for keys, breaks, features in sessions if non_stationary else ():
            found = [v for v in model.find(keys, breaks) if v is not None]
            own = [
                value
                for key, value in zip(keys, features[feature], strict=True)
                if key.isalnum() and value is not None
            ]
            if found and own:
                expected = sum(by_values[id(v)] for v in found) / len(found)
                differences.append(expected - sum(own) / len(own))
        if non_stationary:
            offsets[feature] = np.mean(differences), np.std(differences)
        for values in model.values.values():
            values.sort()

    def synthesize(feature: str, keys: str) -> list[int]:
        offset = random.gauss(*offsets[feature]) if non_stationary else 0.0
        result = []
        for values in models[feature].find(keys):
            if values is None:
                value = int(1000 * random.random())
            else:
                # A point between a random observation and the one below it.
                index = random.randrange(len(values))
                low = values[index - 1] if index else 0
                value = int(low + (values[index] - low) * random.random() + offset)
            result.append(min(longest, max(0, value)))
        return result

    def generate(task):
        keys = "".join(map(_physical, task["text"]))
        holds = synthesize("hold", keys)
        presses = np.cumsum([0, *synthesize("interval", keys)[1:]])
        return _from_first_press(
            (key, down / 1000, (down + hold) / 1000)
            for key, down, hold in zip(task["text"], presses, holds, strict=True)
        )

    return generate


@generator("ksdsld-histogram")
def _ksdsld_histogram(dataset):
    return _ksdsld(dataset, non_stationary=False)


@generator("ksdsld-nshistogram")
def _ksdsld_nshistogram(dataset):
    return _ksdsld(dataset, non_stationary=True)
