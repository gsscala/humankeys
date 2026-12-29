"""Load typing recorded from real people.

- keyrecs: Dias et al., https://zenodo.org/records/7886743 (CC BY 4.0), ``free-text.csv``.
  99 people copied two texts. Source of the bundled library.
- aalto: Dhakal et al., https://userinterfaces.aalto.fi/136Mkeystrokes/ (free for
  non-commercial use with attribution), ``Keystrokes.zip``. 168,000 people copied 15
  sentences each. Used only to test, never redistributed.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import NamedTuple

import numpy as np

_NAMES = {"Space": " ", "Tab": "\t", '","': ",", '""""': '"'}

# The quote key was not escaped, so the file is not valid CSV.
_KEY = r'(","|""""|[^,]+)'
_ROW = re.compile(rf"p(\d+),(\d),{_KEY},{_KEY},([^,]*),([^,]*),")


class Keystroke(NamedTuple):
    key: str  # The character it produces, or a name such as "Shift".
    down: float  # Seconds.
    up: float


def _number(text: str) -> float:
    return float(text) if text else np.nan


def load_keyrecs(path) -> dict[tuple[int, int], list[list[Keystroke]]]:
    """Return unbroken runs of keystrokes per participant and session.

    Rows are ordered by release and give the time from one press to the next, which is
    negative when a key was pressed earlier but released later. Runs end where a time is
    missing or someone was away for more than ten seconds.
    """
    runs: dict[tuple[int, int], list[list[Keystroke]]] = {}
    with open(path, encoding="utf-8-sig") as source:
        clock, previous = 0.0, None
        for row in map(_ROW.match, source):
            if row is None:  # The header.
                continue
            participant, session, key, _, hold, gap = row.groups()
            who = int(participant), int(session)
            if who != previous:
                runs[who] = [[]]
                clock, previous = 0.0, who
            hold, gap = _number(hold), _number(gap)
            if 0 < hold < 5:
                stroke = Keystroke(_NAMES.get(key, key), clock, clock + hold)
                runs[who][-1].append(stroke)
            if np.isnan(gap) or abs(gap) > 10:
                runs[who].append([])
                clock = 0.0
            else:
                clock += gap
    return {
        who: [sorted(run, key=lambda s: s.down) for run in parts if len(run) > 1]
        for who, parts in runs.items()
    }


def is_held_out(user: int) -> bool:
    """A quarter of the KeyRecs participants never contribute to the library."""
    return user % 4 == 3


def printable(run: list[Keystroke]) -> list[Keystroke]:
    """Leave out Shift and other keys that produce no character."""
    return [stroke for stroke in run if len(stroke.key) == 1]


def clean_passages(run: list[Keystroke], length: int) -> list[list[Keystroke]]:
    """Cut a run into passages of ``length`` characters typed without corrections."""
    passages, current = [], []
    for stroke in run:
        if len(stroke.key) == 1 and stroke.key.isascii():
            current.append(stroke)
        elif stroke.key not in ("Shift", "CapsLock"):
            current = []
        if len(current) == length:
            passages.append(current)
            current = []
    return passages


def load_aalto(path, people: int, sentences: int, rng) -> dict[int, list]:
    """Return sentences typed on physical QWERTY keyboards without any correction."""
    recordings: dict[int, list] = {}
    with zipfile.ZipFile(path) as archive:
        folder = "Keystrokes/files/"
        with archive.open(folder + "metadata_participants.txt") as source:
            lines = io.TextIOWrapper(source, "utf-8", errors="replace")
            rows = [line.rstrip("\n").split("\t") for line in lines]
        column = {name: index for index, name in enumerate(rows[0])}
        eligible = [
            int(row[0])
            for row in rows[1:]
            if row[column["LAYOUT"]] == "qwerty"
            and row[column["KEYBOARD_TYPE"]] in ("full", "laptop")
        ]
        for user in rng.permutation(eligible):
            if len(recordings) == people:
                break
            try:
                content = archive.read(f"{folder}{user}_keystrokes.txt")
            except KeyError:
                continue
            typed = _aalto_sentences(content.decode("utf-8", "replace"))
            if len(typed) >= sentences:
                chosen = rng.permutation(len(typed))[:sentences]
                recordings[int(user)] = [typed[index] for index in chosen]
    return recordings


def _aalto_sentences(content: str) -> list[list[Keystroke]]:
    sections: dict[str, list] = {}
    for line in content.splitlines()[1:]:
        fields = line.split("\t")
        if len(fields) == 9:
            sections.setdefault(fields[1], []).append(fields)
    usable = []
    for fields in sections.values():
        sentence, typed = fields[0][2], fields[0][3]
        strokes = sorted(
            (float(down) / 1000, float(up) / 1000, key)
            for *_, down, up, key, _ in fields
            if key not in ("SHIFT", "CAPS_LOCK")
        )
        # Letter case is not recorded reliably, so take it from the sentence.
        text = "".join(key for _, _, key in strokes)
        if typed != sentence or text.lower() != sentence.lower():
            continue
        if not (30 <= len(sentence) <= 80 and sentence.isascii()):
            continue
        start = strokes[0][0]
        usable.append(
            [
                Keystroke(character, down - start, up - start)
                for character, (down, up, _) in zip(sentence, strokes)
            ]
        )
    return [run for run in usable if all(0 < s.up - s.down < 5 for s in run)]
