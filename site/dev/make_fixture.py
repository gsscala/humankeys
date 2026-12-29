"""Record what the Python package does with a known stream of random numbers.

    python site/dev/make_fixture.py

Writes fixture.json, which port.mjs replays through the JavaScript port.
"""

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from humankeys import generate
from humankeys.library import load_library

TEXTS = [
    "",
    "a",
    "AA",
    "Sounds good. See you at the station around seven?",
    "HELLO World, this IS a Test of SHIFT!",
    'Call me at 7:30 (or 8), "maybe" #1 @home; 50% off & more...',
    "aaa  bbb\tccc\nNew line, then\n\nanother one.",
    "Caf\u00e9 \u00c9t\u00e9, na\u00efve \u00fcber 10\u00b2 \u2192 ok \U0001f600!",
    "The quick brown fox jumps over the lazy dog, but nobody has ever asked it why.",
    "xqzj vkwp ~`{}|\\<>?/ =+-_ ^*[]",
]


class Recorded(random.Random):
    """Derives everything from uniform numbers, and keeps them.

    Overriding ``random`` alone makes Python's ``Random`` use it for integers as well.
    """

    def random(self):
        value = super().random()
        self.__dict__.setdefault("drawn", []).append(value)
        return value


def main():
    pick = random.Random(7)
    people = load_library()
    recorded = " ".join(person.text for person in people[:3])
    cases = []
    for number in range(200):
        if number < 4 * len(TEXTS):
            text = TEXTS[number % len(TEXTS)]
        else:
            start = pick.randrange(len(recorded) - 200)
            text = recorded[start : start + pick.randint(2, 160)]
        options = {}
        if number % 5:
            options["wpm"] = round(pick.uniform(20, 140), 1)
        if number % 3:
            options["typos"] = pick.choice([0.5, 1, 3, 8])
        if number % 7 == 0:
            options["variability"] = round(pick.uniform(0, 2), 3)
        person = pick.randrange(len(people)) if number % 4 == 0 else None
        rng = Recorded(number)
        typing = generate(
            text, rng=rng, person=None if person is None else people[person], **options
        )
        cases.append(
            {
                "text": text,
                "person": person,
                "options": options,
                "uniform": getattr(rng, "drawn", []),
                "strokes": [list(stroke) for stroke in typing],
            }
        )
    (HERE / "fixture.json").write_text(
        json.dumps(
            {"wpm": [person.wpm for person in people], "cases": cases},
            separators=(",", ":"),
        )
    )
    print(
        f"{len(cases)} cases, {sum(len(case['strokes']) for case in cases)} keystrokes"
    )


if __name__ == "__main__":
    main()
