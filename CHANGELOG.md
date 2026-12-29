# Changelog

## 0.1.2

- Updated the README. The code is the same as in 0.1.1.

## 0.1.1

- Keys are no longer held for seconds at a time. In about one of 400 recorded keystrokes,
  the release had been recorded too late. In a sentence of 49 characters, that showed up 6%
  of the time.
- Results for a given seed can differ from 0.1.0.

## 0.1.0

First release.

- `generate` turns text into key presses and releases, including Shift, Enter, and Tab.
- `typos` adds recorded mistakes and their corrections.
- `choose_person` keeps one person's style for a whole session.
- The benchmark compares humankeys with 21 other tools.
