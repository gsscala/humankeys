"""Turn text into timed keystrokes."""

from __future__ import annotations

import random
from collections.abc import Iterator
from math import exp, log
from typing import Literal, NamedTuple

from .keyboard import SPACE, base_key, needs_shift
from .library import Person, Slip, load_library
from .stitching import stitch

_SPEED_MATCH = 0.12  # How close somebody's speed has to be, in log units.
_HOLD_SHARE = 0.35  # How much holds follow a change of speed, on a log scale.

# Log standard deviations of the variation added to the recordings.
_GAP_NOISE = 0.05
_HOLD_NOISE = 0.04

_SHORTEST_HOLD = 0.01
_CLEARANCE = 0.005  # Between two events that must not change places.

_NAMES = {"\n": "Enter", "\t": "Tab"}

_shared_rng = random.Random()


class Keystroke(NamedTuple):
    """One press of a key. Times are in seconds from the first press.

    ``key`` is the character produced, or "Shift", "Backspace", "Enter", or "Tab".
    """

    key: str
    down: float
    up: float


class Event(NamedTuple):
    time: float
    action: Literal["down", "up"]
    key: str


class Typing(list[Keystroke]):
    """Keystrokes in the order they are pressed."""

    @property
    def duration(self) -> float:
        """Time until the last key is released."""
        return max((stroke.up for stroke in self), default=0.0)

    def events(self) -> list[Event]:
        """Every press and release in order."""
        events = [Event(stroke.down, "down", stroke.key) for stroke in self]
        events += [Event(stroke.up, "up", stroke.key) for stroke in self]
        return sorted(events, key=lambda event: event.time)


def choose_person(
    wpm: float | None = None, *, rng: random.Random | None = None
) -> Person:
    """Pick one of the people recorded, at random or among those of a certain speed."""
    rng = rng or _shared_rng
    people = load_library()
    if wpm is None:
        return rng.choice(people)
    _check_speed(wpm)
    distances = [abs(log(person.wpm / wpm)) / _SPEED_MATCH for person in people]
    nearest = min(distances)
    weights = [exp(-0.5 * (distance - nearest) ** 2) for distance in distances]
    return rng.choices(people, weights)[0]


def generate(
    text: str,
    *,
    wpm: float | None = None,
    person: Person | None = None,
    typos: float = 0.0,
    variability: float = 1.0,
    rng: random.Random | None = None,
) -> Typing:
    """Generate keystrokes with which a person could have typed ``text``.

    Args:
        text: What to type. Characters that are not on a US keyboard are timed like
            other rare ones and passed through.
        wpm: Speed in words per minute, counting five characters as a word. Defaults to
            the person's own.
        person: Who types, from ``choose_person``. Pass the same one for a whole session.
            By default somebody who types at about ``wpm`` is picked each time.
        typos: How often typos are made and corrected, relative to the person's own
            habit. The text comes out right either way.
        variability: How far keystrokes stray from the recordings they are based on.
        rng: Source of randomness. Pass a seeded one for repeatable results.
    """
    if typos < 0:
        raise ValueError("Typos must not be negative.")
    rng = rng or _shared_rng
    person = person or choose_person(wpm, rng=rng)
    if wpm is not None:
        _check_speed(wpm)
    slowdown = person.wpm / wpm if wpm else 1.0
    hand = _Hand(person, slowdown, variability, rng)
    for passage, slip in _with_slips(text, person, typos, rng):
        hand.type(passage)
        if slip:
            hand.correct(slip)
    return hand.finish()


def _check_speed(wpm: float) -> None:
    if wpm <= 0:
        raise ValueError("Speed must be positive.")


def _with_slips(
    text: str, person: Person, typos: float, rng: random.Random
) -> Iterator[tuple[str, Slip | None]]:
    """Split a text where typos are corrected, with the mistakes included."""
    passage = ""
    index = 0
    while index < len(text):
        slips = person.slips_by_character.get(text[index])
        if typos and slips and rng.random() < typos * person.slip_rate:
            slip = rng.choice(slips)
            mistake = _mistake(slip, text[index:])
            if mistake:
                yield passage + mistake, slip
                passage = ""
        passage += text[index]
        index += 1
    yield passage, None


