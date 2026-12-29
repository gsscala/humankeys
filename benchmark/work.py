"""Files exchanged between the steps of the benchmark.

A recording is a list of ``[key, down, up]`` rows, in seconds.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
WORK = HERE / "work"
RIVALS = WORK / "rivals"


def load_tasks(dataset: str) -> list[dict]:
    return json.loads((WORK / dataset / "tasks.json").read_text())


def save_typing(dataset: str, name: str, recordings: list) -> None:
    rows = [
        [[key, round(down, 6), round(up, 6)] for key, down, up in recording]
        for recording in recordings
    ]
    (WORK / dataset / f"{name}.json").write_text(json.dumps(rows))


def load_typing(dataset: str, name: str) -> list[list]:
    return json.loads((WORK / dataset / f"{name}.json").read_text())
