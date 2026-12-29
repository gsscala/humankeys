# /// script
# requires-python = ">=3.10"
# dependencies = ["humankeys", "numpy"]
#
# [tool.uv.sources]
# humankeys = { path = "..", editable = true }
# ///
"""Rebuild the library of recorded typing bundled with humankeys.

    uv run benchmark/build_library.py free-text.csv

The library holds what each person typed without the parts they deleted, how they used
Shift, how they made and corrected typos, and how long each pair of keys takes people on
average. The averages let a recording of one pair stand in for another.
"""

from __future__ import annotations

import argparse
import json
import zlib
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import numpy as np
from recordings import Keystroke, is_held_out, load_keyrecs

from humankeys.keyboard import needs_shift, relation
from humankeys.library import SLIP_KINDS, effect_index

OUTPUT = Path(__file__).parents[1] / "src/humankeys/data/typing.bin"
KEYS = (
    "abcdefghijklmnopqrstuvwxyz .,'-?0"  # Zero stands for all digits, ? for the rest.
)
LONGEST = 4.0  # Seconds. Longer gaps are breaks, not typing.
EFFECT_SCALE = 100
SLIP_LETTERS = {kind: letter for letter, kind in SLIP_KINDS.items()}
LONGEST_HOLD = 0.5  # Seconds. For anything longer, the release was recorded late.
LONGEST_CHORD = 1.0  # Seconds that Shift was down for one character.
LONGEST_SLIP = 8  # Characters deleted at once.
MINIMUM = 1000  # Keystrokes per person.


class Typed(NamedTuple):
    character: str
    hold: float
    gap: float  # Until the next press, or zero where the flow breaks.


class Slip(NamedTuple):
    """A typo that was corrected right away."""

    kind: str
    meant: str
    typed: str
    waits: list[float]  # Before each Backspace and before typing went on.
    holds: list[float]  # Of each Backspace.


class Typist(NamedTuple):
    typed: list[Typed]
    shifts: list[tuple[float, float]]
    slips: list[Slip]


def uncorrected(run: list[Keystroke]) -> list[Keystroke | None]:
    """Keep characters that were never deleted, with None where the flow breaks."""
    kept: list[Keystroke | None] = []
    for stroke in run:
        if len(stroke.key) == 1 and stroke.key.isascii():
            kept.append(stroke)
        elif stroke.key == "Backspace":
            while kept and kept[-1] is None:
                kept.pop()
            if kept:
                kept.pop()
            kept.append(None)
        elif stroke.key not in ("Shift", "CapsLock"):
            kept.append(None)
    return kept


def pairs(run: list[Keystroke | None]):
    """Yield each character with its hold and the time until the next one, if any."""
    for stroke, following in zip(run, [*run[1:], None]):
        if stroke is None:
            continue
        gap = following.down - stroke.down if following else 0.0
        yield Typed(
            stroke.key, stroke.up - stroke.down, gap if 0 < gap < LONGEST else 0.0
        )


def shift_chords(run: list[Keystroke]):
    """Yield how long Shift was down before a character, and from then until its release."""
    for index, stroke in enumerate(run):
        if stroke.key != "Shift":
            continue
        inside = [
            other
            for other in run[index + 1 : index + 4]
            if other.down < stroke.up and other.key != "Shift"
        ]
        # Capitals such as "É" need Shift on the keyboards of some participants.
        if len(inside) == 1 and (
            needs_shift(inside[0].key)
            or len(inside[0].key) == 1
            and inside[0].key.isupper()
        ):
            yield inside[0].down - stroke.down, stroke.up - inside[0].down


def slips(run: list[Keystroke]):
    """Yield every typo that was corrected right away."""
    strokes = [stroke for stroke in run if stroke.key not in ("Shift", "CapsLock")]
    typed: list[Keystroke] = []
    index = 0
    while index < len(strokes):
        if strokes[index].key != "Backspace":
            typed = [*typed, strokes[index]] if len(strokes[index].key) == 1 else []
            index += 1
            continue
        end = index
        while end < len(strokes) and strokes[end].key == "Backspace":
            end += 1
        count = end - index
        slip = read_slip(
            typed[-count:], strokes[index:end], strokes[end : end + count + 1]
        )
        if slip:
            yield slip
        typed = typed[:-count]
        index = end


def read_slip(
    wrong: list[Keystroke], backspaces: list[Keystroke], retyped: list[Keystroke]
) -> Slip | None:
    """Describe a correction, or return None if it is not a simple one."""
    count = len(backspaces)
    if count > LONGEST_SLIP or len(wrong) != count or len(retyped) != count + 1:
        return None
    deleted = "".join(stroke.key for stroke in wrong)
    meant = "".join(stroke.key for stroke in retyped)
    if len(meant) != len(retyped):
        return None  # A named key such as Enter came in between.
    kind = classify_slip(deleted, meant)
    if kind is None or not (deleted[0] + meant[0]).isascii():
        return None
    presses = [wrong[-1], *backspaces, retyped[0]]
    waits = [after.down - before.down for before, after in pairwise(presses)]
    if min(waits) <= 0 or max(waits) >= LONGEST:
        return None
    holds = [stroke.up - stroke.down for stroke in backspaces]
    return Slip(kind, meant[0], deleted[0], waits, holds)


def classify_slip(deleted: str, meant: str) -> str | None:
    if deleted[0] == meant[0]:
        return None  # Deleted more than the mistake.
    if deleted[:2] == meant[1::-1]:
        return "swapped"
    if deleted[0] == meant[1]:
        return "skipped"
    if len(deleted) > 1 and deleted[1] == meant[0]:
        return "added"
    return "wrong"


