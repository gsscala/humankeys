"""Find recorded keystrokes that together could be somebody typing another text.

This is unit selection, a technique from speech synthesis. Each keystroke of the text is
matched with one a person really made, preferring to continue with what they typed next.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from math import exp

from .keyboard import SPACE, base_key, relation
from .library import Person, pair_of

# How badly a recorded keystroke fits, as costs in log probability.
_CONTEXT = 2.0  # For each neighboring key that differs.
_TEMPO = 5.0  # Per unit of log tempo that differs from what the person did next.
_TOUCH = 5.0  # The same for how long keys are held.
_OTHER_PAIR = 1.5  # For another pair of keys with the same hand movement.
_CONTINUE = 2.5  # Taken off for going on with what the person typed next.

_ENOUGH = 6  # Recordings of a pair that make other pairs unnecessary.
_CANDIDATES = 40


def stitch(person: Person, text: str, rng: random.Random) -> Iterator[int]:
    """Yield the index of a recorded keystroke for each character but the last.

    The recorded keystroke and the one after it stand for the character and the next.
    """
    expected = None  # What the person typed after the previous choice.
    for index in range(len(text) - 1):
        candidates = _candidates(person, text[index : index + 2], rng)
        if expected is not None and person.gaps[expected]:
            recorded = person.text[expected : expected + 2]
            if pair_of(recorded) == pair_of(text[index : index + 2]):
                candidates.append((expected, -_CONTINUE))

        weights = []
        for source, cost in candidates:
            cost += _CONTEXT * _differing_neighbors(person.text, source, text, index)
            if expected is not None:
                tempo = person.tempo[source] - person.tempo[expected]
                touch = person.touch[source] - person.touch[expected]
                cost += _TEMPO * abs(tempo) + _TOUCH * abs(touch)
            weights.append(exp(-cost))
        chosen = rng.choices(candidates, weights)[0][0]
        yield chosen
        expected = min(chosen + 1, len(person.text) - 1)


def _candidates(
    person: Person, characters: str, rng: random.Random
) -> list[tuple[int, float]]:
    """Recorded keystrokes that could stand for a pair of characters, with costs."""
    pair = first, shifted, second = pair_of(characters)
    exact = person.pairs.get(pair, [])
    candidates = [(source, 0.0) for source in _some(exact, rng)]
    if len(exact) < _ENOUGH:
        kind = relation(first, second)
        similar = (
            person.relations.get((kind, shifted))
            or person.relations.get((kind, False))
            or person.relations["alternate", False]
        )
        candidates += [(source, _OTHER_PAIR) for source in _some(similar, rng)]
    return candidates


def _some(sources: list[int], rng: random.Random) -> list[int]:
    return rng.sample(sources, _CANDIDATES) if len(sources) > _CANDIDATES else sources


def _differing_neighbors(recorded: str, source: int, text: str, index: int) -> int:
    """Compare the keys just before and just after two pairs."""

    def key(characters: str, position: int) -> str:
        inside = 0 <= position < len(characters)
        return base_key(characters[position]) if inside else SPACE

    return sum(
        key(recorded, source + offset) != key(text, index + offset)
        for offset in (-1, 2)
    )
