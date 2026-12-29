# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scikit-learn"]
# ///
"""Score humankeys on people and texts that are both missing from its library.

    uv run benchmark/unseen_text.py free-text.csv

Everybody in KeyRecs copied the same two texts, so the usual test asks for sentences that
the people in the library have typed. Here libraries are built from the first text only and
imitate how other people typed the second.
"""

from __future__ import annotations

import argparse
import random
import tempfile
from pathlib import Path

import numpy as np
from build_library import build
from prepare import PASSAGE, words_per_minute
from recordings import clean_passages, load_keyrecs
from score import separability

import humankeys
from humankeys import library

PARTS = 4  # Everybody is tested with a library made from the other parts.
PASSAGES = 14  # Per person.


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset")
    parser.add_argument("--seeds", type=int, default=3)
    args = parser.parse_args()

    sessions = load_keyrecs(args.dataset)
    choice = np.random.default_rng(3)
    tests: list[list[tuple[int, list]]] = []
    libraries: list[bytes] = []
    for part in range(PARTS):
        first = {user: runs for (user, text), runs in sessions.items() if text == 1}
        libraries.append(build({u: r for u, r in first.items() if u % PARTS != part}))
        tests.append([])
        for (user, text), runs in sorted(sessions.items()):
            if text == 2 and user % PARTS == part:
                passages = [p for run in runs for p in clean_passages(run, PASSAGE)]
                chosen = choice.permutation(len(passages))[:PASSAGES]
                tests[part] += [(user, passages[index]) for index in chosen]

    real = [passage for test in tests for _, passage in test]
    users = np.array([user for test in tests for user, _ in test])
    scores = []
    for seed in range(args.seeds):
        rng = random.Random(seed)
        fake = []
        for content, test in zip(libraries, tests, strict=True):
            with tempfile.TemporaryDirectory() as folder:
                library._PATH = Path(folder) / "typing.bin"
                library._PATH.write_bytes(content)
                library.load_library.cache_clear()
                library.load_library()
            for _, passage in test:
                text = "".join(stroke.key for stroke in passage)
                wpm = words_per_minute(passage)
                fake.append(humankeys.generate(text, wpm=wpm, rng=rng))
        scores.append(separability(real, fake, users))
        auc, low, high = scores[-1]
        print(f"seed {seed}: {auc:.3f} [{low:.3f}, {high:.3f}]", flush=True)
    average = np.mean([auc for auc, *_ in scores])
    print(f"average {average:.3f}, {len(real)} passages by {len(set(users))} people")


if __name__ == "__main__":
    main()