def without_late_releases(typist: Typist) -> Typist:
    """Replace holds that are too long to be true with the last plausible one.

    In about one of 400 keystrokes, the release was recorded up to five seconds late,
    while the person typed on.
    """

    def plausible(holds: list[float]) -> list[float]:
        last = next((hold for hold in holds if hold <= LONGEST_HOLD), LONGEST_HOLD)
        fixed = []
        for hold in holds:
            last = hold if hold <= LONGEST_HOLD else last
            fixed.append(last)
        return fixed

    holds = plausible([row.hold for row in typist.typed])
    presses = iter(plausible([hold for slip in typist.slips for hold in slip.holds]))
    return Typist(
        [
            row._replace(hold=hold)
            for row, hold in zip(typist.typed, holds, strict=True)
        ],
        [chord for chord in typist.shifts if sum(chord) <= LONGEST_CHORD],
        [
            slip._replace(holds=[next(presses) for _ in slip.holds])
            for slip in typist.slips
        ],
    )


def pair_effects(typists: list[Typist], measure: str) -> np.ndarray:
    """Average log time per pair of keys, relative to each person's own average.

    Pairs that are rare in the data fall back on a regression over their keys and on how
    the hand moves between them.
    """
    relations = sorted({relation(a, b) for a in KEYS for b in KEYS})
    size = len(KEYS)

    def describe(a: int, b: int) -> np.ndarray:
        row = np.zeros(2 * size + len(relations))
        row[[a, size + b]] = 1
        row[2 * size + relations.index(relation(KEYS[a], KEYS[b]))] = 1
        return row

    first, second, logs = [], [], []
    for typist in typists:
        used = [
            (
                effect_index(KEYS, row.character),
                effect_index(KEYS, after.character),
                np.log(getattr(row, measure)),
            )
            for row, after in pairwise(typist.typed)
            if row.gap > 0 and not needs_shift(after.character)
        ]
        a, b, log = map(np.array, zip(*used, strict=True))
        first.append(a)
        second.append(b)
        logs.append(log - np.median(log))
    a, b, log = map(np.concatenate, (first, second, logs))
    log = np.clip(log, *np.percentile(log, [1, 98]))

    total = np.zeros((size, size))
    count = np.zeros((size, size))
    np.add.at(total, (a, b), log)
    np.add.at(count, (a, b), 1)
    mean = total / np.maximum(1, count)
    seen = np.argwhere(count > 0)
    design = np.array([describe(*pair) for pair in seen])
    weight = np.minimum(count[count > 0], 500)[:, None]
    ridge = design.T @ (weight * design) + 20 * np.eye(design.shape[1])
    weights = np.linalg.solve(ridge, design.T @ (weight[:, 0] * mean[count > 0]))
    prior = np.array(
        [[describe(i, j) @ weights for j in range(size)] for i in range(size)]
    )
    return prior + (mean - prior) * count / (count + 30)


def build(recordings: dict[int, list[list[Keystroke]]]) -> bytes:
    """Make a library from the runs of keystrokes of every person."""
    typists = []
    for runs in recordings.values():
        typed = [row for run in runs for row in pairs(uncorrected(run))]
        if len(typed) > MINIMUM:
            shifts = [chord for run in runs for chord in shift_chords(run)]
            typists.append(
                Typist(typed, shifts, [s for run in runs for s in slips(run)])
            )
    return encode([without_late_releases(typist) for typist in typists])


def encode(typists: list[Typist]) -> bytes:
    """Write what ``humankeys.library.read_library`` reads."""

    def milliseconds(values) -> bytes:
        rounded = np.round(np.array(values) * 1000)
        return np.clip(rounded, 0, 65535).astype("<u2").tobytes()

    typed = [row for typist in typists for row in typist.typed]
    shifts = [chord for typist in typists for chord in typist.shifts]
    slips = [slip for typist in typists for slip in typist.slips]
    labels = [SLIP_LETTERS[slip.kind] + slip.meant + slip.typed for slip in slips]
    effects = [pair_effects(typists, measure) for measure in ("hold", "gap")]
    payload = [
        "".join(row.character for row in typed).encode("ascii"),
        milliseconds([row.hold for row in typed]),
        milliseconds([row.gap for row in typed]),
        milliseconds([lead for lead, _ in shifts]),
        milliseconds([rest for _, rest in shifts]),
        "".join(labels).encode("ascii"),
        bytes(len(slip.holds) for slip in slips),
        milliseconds([wait for slip in slips for wait in slip.waits]),
        milliseconds([hold for slip in slips for hold in slip.holds]),
        *(np.round(table * EFFECT_SCALE).astype("i1").tobytes() for table in effects),
    ]
    header = {
        "keystrokes": [len(typist.typed) for typist in typists],
        "shifts": [len(typist.shifts) for typist in typists],
        "slips": [len(typist.slips) for typist in typists],
        "keys": KEYS,
        "effect_scale": EFFECT_SCALE,
        "source": "https://zenodo.org/records/7886743 (CC BY 4.0), modified",
    }
    body = zlib.compress(b"".join(payload), 9)
    return json.dumps(header).encode() + b"\n" + body


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()

    recordings: dict[int, list] = {}
    for (user, _), runs in load_keyrecs(args.dataset).items():
        if not is_held_out(user):
            recordings.setdefault(user, []).extend(runs)
    args.output.write_bytes(build(recordings))
    print(f"{args.output}: {args.output.stat().st_size} bytes")


if __name__ == "__main__":
    main()
