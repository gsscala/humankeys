"""Describe typing by the timing features that detectors rely on."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

import itertools

from humankeys.keyboard import base_key, relation

_KINDS = ("repeat", "finger", "hand", "alternate", "space-letter", "letter-space")


def characters(recording) -> tuple[str, np.ndarray, np.ndarray]:
    """Return the characters typed with their press and release times.

    Shift and other named keys are left out because some tools do not press them. Times
    are rounded to milliseconds, as a web page would see them.
    """
    rows = sorted((r for r in recording if len(r[0]) == 1), key=lambda r: r[1])
    times = np.round(np.array([[down, up] for _, down, up in rows]), 3)
    return "".join(r[0] for r in rows), times[:, 0], times[:, 1]


def features(recording) -> dict[str, float]:
    text, down, up = characters(recording)
    hold = np.clip(up - down, 0.001, 5)
    gap = np.clip(np.diff(down), 0.001, 10)
    log_hold, log_gap = np.log(hold), np.log(gap)
    kinds = np.array(
        [relation(base_key(a), base_key(b)) for a, b in itertools.pairwise(text)]
    )
    middle = np.median(log_gap)

    def correlation(a, b) -> float:
        if len(a) < 4 or a.std() < 1e-9 or b.std() < 1e-9:
            return 0.0
        return float(np.corrcoef(a, b)[0, 1])

    result = {
        f"hold_{q}": float(np.percentile(log_hold, q)) for q in (5, 25, 50, 75, 95)
    } | {f"gap_{q}": float(np.percentile(log_gap, q)) for q in (5, 25, 50, 75, 95)}
    ranks = np.argsort(np.argsort(log_gap))
    result |= {
        "hold_sd": log_hold.std(),
        "gap_sd": log_gap.std(),
        "gap_mean": gap.mean(),
        "gap_max": gap.max(),
        "hold_max": hold.max(),
        "hold_min": hold.min(),
        "gap_min": gap.min(),
        "overlaps": np.mean(gap < hold[:-1]),
        "pauses": np.mean(gap > 2.5 * np.median(gap)),
        "gap_next_gap": correlation(ranks[1:], ranks[:-1]),
        "gap_later_gap": correlation(ranks[2:], ranks[:-2]),
        "hold_next_hold": correlation(log_hold[1:], log_hold[:-1]),
        "hold_gap": correlation(log_hold[:-1], log_gap),
        "gap_next_hold": correlation(log_gap, log_hold[1:]),
        "tempo_drift": abs(
            np.median(log_gap[: len(gap) // 2]) - np.median(log_gap[len(gap) // 2 :])
        ),
        "flight_sd": np.std(gap - hold[:-1]),
        "space_hold": np.mean(
            log_hold[[c == " " for c in text]] if " " in text else [np.median(log_hold)]
        )
        - np.median(log_hold),
    }
    for kind in _KINDS:
        chosen = kinds == kind
        result[f"gap_{kind}"] = (
            log_gap[chosen].mean() - middle if chosen.any() else np.nan
        )
        result[f"spread_{kind}"] = log_gap[chosen].std() if chosen.sum() > 2 else np.nan
    return result
