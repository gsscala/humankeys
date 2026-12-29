"""Recorded typing, grouped by the person who typed it."""

from __future__ import annotations

import json
import random
import sys
import zlib
from array import array
from collections.abc import Sequence
from functools import cache, cached_property
from math import exp, log
from pathlib import Path
from statistics import median
from typing import NamedTuple

from .keyboard import base_key, needs_shift, relation

_PATH = Path(__file__).with_name("data") / "typing.bin"
_NEARBY = 3  # Keystrokes on either side that make up the local tempo and touch.
_STRETCH = 50  # Keystrokes over which speed is measured.
_SPEED_MATCH = 0.12  # How close somebody's speed has to be, in log units.

# Kinds of typos and their letters in the library file.
SLIP_KINDS = {"w": "wrong", "s": "skipped", "x": "swapped", "a": "added"}

Pair = tuple[str, bool, str]  # First key, whether the second needs Shift, second key.


def pair_of(characters: str) -> Pair:
    first, second = characters
    return base_key(first), needs_shift(second), base_key(second)


def effect_index(keys: str, character: str) -> int:
    """Position of a character's key among ``keys``.

    There, "0" stands for every digit and "?" for every key that is not listed.
    """
    key = base_key(character)
    index = keys.find("0" if key.isdigit() else key)
    return index if index >= 0 else keys.index("?")


class Effects(NamedTuple):
    """How much longer or shorter each pair of keys takes than usual, in log time."""

    keys: str
    values: list[float]

    def of(self, characters: str) -> float:
        first, second = characters
        row, column = effect_index(self.keys, first), effect_index(self.keys, second)
        return self.values[row * len(self.keys) + column]


class Slip(NamedTuple):
    """A typo and how it was corrected. Times are in seconds."""

    kind: str  # One of ``SLIP_KINDS``.
    meant: str
    typed: str
    waits: list[float]  # Before each Backspace and before typing went on.
    holds: list[float]  # Of each Backspace.


class Person:
    """Everything one person typed.

    ``holds[i]`` is how long character ``i`` was down and ``gaps[i]`` the time from
    pressing it to pressing the next one, zero where the flow was interrupted. Both are
    in seconds. ``shifts`` has pairs of times: from pressing Shift to pressing a
    character, and from there to releasing Shift.
    """

    def __init__(
        self,
        text: str,
        holds: list[float],
        gaps: list[float],
        shifts: list[tuple[float, float]],
        slips: list[Slip],
        hold_effects: Effects,
        gap_effects: Effects,
    ) -> None:
        self.text = text
        self.holds = holds
        self.gaps = gaps
        self.shifts = shifts
        self.slips = slips
        self.hold_effects = hold_effects
        self.gap_effects = gap_effects

    @cached_property
    def wpm(self) -> float:
        """Typical speed in words per minute, counting five characters as a word."""
        typed = [gap for gap in self.gaps if gap]
        return median(
            12.0 * _STRETCH / sum(typed[start : start + _STRETCH])
            for start in range(0, len(typed) - _STRETCH + 1, _STRETCH)
        )

    def timing(self, source: int, characters: str) -> tuple[float, float]:
        """Hold and gap of keystroke ``source`` if it had been in a pair of characters."""
        recorded = self.text[source : source + 2]
        hold = self.hold_effects.of(characters) - self.hold_effects.of(recorded)
        gap = self.gap_effects.of(characters) - self.gap_effects.of(recorded)
        return self.holds[source] * exp(hold), self.gaps[source] * exp(gap)

    @cached_property
    def slip_rate(self) -> float:
        """Typos per character."""
        return len(self.slips) / len(self.text)

    @cached_property
    def slips_by_character(self) -> dict[str, list[Slip]]:
        found: dict[str, list[Slip]] = {}
        for slip in self.slips:
            found.setdefault(slip.meant, []).append(slip)
        return found

    @cached_property
    def pairs(self) -> dict[Pair, list[int]]:
        """Where each pair of keys was typed."""
        found: dict[Pair, list[int]] = {}
        for index, gap in enumerate(self.gaps[:-1]):
            if gap:
                pair = pair_of(self.text[index : index + 2])
                found.setdefault(pair, []).append(index)
        return found

    @cached_property
    def relations(self) -> dict[tuple[str, bool], list[int]]:
        """Where each kind of hand movement was made."""
        found: dict[tuple[str, bool], list[int]] = {}
        for (first, shifted, second), indices in self.pairs.items():
            kind = relation(first, second), shifted
            found.setdefault(kind, []).extend(indices)
        return found

    @cached_property
    def tempo(self) -> list[float]:
        """Slowness around each keystroke, allowing for which keys were typed."""
        return self._local_level(self.gaps, self.gap_effects)

    @cached_property
    def touch(self) -> list[float]:
        """How long keys were held around each keystroke, compared in the same way."""
        return self._local_level(self.holds, self.hold_effects)

    def _local_level(self, times: list[float], effects: Effects) -> list[float]:
        excess = [
            log(time) - effects.of(self.text[index : index + 2])
            if time and index + 1 < len(self.text)
            else None
            for index, time in enumerate(times)
        ]
        usual = median(value for value in excess if value is not None)
        levels = []
        for index in range(len(excess)):
            nearby = [
                max(-1.0, min(1.0, value - usual))
                for value in excess[max(0, index - _NEARBY) : index + _NEARBY]
                if value is not None
            ]
            levels.append(sum(nearby) / len(nearby) if nearby else 0.0)
        return levels


