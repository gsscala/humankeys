"""Decide where typos are made, and what gets typed by mistake."""

from __future__ import annotations

import random
from collections.abc import Iterator

from .library import Person, Slip


def with_slips(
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
        "wrong": slip.typed + text[1:],
        "skipped": text[1:],
        "swapped": text[1::-1] + text[2:],
        "added": slip.typed + text,
    }
    count = len(slip.holds)
    typed = variants[slip.kind][:count]
    whole = len(typed) == count and typed[0] != text[0]
    return typed if whole and "\n" not in typed else None
