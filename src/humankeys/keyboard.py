"""Where keys are on a US QWERTY keyboard, and which finger presses them."""

from __future__ import annotations

from typing import NamedTuple

_ROWS = (("`1234567890-=", 0.0), ("qwertyuiop[]\\", 1.5), ("asdfghjkl;'", 1.75))
_BOTTOM = ("zxcvbnm,./", 2.25)
_FINGERS = {  # 0-3 left little finger to index, 4 thumb, 5-8 right index to little.
    0: "`1qaz",
    1: "2wsx",
    2: "3edc",
    3: "45rtfgvb",
    5: "67yuhjnm",
    6: "8ik,",
    7: "9ol.",
    8: "0-=p[]\\;'/",
}
_SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./", strict=True))
SPACE = " "


class _Place(NamedTuple):
    x: float
    y: float
    finger: int


_PLACES = {
    key: _Place(offset + index, float(row), finger)
    for row, (keys, offset) in enumerate((*_ROWS, _BOTTOM))
    for index, key in enumerate(keys)
    for finger, members in _FINGERS.items()
    if key in members
}


def base_key(character: str) -> str:
    """The key that produces a character, ignoring Shift."""
    return _SHIFTED.get(character, character.lower())


def needs_shift(character: str) -> bool:
    return character in _SHIFTED or "A" <= character <= "Z"


def relation(first: str, second: str) -> str:
    """How the hand gets from one key to the next. Expects keys, not characters."""
    if first == second:
        return "repeat"
    if first == SPACE or second == SPACE:
        kind = "letter" if (second if first == SPACE else first).isalpha() else "symbol"
        return f"space-{kind}" if first == SPACE else f"{kind}-space"
    a, b = _PLACES.get(first), _PLACES.get(second)
    if a is None or b is None:
        return "unknown"
    if not (first.isalpha() and second.isalpha()):
        return "symbol"
    if a.finger == b.finger:
        return "finger"
    return "hand" if (a.finger < 4) == (b.finger < 4) else "alternate"
