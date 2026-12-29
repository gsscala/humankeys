"""Turn text into timed keystrokes."""

from __future__ import annotations

import random
from math import exp

from .keyboard import SPACE, base_key, needs_shift
from .keystrokes import Keystroke, Typing
from .library import Person, Slip, load_library, pick
from .slips import with_slips
from .stitching import stitch

_HOLD_SHARE = 0.35  # How much holds follow a change of speed, on a log scale.

# Log standard deviations of the variation added to the recordings.
_GAP_NOISE = 0.05
_HOLD_NOISE = 0.04

_SHORTEST_HOLD = 0.01
_CLEARANCE = 0.005  # Between two events that must not change places.

_NAMES = {"\n": "Enter", "\t": "Tab"}

_shared_rng = random.Random()


def choose_person(
    wpm: float | None = None, *, rng: random.Random | None = None
) -> Person:
    """Pick one of the people recorded, at random or among those of a certain speed."""
    if wpm is not None:
        _check_speed(wpm)
    return pick(load_library(), wpm, rng or _shared_rng)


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
    if wpm is not None:
        _check_speed(wpm)
    rng = rng or _shared_rng
    person = person or pick(load_library(), wpm, rng)
    slowdown = person.wpm / wpm if wpm else 1.0
    hand = _Hand(person, slowdown, variability, rng)
    for passage, slip in with_slips(text, person, typos, rng):
        hand.type(passage)
        if slip:
            hand.correct(slip)
    return hand.finish()


def _check_speed(wpm: float) -> None:
    if wpm <= 0:
        raise ValueError("Speed must be positive.")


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
        keys = "".join(SPACE if c.isspace() else c for c in passage)
        for index, source in enumerate(stitch(self._person, keys, self._rng)):
            hold, gap = self._person.timing(source, keys[index : index + 2])
            self._press(passage[index], hold, gap)
        self._press(passage[-1], self._rng.choice(self._person.holds), 0.0)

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
