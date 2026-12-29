import pytest

from humankeys.keyboard import base_key, needs_shift, relation


@pytest.mark.parametrize(
    ("character", "key", "shift"),
    [
        ("a", "a", False),
        ("A", "a", True),
        ("?", "/", True),
        ("7", "7", False),
        ("É", "é", False),
    ],
)
def test_finds_the_key_of_a_character(character, key, shift):
    assert base_key(character) == key
    assert needs_shift(character) == shift


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("l", "l", "repeat"),
        ("d", "e", "finger"),
        ("a", "s", "hand"),
        ("t", "h", "alternate"),
        (" ", "t", "space-letter"),
        ("t", " ", "letter-space"),
    ],
)
def test_describes_how_the_hands_move(first, second, expected):
    assert relation(first, second) == expected