def _mistake(slip: Slip, text: str) -> str | None:
    """What gets typed instead of the beginning of ``text`` before it is deleted."""
    variants = {
        "w": slip.typed + text[1:],
        "s": text[1:],
        "x": text[1::-1] + text[2:],
        "a": slip.typed + text,
    }
    count = len(slip.holds)
    typed = variants[slip.kind][:count]
    whole = len(typed) == count and typed[0] != text[0]
    return typed if whole and "\n" not in typed else None


class _Hand:
    """Types passages one after another in the manner of one person."""

    def __init__(
        self, person: Person, slowdown: float, variability: float, rng: random.Random
    ) -> None:
        self._person = person
        self._slowdown = slowdown
        self._variability = variability
        self._rng = rng
        self._now = 0.0
        self._strokes: list[Keystroke] = []

    def type(self, passage: str) -> None:
        if not passage:
            return
        person = self._person
        keys = "".join(SPACE if c.isspace() else c for c in passage)
        for index, source in enumerate(stitch(person, keys, self._rng)):
            pair, recorded = keys[index : index + 2], person.text[source : source + 2]
            effects = person.hold_effects
            hold = person.holds[source] * exp(effects.of(pair) - effects.of(recorded))
            effects = person.gap_effects
            gap = person.gaps[source] * exp(effects.of(pair) - effects.of(recorded))
            self._press(passage[index], hold, gap)
        self._press(passage[-1], self._rng.choice(person.holds), 0.0)

    def correct(self, slip: Slip) -> None:
        first, *rest = slip.waits
        self._now += first * self._slowdown
        for hold, wait in zip(slip.holds, rest, strict=True):
            self._press("Backspace", hold, wait)

    def _press(self, key: str, hold: float, gap: float) -> None:
        hold *= self._slowdown**_HOLD_SHARE * self._vary(_HOLD_NOISE)
        self._strokes.append(Keystroke(key, self._now, self._now + hold))
        self._now += gap * self._slowdown * self._vary(_GAP_NOISE)

    def _vary(self, scale: float) -> float:
        deviation = max(-2.5, min(2.5, self._rng.gauss(0.0, 1.0)))
        return exp(deviation * scale * self._variability)

    def finish(self) -> Typing:
        strokes = _separate_repeats(self._strokes)
        typed = [
            stroke._replace(key=_NAMES.get(stroke.key, stroke.key))
            for stroke in strokes + self._shifts(strokes)
        ]
        typed.sort(key=lambda stroke: stroke.down)
        start = typed[0].down if typed else 0.0
        return Typing(
            Keystroke(key, down - start, up - start) for key, down, up in typed
        )

    def _shifts(self, strokes: list[Keystroke]) -> list[Keystroke]:
        """Press Shift around characters that need it, and around no others."""
        shifts: list[Keystroke] = []
        held = False  # Whether Shift may still be down from the previous character.
        for index, stroke in enumerate(strokes):
            if not _is_shifted(stroke):
                held = False
                continue
            lead, rest = self._rng.choice(self._person.shifts)
            down = stroke.down - max(_CLEARANCE, lead * self._slowdown)
            up = stroke.down + max(_SHORTEST_HOLD, rest * self._slowdown**_HOLD_SHARE)
            if index:
                down = max(down, _just_after(strokes[index - 1], stroke))
            if index + 1 < len(strokes) and not _is_shifted(strokes[index + 1]):
                up = min(up, _just_before(strokes[index + 1], stroke))
            if held and down <= shifts[-1].up + _CLEARANCE:
                shifts[-1] = shifts[-1]._replace(up=up)
            else:
                shifts.append(Keystroke("Shift", down, up))
            held = True
        return shifts


def _just_after(earlier: Keystroke, later: Keystroke) -> float:
    return earlier.down + min(_CLEARANCE, (later.down - earlier.down) / 2)


def _just_before(later: Keystroke, earlier: Keystroke) -> float:
    return later.down - min(_CLEARANCE, (later.down - earlier.down) / 2)


def _is_shifted(stroke: Keystroke) -> bool:
    return len(stroke.key) == 1 and needs_shift(stroke.key)


def _separate_repeats(strokes: list[Keystroke]) -> list[Keystroke]:
    """Release a key before it is pressed again."""
    separated = list(strokes)
    latest: dict[str, int] = {}
    for index, stroke in enumerate(strokes):
        key = base_key(stroke.key)
        if key in latest:
            earlier = separated[latest[key]]
            up = min(earlier.up, _just_before(stroke, earlier))
            separated[latest[key]] = earlier._replace(up=up)
        latest[key] = index
    return separated
