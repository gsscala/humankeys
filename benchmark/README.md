# Benchmark

Measures how easily a classifier tells generated typing from real typing. Everything is
written to `benchmark/work/`. Run the commands from the repository root.

1. Download the recordings. Aalto is 1.6 GB and free for non-commercial use with
   attribution:

   ```console
   mkdir -p benchmark/work
   curl -Lo benchmark/work/free-text.csv "https://zenodo.org/records/7886743/files/free-text.csv?download=1"
   curl -Lo benchmark/work/Keystrokes.zip "https://userinterfaces.aalto.fi/136Mkeystrokes/data/Keystrokes.zip"
   ```

2. Choose the typing to imitate:

   ```console
   uv run benchmark/prepare.py keyrecs benchmark/work/free-text.csv
   uv run benchmark/prepare.py aalto benchmark/work/Keystrokes.zip
   ```

3. Download the other generators at pinned versions (needs git and npm, and cargo for
   clack) and their dependencies:

   ```console
   python benchmark/fetch_rivals.py
   uv venv benchmark/work/env
   uv pip install -p benchmark/work/env -r benchmark/requirements.txt
   ```

4. Run generators, listed in [`generators.py`](generators.py). The sandbox needs Linux and
   [bubblewrap](https://github.com/containers/bubblewrap). It keeps third-party code off
   the network and away from your files.

   ```console
   benchmark/sandbox.sh humankeys aalto
   benchmark/sandbox.sh CloakBrowser aalto
   ```

5. Score them. `human` stands for other real people and is the score to aim for:

   ```console
   uv run benchmark/score.py aalto human humankeys CloakBrowser
   ```

   `--match-speed` corrects the average speed of every text first. For the neural network,
   which takes a few minutes per generator:

   ```console
   uv run --with torch benchmark/score.py keyrecs humankeys --neural
   ```

Scores move by about 0.02 when a generator is run with another seed.

## What is compared

The detector sees when each character was pressed and released, to the millisecond. It
doesn't see Shift or Backspace, because some tools don't press them. The real passages were
typed without corrections, so typos are switched off wherever a tool allows it. The notes in
`generators.py` say what each tool was told and which ones kept their typos.

Everybody in KeyRecs copied the same two texts, so the people tested typed sentences that
are also in the library. `unseen_text.py` checks how much that helps. It builds libraries
from the first text and imitates other people typing the second:

```console
uv run benchmark/unseen_text.py benchmark/work/free-text.csv
```

## Adding a generator

Write a function in `generators.py` decorated with `@generator("name")`. It takes the name
of the dataset and returns a callable that maps a task (`text`, `wpm`, `user`) to rows of
`[key, down, up]` in seconds. Libraries that press keys themselves can be recorded with
`Keyboard`. Pin the source in `rivals.json`.

## Rebuilding the library

```console
uv run benchmark/build_library.py benchmark/work/free-text.csv
```

This reproduces the recordings in `typing.bin` exactly. The average times per pair of keys
can differ slightly, because the file keeps those from before late key releases were
removed in 0.1.1. A quarter of the participants are left out of it and used only for the
benchmark.

## Notes on the comparison

ksdsld is written in C#, so we ported its method to Python. Some tools can't be told a speed.
Correcting everyone's average speed changed no score by more than 0.02. All texts were
English and typed without typos.
