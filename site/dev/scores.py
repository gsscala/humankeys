"""Put the benchmark results into index.html.

    python site/dev/scores.py               # after editing scores.json
    python site/dev/scores.py scores.txt    # with new output of benchmark/score.py

scores.json is the only place to change numbers, names, and the order of the table. Each
result is an AUC with the ends of its 95% interval. Generators without a row of their own
share the last one.
"""

import json
import re
import sys
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCORES = HERE / "scores.json"
PAGE = HERE.parent / "index.html"
DATASETS = ("aalto", "keyrecs")
LEFT = 0.45  # Where the chart starts. It ends at 1.
_LINE = re.compile(r"(\w+)\s+(\S+?)\s*(\d\.\d{3}) \[(\d\.\d{3}), (\d\.\d{3})\]")


def update(scores: dict, output: str) -> None:
    generators = {entry["id"]: entry for entry in scores["generators"]}
    for dataset, name, *numbers in _LINE.findall(output):
        if name not in generators:
            print(f"{name} is not in scores.json, so it was left out.")
            continue
        generators[name][dataset] = [float(number) for number in numbers]


def rounded(score: float) -> str:
    return f"{score:.2f}"  # As in the README.


def link(entry: dict) -> str:
    name = escape(entry["name"])
    return f'<a href="{entry["url"]}">{name}</a>' if "url" in entry else name


def chart(entry: dict) -> str:
    marks = []
    for dataset in DATASETS:
        at, low, high = ((x - LEFT) / (1 - LEFT) * 100 for x in entry[dataset])
        marks.append(
            f'<i class="range {dataset}" style="--from:{low:.1f}%;--to:{high:.1f}%"></i>'
            f'<i class="mark {dataset}" style="--at:{at:.1f}%"></i>'
        )
    return f'<div class="chart" aria-hidden="true">{"".join(marks)}</div>'


def row(label: str, entry: dict, kind: str) -> str:
    cells = "".join(f"<td>{rounded(entry[dataset][0])}</td>" for dataset in DATASETS)
    return (
        f'      <tr{f" class={kind}" if kind else ""}><th scope="row">{label}</th>'
        f"<td>{chart(entry)}</td>{cells}</tr>"
    )


def rows(generators: list[dict]) -> str:
    lines, rest = [], []
    for entry in generators:
        if entry.get("grouped"):
            rest.append(entry)
            continue
        note = f" <small>{escape(entry['note'])}</small>" if "note" in entry else ""
        lines.append(row(link(entry) + note, entry, entry.get("kind", "")))
    if rest:
        rest.sort(key=lambda entry: entry["name"].lower())
        names = ", ".join(map(link, rest))
        lowest = min(entry[dataset][0] for entry in rest for dataset in DATASETS)
        label = f"{len(rest)} others, all {lowest:.3f} or higher <small>{names}</small>"
        together = {
            dataset: [
                min(entry[dataset][0] for entry in rest),
                min(entry[dataset][1] for entry in rest),
                max(entry[dataset][2] for entry in rest),
            ]
            for dataset in DATASETS
        }
        lines.append(row(label, together, "others"))
    return "\n" + "\n".join(lines) + "\n    "


def main() -> None:
    scores = json.loads(SCORES.read_text())
    if len(sys.argv) > 1:
        update(scores, Path(sys.argv[1]).read_text())
        text = json.dumps(scores, indent=2, ensure_ascii=False)
        text = re.sub(
            r"\[\s+([\d.]+),\s+([\d.]+),\s+([\d.]+)\s+\]", r"[\1, \2, \3]", text
        )
        SCORES.write_text(text + "\n")

    values = {"scores": rows(scores["generators"])}
    for entry in scores["generators"]:
        for dataset in DATASETS:
            values[f"{entry['id']}.{dataset}"] = rounded(entry[dataset][0])
    for name in ("real_keyrecs_vs_aalto", "new_people_and_text"):
        values[name] = rounded(scores[name])
    for name, score in scores["neural"].items():
        values[f"neural.{name}"] = rounded(score)

    def fill(match: re.Match) -> str:
        name = match[1]
        if name not in values:  # Belongs to prerender.mjs.
            return match[0]
        return f"<!-- {name} -->{values[name]}<!-- /{name} -->"

    page = PAGE.read_text()
    PAGE.write_text(
        re.sub(r"<!-- (\S+) -->.*?<!-- /\1 -->", fill, page, flags=re.DOTALL)
    )


if __name__ == "__main__":
    main()
