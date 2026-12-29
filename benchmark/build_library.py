# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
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
import sys
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

import itertools

from recordings import Keystroke, is_held_out, load_keyrecs

from humankeys.keyboard import base_key, needs_shift, relation

OUTPUT = ROOT / "src/humankeys/data/typing.bin"
KEYS = (
    "abcdefghijklmnopqrstuvwxyz .,'-?0"  # Zero stands for all digits, ? for the rest.
)
LONGEST = 4.0  # Seconds. Longer gaps are breaks, not typing.
EFFECT_SCALE = 100
SLIP_CODES = {"wrong": "w", "skipped": "s", "swapped": "x", "added": "a"}
LONGEST_SLIP = 8  # Characters deleted at once.
MINIMUM = 1000  # Keystrokes per person.


def symbol(character: str) -> int:
    key = base_key(character)
    if key.isdigit():
        key = "0"
    return KEYS.index(key) if key in KEYS else KEYS.index("?")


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
        yield stroke.key, stroke.up - stroke.down, gap if 0 < gap < LONGEST else 0.0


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
        if len(inside) == 1 and needs_shift(inside[0].key):
            yield inside[0].down - stroke.down, stroke.up - inside[0].down


def slips(run: list[Keystroke]):
    """Yield every typo that was corrected right away.

    A slip has its kind, the character meant, the one typed instead, and the time until
    each Backspace, how long each was held, and the time until typing went on.
    """
    strokes = [stroke for stroke in run if stroke.key not in ("Shift", "CapsLock")]
    typed: list[Keystroke] = []
    index = 0
    while index < len(strokes):
        stroke = strokes[index]
        if stroke.key != "Backspace":
            typed = [*typed, stroke] if len(stroke.key) == 1 else []
            index += 1
            continue
        end = index
        while end < len(strokes) and strokes[end].key == "Backspace":
            end += 1
        count = end - index
        deleted = "".join(other.key for other in typed[-count:])
        retyped = strokes[end : end + count + 1]
        meant = "".join(other.key for other in retyped)
        whole = len(deleted) == count and len(meant) == len(retyped) == count + 1
        kind = (
            classify_slip(deleted, meant) if whole and count <= LONGEST_SLIP else None
        )
        if kind and (deleted[0] + meant[0]).isascii():
            around = [typed[-1], *strokes[index : end + 1]]
            waits = [b.down - a.down for a, b in itertools.pairwise(around)]
            if 0 < min(waits) and max(waits) < LONGEST:
                holds = [other.up - other.down for other in strokes[index:end]]
                yield kind, meant[0], deleted[0], waits, holds
        typed = typed[:-count]
        index = end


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


def pair_effects(people: dict[int, list], value: int) -> np.ndarray:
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
    for rows in people.values():
        used = [
            (symbol(row[0]), symbol(after[0]), np.log(row[value]))
            for row, after in itertools.pairwise(rows)
            if row[2] > 0 and not needs_shift(after[0])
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
    people: dict[int, list] = {}
    chords: dict[int, list] = {}
    mistakes: dict[int, list] = {}
    for user, runs in recordings.items():
        rows = [row for run in runs for row in pairs(uncorrected(run))]
        if len(rows) > MINIMUM:
            people[user] = rows
            chords[user] = [chord for run in runs for chord in shift_chords(run)]
            mistakes[user] = [slip for run in runs for slip in slips(run)]

    holds = pair_effects(people, 1)
    gaps = pair_effects(people, 2)
    rows = [row for user in people for row in people[user]]
    shifts = [chord for user in people for chord in chords[user]]
    errors = [slip for user in people for slip in mistakes[user]]

    def milliseconds(values) -> bytes:
        return (
            np.clip(np.round(np.array(values) * 1000), 0, 65535).astype("<u2").tobytes()
        )

    payload = b"".join(
        [
            "".join(row[0] for row in rows).encode("ascii"),
            milliseconds([row[1] for row in rows]),
            milliseconds([row[2] for row in rows]),
            milliseconds([lead for lead, _ in shifts]),
            milliseconds([rest for _, rest in shifts]),
            "".join(
                SLIP_CODES[kind] + meant + typed for kind, meant, typed, *_ in errors
            ).encode(),
            bytes(len(holds) for *_, holds in errors),
            milliseconds([wait for *_, waits, _ in errors for wait in waits]),
            milliseconds([hold for *_, holds in errors for hold in holds]),
            np.round(holds * EFFECT_SCALE).astype("i1").tobytes(),
            np.round(gaps * EFFECT_SCALE).astype("i1").tobytes(),
        ]
    )
    header = {
        "keystrokes": [len(people[user]) for user in people],
        "shifts": [len(chords[user]) for user in people],
        "slips": [len(mistakes[user]) for user in people],
        "keys": KEYS,
        "effect_scale": EFFECT_SCALE,
        "source": "https://zenodo.org/records/7886743 (CC BY 4.0), modified",
    }
    return json.dumps(header).encode() + b"\n" + zlib.compress(payload, 9)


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
