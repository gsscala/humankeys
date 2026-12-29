"""The typing that ``generate`` returns."""

from __future__ import annotations

from typing import Literal, NamedTuple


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
