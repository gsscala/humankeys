# humankeys

[![Tests](https://github.com/gsscala/humankeys/actions/workflows/test.yml/badge.svg)](https://github.com/gsscala/humankeys/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/humankeys)](https://pypi.org/project/humankeys/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/gsscala/humankeys/blob/main/pyproject.toml)
[![License: MIT](https://img.shields.io/badge/code-MIT-blue)](https://github.com/gsscala/humankeys/blob/main/LICENSE)

humankeys turns text into key presses that are timed like a person typed them. It pieces
them together from recordings of real typing, so keys overlap, common letter pairs come out
faster, and typos can be made and corrected. It is pure Python, has no dependencies, and
takes about 0.15 milliseconds per key.

[Website and live demo](https://humankeys.gsscala.com) |
[Benchmark](https://github.com/gsscala/humankeys/tree/main/benchmark) |
[Changelog](https://github.com/gsscala/humankeys/blob/main/CHANGELOG.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/gsscala/humankeys/main/docs/typing-dark.svg">
  <img alt="The first six seconds of one sentence typed by a real person, humankeys, Myuri, CloakBrowser, Pydoll, and emunium. Bars show how long each key is held. The person and humankeys type in bursts with overlapping keys. Pydoll never overlaps keys and emunium does not hold them." src="https://raw.githubusercontent.com/gsscala/humankeys/main/docs/typing-light.svg">
</picture>

*The same sentence typed by a real person and five generators. Each bar is a key being held
down. The sentence was picked at random.*

## Quick start

```console
pip install humankeys
```

```python
from humankeys import generate

typing = generate("Hello, World!", wpm=70)
for time, action, key in typing.events():
    ...  # 0.0 "down" "Shift", then "H", and so on
```

humankeys only computes the timing. To press real keys, use
[humanhands](https://github.com/gsscala/humanhands), which is built on it, or pass the
events to any automation library.

## Comparison with other generators

We trained classifiers to tell generated typing from real typing and tested them on people
they had not seen. The score is the ROC AUC of the better classifier, so lower is better:
at 0.50 it is guessing, and at 1.00 it is always right.

| Generator | Approach | Keys overlap | Aalto | KeyRecs |
| --- | --- | :---: | ---: | ---: |
| *Another real person* | | *yes* | *0.50* | *0.60* |
| **humankeys** | Recorded typing | yes | **0.84** | **0.69** |
| [human-input](https://github.com/gsscala/human-input) 0.2.0 | Log-normal delays, personas | yes | 0.98 | 0.99 |
| [ksdsld](https://github.com/lsia/ksdsld), per-session offset | Histograms of real timings | yes | 0.99 | 0.98 |
| [humantype](https://github.com/namaygupta/humantype) | Planning and motor model | yes | 0.99 | 0.99 |
| [Myuri](https://github.com/JWriter20/Myuri), used by Camoufox | Log-normal delays per key pair | yes | 0.99 | 0.99 |
| [CloakBrowser](https://github.com/CloakHQ/CloakBrowser) | Log-normal delays, letter pairs | yes | 0.99 | 0.99 |
| ksdsld, no offset | Histograms of real timings | yes | 1.00 | 0.99 |
| [typingnorm](https://github.com/gba3124/typingnorm) | Log-normal delays | yes | 1.00 | 1.00 |
| [definitely-not-a-robot](https://github.com/dougwithseismic/npm-definitely-not-a-robot) | Log-normal delays | no | 1.00 | 1.00 |
| [human-kinematics](https://github.com/konradschrein-star/human-kinematics) | Log-normal delays, pink noise | yes | 1.00 | 1.00 |
| [humaninput](https://github.com/towa0/humaninput) | Log-normal delays | yes | 1.00 | 1.00 |
| [nothingtoseehere](https://github.com/Super-44/nothingtoseehere) | Gaussian delays | no | 1.00 | 1.00 |
| [human-input](https://github.com/Purgso/human-input) 0.1.0 | Log-normal delays per key | yes | 1.00 | 1.00 |
| [Pydoll](https://github.com/autoscrape-labs/pydoll) | Uniform random delays | no | 1.00 | 1.00 |
| [Hero](https://github.com/ulixee/hero) | Uniform random delays | no | 1.00 | 1.00 |
| [cloakbrowser-human](https://github.com/evelaa123/cloakbrowser-human) | Uniform random delays | no | 1.00 | 1.00 |
| [bumblebee](https://github.com/arpan404/bumblebee) | Key distance with jitter | no | 1.00 | 1.00 |
| [puppeteer-humanize](https://github.com/force-adverse/puppeteer-humanize) | Uniform random delays | no | 1.00 | 1.00 |
| [HumanTyping](https://github.com/Lax3n/HumanTyping) | Markov rules, Gaussian delays | no | 1.00 | 1.00 |
| [emunium](https://github.com/DedInc/emunium) | Log-normal delays | no | 1.00 | 1.00 |
| [humanjs](https://github.com/totigm/humanjs) | Uniform jitter, pauses | no | 1.00 | 1.00 |
| [typerr](https://github.com/Prentk1/typerr) | Fitts's law key distances | no | 1.00 | 1.00 |
| [clack](https://github.com/ThisWasAryan/clack) | Log-normal delays, states | no | 1.00 | 1.00 |
| [human-keyboard](https://github.com/luishacm/human-keyboard) | Key distance multipliers | no | 1.00 | 1.00 |

Every generator typed the same 1,000 sentences from Aalto and 856 excerpts from KeyRecs, at
the versions pinned in [`rivals.json`](https://github.com/gsscala/humankeys/blob/main/benchmark/rivals.json). Tools with a
speed setting were told how fast the real person typed.

Some context for reading the table:

- The Aalto column is the neutral test. It has 500 people from
  [another study](https://userinterfaces.aalto.fi/136Mkeystrokes/) that humankeys has never
  seen. They hold keys for less time and hesitate more between words than the people in
  our library. The same test separates real people of the two studies with a score of 0.89.
- The KeyRecs column favors humankeys. The 25 people tested are not in its library, but
  they copied the same two texts. With new people and a new text, humankeys scored 0.59 on
  average. That is a separate test, so don't compare it with the table.
- humankeys is still easier to spot than another person. A detector that sees pages of
  typing would do better than one that sees a single sentence.
- Some tools can't be told a speed. Correcting everyone's average speed changed no
  generator's score by more than 0.02.
- A neural network that reads the typing key by key gives the same picture. On Aalto and
  KeyRecs it scored 0.80 and 0.65 for humankeys, 0.51 and 0.53 for another person, and at
  least 0.97 and 0.93 for the five other generators we tried.
- Everything was copied English text without typos. We didn't test typos, other languages,
  or commercial bot detection.
- ksdsld is written in C#, so we ported its method to Python.

You can [rerun all of this or add a generator](https://github.com/gsscala/humankeys/tree/main/benchmark).

## Usage

### The same person every time

By default, each call picks somebody who types at about the speed you ask for. For a whole
session, choose one person and keep them:

```python
from humankeys import choose_person, generate

person = choose_person(65)
first = generate("Hi Anna,", person=person)
second = generate("thanks for the photos!", person=person)
```

People differ in more than speed: how long they hold keys, how they use Shift, and how
often they mistype. Without `wpm`, they type at their own pace.

### Typos

`typos=1` makes the person mistype as often as they did when recorded, which is
between once every ten characters and once every 270. `typos=0.5` halves that. The text always comes out
right in the end.

```python
typing = generate("See you on Thursday.", person=person, typos=1)
```

Typos are taken from recordings along with their correction: what was typed instead, how
long it took to notice, and the rhythm of the Backspace presses.

### Parameters

| Parameter | Default | Meaning |
| --- | --- | --- |
| `text` | | What to type |
| `wpm` | the person's own | Words per minute, counting five characters as a word |
| `person` | picked by `wpm` | Who types, from `choose_person` |
| `typos` | `0.0` | How often to mistype, relative to the person's habit |
| `variability` | `1.0` | How far to stray from the recorded times; 0 is not at all |
| `rng` | shared | A `random.Random` to draw from; seed it for repeatable results |

### The result

`generate` returns a `Typing`, a list of `Keystroke(key, down, up)` in the order the keys
are pressed, with times in seconds. `events()` gives separate presses and releases as
`(time, action, key)`, and `duration` is the total time.

A key is the character it types or one of `"Shift"`, `"Backspace"`, `"Enter"`, and `"Tab"`.
Characters that aren't on a US keyboard are passed through as they are, timed like other
rare keys.

## How it works

The package contains 354,122 keystrokes by 74 people, and 12,346 typos they corrected. For
each request it picks one person and walks through your text. For every pair of keys it
looks up where that person typed the same pair and chooses one, preferring places where the
neighboring keys, the pace, and the length of holds also match. When it can, it goes on
with whatever the person typed next. This is
[unit selection](https://en.wikipedia.org/wiki/Speech_synthesis#Unit_selection_synthesis),
which speech synthesizers use to build sentences out of recorded speech.

If the person rarely typed a pair, it borrows a similar movement, such as another pair of
keys on alternating hands, and corrects for how long the two pairs usually take. Finally,
the times are scaled to the speed you asked for and varied slightly.

## Limits

- Everybody in the library was copying a text. People who are thinking about what to write
  pause more.
- The recordings are in English on a QWERTY layout. Other languages work, but their
  letter pairs are less familiar to the people recorded.
- The slowest person types 28 words per minute and the fastest 101. Speeds beyond that are
  stretched from the nearest person.
- Keyboard shortcuts and navigation keys are not covered.

## Related

[humanpath](https://github.com/gsscala/humanpath) does the same for mouse movements and
scrolling.

## Contributing

Bug reports and new generators for the benchmark are welcome. See
[CONTRIBUTING.md](https://github.com/gsscala/humankeys/blob/main/CONTRIBUTING.md).

## License

The code is under the [MIT license](https://github.com/gsscala/humankeys/blob/main/LICENSE). The recordings in `typing.bin`
are adapted from Dias, Vitorino, Maia, Sousa, and Praça,
[KeyRecs: Keystroke Dynamics Dataset](https://zenodo.org/records/7886743), under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See
[NOTICE](https://github.com/gsscala/humankeys/blob/main/NOTICE).

The Aalto recordings are used only for testing and are not included. They are from Dhakal,
Feit, Kristensson, and Oulasvirta,
[Observations on Typing from 136 Million Keystrokes](https://doi.org/10.1145/3173574.3174220),
CHI 2018.
