import json
import random
import statistics
from itertools import pairwise

import pytest
from update_golden import GOLDEN_PATH, type_case

import humankeys
from humankeys.keyboard import base_key, needs_shift
from humankeys.library import load_library

TEXT = """\
Dear Ms. O'Brien, (PLEASE READ!)
\tWe'll need 24 boxes @ $3.50 each -- see "Terms & Conditions" for more.
The little bookkeeper keeps all successful accounts in one book, as usual.
"""


def replay(typing):
    """Type the events on a simulated US keyboard and return what appears."""
    pressed = set()
    screen = []
    now = 0.0
    for time, action, key in typing.events():
        assert time >= now
        now = time
        if action == "up":
            pressed.remove(base_key(key))
            continue
        assert base_key(key) not in pressed
        pressed.add(base_key(key))
        if key == "Backspace":
            screen.pop()
        elif key != "Shift":
            character = {"Enter": "\n", "Tab": "\t"}.get(key, key)
            assert needs_shift(character) == (base_key("Shift") in pressed)
            screen.append(character)
    assert not pressed
    return "".join(screen)


@pytest.mark.parametrize("typos", [0, 1, 10])
@pytest.mark.parametrize("wpm", [None, 15, 60, 160])
def test_types_the_text(wpm, typos):
    for seed in range(10):
        typing = humankeys.generate(TEXT, wpm=wpm, typos=typos, rng=random.Random(seed))
        assert replay(typing) == TEXT


def test_no_key_is_held_for_ages():
    for person in load_library():
        assert max(person.holds) <= 0.5
        assert max(sum(chord) for chord in person.shifts) <= 1
        assert all(max(slip.holds) <= 0.5 for slip in person.slips)
    for seed in range(300):
        typing = humankeys.generate("See you at 7?", wpm=80, rng=random.Random(seed))
        assert all(up - down < 1.5 for _, down, up in typing)


@pytest.mark.parametrize(
    "text", ["", "a", "A", " ", "\n", "aa", "AA", "É", "日本語", "🙂"]
)
def test_short_and_unusual_texts(text):
    typing = humankeys.generate(text, typos=5, rng=random.Random(0))
    assert replay(typing) == text
    assert (typing.duration > 0) == bool(text)
    assert not typing or typing[0].down == 0


def test_every_person_can_type():
    for person in load_library():
        typing = humankeys.generate(TEXT, person=person, typos=3, rng=random.Random(0))
        assert replay(typing) == TEXT


@pytest.mark.parametrize("wpm", [30, 60, 100])
def test_keeps_to_the_speed(wpm):
    text = "the quick brown fox jumps over the lazy dog and then sits down again " * 4
    speeds = [
        12
        * len(text)
        / humankeys.generate(text, wpm=wpm, rng=random.Random(i)).duration
        for i in range(40)
    ]
    assert statistics.median(speeds) == pytest.approx(wpm, rel=0.12)


def test_repeats_with_the_same_seed():
    first, second = (
        humankeys.generate(TEXT, typos=1, rng=random.Random(7)) for _ in range(2)
    )
    assert first == second


def test_keys_overlap_like_in_real_typing():
    typing = humankeys.generate(TEXT.lower(), wpm=90, rng=random.Random(1))
    assert any(a.up > b.down for a, b in pairwise(typing))


def test_typos_are_corrected_at_the_rate_asked_for():
    person = humankeys.choose_person(60, rng=random.Random(1))
    text = "some people make a lot of mistakes while others hardly make any " * 60
    episodes = []
    for typos in (0, 1, 3):
        typing = humankeys.generate(
            text, person=person, typos=typos, rng=random.Random(2)
        )
        keys = [stroke.key for stroke in typing]
        episodes.append(sum(a != "Backspace" == b for a, b in pairwise(keys)))
    assert episodes[0] == 0
    assert episodes[1] == pytest.approx(len(text) * person.slip_rate, rel=0.35)
    assert episodes[2] == pytest.approx(3 * episodes[1], rel=0.35)


def test_chooses_people_of_about_the_right_speed():
    rng = random.Random(0)
    slow = [humankeys.choose_person(35, rng=rng).wpm for _ in range(50)]
    fast = [humankeys.choose_person(80, rng=rng).wpm for _ in range(50)]
    assert statistics.median(slow) == pytest.approx(35, rel=0.1)
    assert statistics.median(fast) == pytest.approx(80, rel=0.1)


@pytest.mark.parametrize("arguments", [{"wpm": 0}, {"wpm": -5}, {"typos": -1}])
def test_rejects_impossible_settings(arguments):
    with pytest.raises(ValueError):
        humankeys.generate("text", **arguments)


def test_output_has_not_changed():
    for case in json.loads(GOLDEN_PATH.read_text()):
        for ours, recorded in zip(type_case(case), case["typing"], strict=True):
            assert ours[0] == recorded[0]
            assert ours[1:] == pytest.approx(recorded[1:], abs=1e-5)
