# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
# ///
"""Choose the typing every generator has to imitate.

    uv run benchmark/prepare.py keyrecs free-text.csv
    uv run benchmark/prepare.py aalto Keystrokes.zip

Writes ``work/<dataset>/tasks.json``, the real typing as ``real.json``, and
``profile.json``: typing by people who are not tested, for tools that learn from samples.
``human.json`` replaces every person tested by another one of similar speed. It estimates
the best score a generator can hope for.
"""

from __future__ import annotations

import argparse
import json

import numpy as np
from recordings import clean_passages, is_held_out, load_aalto, load_keyrecs
from work import WORK, save_typing

PASSAGE = 50  # Characters, about as long as a sentence in the Aalto dataset.


def words_per_minute(recording) -> float:
    return 12.0 * (len(recording) - 1) / (recording[-1].down - recording[0].down)


def keyrecs_passages(path, per_person: int, rng) -> tuple[dict, dict]:
    """Return passages by the people who are held out, and by everybody else."""
    test: dict[int, list] = {}
    rest: dict[int, list] = {}
    for (user, _), runs in load_keyrecs(path).items():
        group = test if is_held_out(user) else rest
        for run in runs:
            group.setdefault(user, []).extend(clean_passages(run, PASSAGE))
    for group in (test, rest):
        for user, passages in group.items():
            order = rng.permutation(len(passages))[:per_person]
            group[user] = [passages[index] for index in order]
    return test, rest


def stand_ins(test: dict[int, list], rest: dict[int, list]) -> list:
    """Replace each person by somebody else who types at about the same speed.

    The result is ordered like the passages of the people tested. Nobody is used twice.
    """

    def speed(runs) -> float:
        return float(np.median([np.log(words_per_minute(run)) for run in runs]))

    free = {user: speed(runs) for user, runs in rest.items()}
    chosen = []
    for runs in test.values():
        own = speed(runs)
        able = [user for user in free if len(rest[user]) >= len(runs)]
        other = min(able, key=lambda user: abs(free[user] - own))
        del free[other]
        # Pair fast passages with fast ones.
        ranks = np.argsort(np.argsort([words_per_minute(run) for run in runs]))
        ordered = sorted(rest[other][: len(runs)], key=words_per_minute)
        chosen += [ordered[rank] for rank in ranks]
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=["keyrecs", "aalto"])
    parser.add_argument("path")
    parser.add_argument("--people", type=int, default=500)
    args = parser.parse_args()

    rng = np.random.default_rng(5)
    if args.dataset == "keyrecs":
        test, rest = keyrecs_passages(args.path, 40, rng)
    else:
        everyone = load_aalto(args.path, args.people * 2, 2, rng)
        users = list(everyone)
        test = {user: everyone[user] for user in users[: args.people]}
        rest = {user: everyone[user] for user in users[args.people :]}

    folder = WORK / args.dataset
    folder.mkdir(parents=True, exist_ok=True)
    real = [(user, run) for user, runs in test.items() for run in runs]
    tasks = [
        {
            "user": user,
            "text": "".join(stroke.key for stroke in run),
            "wpm": round(words_per_minute(run), 2),
        }
        for user, run in real
    ]
    (folder / "tasks.json").write_text(json.dumps(tasks))
    save_typing(args.dataset, "real", [run for _, run in real])
    save_typing(args.dataset, "human", stand_ins(test, rest))
    save_typing(
        args.dataset, "profile", [run for runs in rest.values() for run in runs]
    )
    print(f"{len(tasks)} passages by {len(test)} people")


if __name__ == "__main__":
    main()
