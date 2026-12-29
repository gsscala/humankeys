# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib"]
# ///
"""Draw the README figure: one text typed by a person and by several generators.

uv run benchmark/figure.py
"""

from __future__ import annotations

import random

import matplotlib

matplotlib.use("svg")

import matplotlib.pyplot as plt
from work import HERE, load_tasks, load_typing

ROWS = {
    "real": "Real person",
    "humankeys": "humankeys",
    "myuri": "Myuri",
    "CloakBrowser": "CloakBrowser",
    "pydoll": "Pydoll",
    "emunium": "emunium",
}
THEMES = {
    "light": {"ink": "#0b0b0b", "muted": "#898781", "bar": "#257de0"},
    "dark": {"ink": "#ffffff", "muted": "#898781", "bar": "#338ced"},
}
DATASET = "aalto"
SECONDS = 6.0


def chosen_task() -> int:
    """Pick a text at random among those typed at a common speed."""
    tasks = load_tasks(DATASET)
    usual = [i for i, task in enumerate(tasks) if 55 < task["wpm"] < 65]
    return random.Random(0).choice(usual)


def draw(theme: dict[str, str], index: int, output) -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.size": 10,
            "svg.hashsalt": "humankeys",
            "text.color": theme["ink"],
            "axes.edgecolor": theme["muted"],
            "axes.labelcolor": theme["muted"],
            "xtick.color": theme["muted"],
            "ytick.color": theme["ink"],
        }
    )
    figure, axis = plt.subplots(figsize=(12, 4.6), layout="constrained")
    for row, name in enumerate(ROWS):
        typed = [k for k in load_typing(DATASET, name)[index] if len(k[0]) == 1]
        start = typed[0][1]  # Some tools press Shift first.
        for position, (key, down, up) in enumerate(typed):
            down, up = down - start, up - start
            if down > SECONDS:
                break
            # Neighbors sit in different lanes, so that overlaps can be seen.
            lane = row + 0.16 * (position % 2)
            axis.barh(lane, max(up - down, 0.008), 0.13, down, color=theme["bar"])
            axis.text(
                down, row - 0.13, "␣" if key == " " else key, ha="left", fontsize=8.5
            )
    axis.set(xlim=(-0.05, SECONDS), xlabel="seconds")
    axis.set_yticks([row + 0.08 for row in range(len(ROWS))], ROWS.values())
    axis.tick_params(axis="y", length=0, labelsize=11)
    axis.invert_yaxis()
    axis.spines[["top", "right", "left"]].set_visible(False)
    figure.savefig(output, transparent=True, metadata={"Date": None})
    plt.close(figure)


def main() -> None:
    index = chosen_task()
    print(load_tasks(DATASET)[index])
    for name, theme in THEMES.items():
        draw(theme, index, HERE.parent / f"docs/typing-{name}.svg")


if __name__ == "__main__":
    main()
