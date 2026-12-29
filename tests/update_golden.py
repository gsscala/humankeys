"""Rewrite ``golden.json`` after deliberately changing the generated typing.

uv run tests/update_golden.py
"""

import json
from pathlib import Path
from random import Random

from humankeys import generate

GOLDEN_PATH = Path(__file__).with_name("golden.json")


def type_case(case: dict) -> list:
    typing = generate(case["text"], **case["options"], rng=Random(case["seed"]))
    return [[key, round(down, 6), round(up, 6)] for key, down, up in typing]


def main() -> None:
    cases = json.loads(GOLDEN_PATH.read_text())
    for case in cases:
        case["typing"] = type_case(case)
    GOLDEN_PATH.write_text(json.dumps(cases))


if __name__ == "__main__":
    main()