class _Reader:
    """Takes consecutive arrays out of the library file."""

    def __init__(self, content: bytes) -> None:
        self._content = memoryview(content)

    def characters(self, count: int) -> str:
        return bytes(self._take(count)).decode("ascii")

    def integers(self, kind: str, count: int) -> array:
        values = array(kind)
        values.frombytes(self._take(count * values.itemsize))
        if sys.byteorder == "big":
            values.byteswap()
        return values

    def seconds(self, count: int) -> list[float]:
        return [value / 1000 for value in self.integers("H", count)]

    def _take(self, size: int) -> memoryview:
        taken, self._content = self._content[:size], self._content[size:]
        return taken


def _split(values: Sequence, counts: list[int]) -> list:
    parts, start = [], 0
    for count in counts:
        parts.append(values[start : start + count])
        start += count
    return parts


@cache
def load_library() -> list[Person]:
    """Everybody in the library that comes with the package."""
    return read_library(_PATH.read_bytes())


def read_library(content: bytes) -> list[Person]:
    """Decode a library written by ``benchmark/build_library.py``."""
    header_line, _, body = content.partition(b"\n")
    header = json.loads(header_line)
    reader = _Reader(zlib.decompress(body))

    keystrokes = header["keystrokes"]
    text = reader.characters(sum(keystrokes))
    holds, gaps = (reader.seconds(len(text)) for _ in range(2))

    leads, rests = (reader.seconds(sum(header["shifts"])) for _ in range(2))
    shifts = list(zip(leads, rests))

    count = sum(header["slips"])
    labels = reader.characters(3 * count)
    lengths = list(reader.integers("B", count))
    waits = _split(reader.seconds(sum(lengths) + count), [n + 1 for n in lengths])
    presses = _split(reader.seconds(sum(lengths)), lengths)
    slips = [
        Slip(SLIP_KINDS[kind], meant, typed, *times)
        for kind, meant, typed, *times in zip(
            labels[::3], labels[1::3], labels[2::3], waits, presses
        )
    ]

    keys, scale = header["keys"], header["effect_scale"]
    effects = [
        Effects(keys, [value / scale for value in reader.integers("b", len(keys) ** 2)])
        for _ in range(2)
    ]
    return [
        Person(*parts, *effects)
        for parts in zip(
            _split(text, keystrokes),
            _split(holds, keystrokes),
            _split(gaps, keystrokes),
            # Some people only use Caps Lock, so they borrow from the others.
            (own or shifts for own in _split(shifts, header["shifts"])),
            _split(slips, header["slips"]),
        )
    ]


def pick(people: list[Person], wpm: float | None, rng: random.Random) -> Person:
    """Pick anybody, or somebody who types at about a certain speed."""
    if wpm is None:
        return rng.choice(people)
    distances = [abs(log(person.wpm / wpm)) / _SPEED_MATCH for person in people]
    nearest = min(distances)
    weights = [exp(-0.5 * (distance - nearest) ** 2) for distance in distances]
    return rng.choices(people, weights)[0]
