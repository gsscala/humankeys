# /// script
# requires-python = ">=3.10"
# dependencies = ["humankeys", "numpy", "scikit-learn"]
#
# [tool.uv.sources]
# humankeys = { path = "..", editable = true }
# ///
"""Measure how easily a classifier tells a generator from real people.

    uv run benchmark/score.py aalto humankeys human

Add ``--with torch`` before the script and ``--neural`` after it for the network.

Reports ROC AUC: 0.5 means indistinguishable, 1.0 always caught. The stronger of two
classifiers counts. The interval resamples people.
"""

from __future__ import annotations

import argparse

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from timing import characters, features
from work import load_tasks, load_typing

CLASSIFIERS = (
    lambda: HistGradientBoostingClassifier(random_state=0),
    lambda: RandomForestClassifier(
        300, min_samples_leaf=3, max_features=0.3, n_jobs=2, random_state=0
    ),
)


def table(recordings) -> np.ndarray:
    return np.array([list(features(recording).values()) for recording in recordings])


def match_speed(fake, real) -> list:
    """Stretch the time between presses so that each text takes as long as in reality."""
    matched = []
    for ours, theirs in zip(fake, real):
        _, down, _ = characters(ours)
        _, real_down, _ = characters(theirs)
        factor = (real_down[-1] - real_down[0]) / max(0.001, down[-1] - down[0])
        matched.append(
            [[k, down * factor, down * factor + up - down] for k, down, up in ours]
        )
    return matched


def separability(real, fake, users):
    """Cross-validated AUC without testing on people seen in training, and interval."""
    data = np.vstack([table(real), table(fake)])
    label = np.repeat([1, 0], len(real))
    groups = np.concatenate([users, users])
    candidates = []
    for make in CLASSIFIERS:
        score = np.zeros(len(data))
        folds = GroupKFold(5, shuffle=True, random_state=0)
        for train, test in folds.split(data, label, groups):
            model = make().fit(data[train], label[train])
            score[test] = model.predict_proba(data[test])[:, 1]
        candidates.append(score)
    return max(with_interval(score, users) for score in candidates)


def with_interval(score, users) -> tuple[float, float, float]:
    """AUC of scores for real and then generated typing, and its 95% interval."""
    label = np.repeat([1, 0], len(users))
    groups = np.concatenate([users, users])
    rng = np.random.default_rng(0)
    members = [np.nonzero(groups == user)[0] for user in np.unique(users)]
    samples = []
    for _ in range(200):
        drawn = rng.integers(len(members), size=len(members))
        rows = np.concatenate([members[i] for i in drawn])
        samples.append(roc_auc_score(label[rows], score[rows]))
    low, high = np.percentile(samples, [2.5, 97.5])
    return roc_auc_score(label, score), low, high


def compare(real, fake, names) -> str:
    """Name the features whose typical values differ most, relative to their spread."""
    gap = np.nanmedian(fake, axis=0) - np.nanmedian(real, axis=0)
    spread = np.subtract(*np.nanpercentile(real, [75, 25], axis=0))
    gap /= np.maximum(1e-9, spread)
    worst = np.argsort(-np.abs(gap))[:5]
    return ", ".join(f"{names[i]} {gap[i]:+.1f}" for i in worst)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset")
    parser.add_argument("generators", nargs="+")
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--neural", action="store_true", help="use the network in neural.py instead"
    )
    parser.add_argument(
        "--match-speed",
        action="store_true",
        help="correct the average speed of every text first",
    )
    args = parser.parse_args()

    users = np.array([task["user"] for task in load_tasks(args.dataset)])
    everyone = load_typing(args.dataset, "real")
    names = list(features(everyone[0]))
    for name in args.generators:
        fake = load_typing(args.dataset, name)[: args.limit]
        real = everyone[: len(fake)]
        people = users[: len(fake)]
        if args.match_speed:
            fake = match_speed(fake, real)
        if args.neural:
            from neural import neural_scores

            result = with_interval(neural_scores(real, fake, people), people)
        else:
            result = separability(real, fake, people)
        auc, low, high = result
        print(
            f"{args.dataset:8} {name:24}{auc:.3f} [{low:.3f}, {high:.3f}] "
            f"n={len(fake)} "
            f"largest gaps: {compare(table(real), table(fake), names)}",
            flush=True,
        )


if __name__ == "__main__":
    main()
