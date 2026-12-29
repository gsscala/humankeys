"""A recurrent network that reads typing key by key, as a second detector.

It sees every press, hold, and the keys involved, so it can find patterns that the
summary features of ``timing.py`` miss.
"""

from __future__ import annotations

import numpy as np
import torch
from sklearn.model_selection import GroupKFold
from timing import characters
from torch import nn

from humankeys.keyboard import base_key, relation

_KEYS = "abcdefghijklmnopqrstuvwxyz .,'-?"
_KINDS = ("repeat", "finger", "hand", "alternate", "space-letter", "letter-space")
LENGTH = 80


def encode(recording) -> np.ndarray:
    text, down, up = characters(recording)
    text, down, up = text[:LENGTH], down[:LENGTH], up[:LENGTH]
    hold = np.log(np.clip(up - down, 0.001, 5)) + 2.3
    gap = np.log(np.clip(np.diff(down, prepend=down[0] - 0.15), 0.001, 10)) + 1.8
    flight = np.clip(down[1:] - up[:-1], -0.5, 1.0) * 3
    rows = np.zeros((LENGTH, 4 + len(_KEYS) + len(_KINDS)), np.float32)
    count = len(text)
    rows[:count, 0], rows[:count, 1] = hold, gap
    rows[1:count, 2] = flight
    rows[:count, 3] = 1
    for index, character in enumerate(text):
        key = base_key(character)
        rows[index, 4 + (_KEYS.index(key) if key in _KEYS else len(_KEYS) - 1)] = 1
        if index:
            kind = relation(base_key(text[index - 1]), key)
            if kind in _KINDS:
                rows[index, 4 + len(_KEYS) + _KINDS.index(kind)] = 1
    return rows


class _Detector(nn.Module):
    def __init__(self, inputs: int) -> None:
        super().__init__()
        self.local = nn.Conv1d(inputs, 48, 5, padding=2)
        self.reader = nn.GRU(48, 48, batch_first=True, bidirectional=True)
        self.drop = nn.Dropout(0.3)
        self.decide = nn.Linear(192, 1)

    def forward(self, rows):
        mask = rows[:, :, 3:4]
        local = torch.relu(self.local(rows.transpose(1, 2))).transpose(1, 2)
        states = self.reader(self.drop(local))[0] * mask
        mean = states.sum(1) / mask.sum(1)
        peak = (states - 9 * (1 - mask)).max(1).values
        return self.decide(self.drop(torch.cat([mean, peak], 1)))[:, 0]


def neural_scores(real, fake, users, epochs: int = 12) -> np.ndarray:
    """Cross-validated probability of being real, for real and then fake recordings."""
    torch.manual_seed(0)
    data = torch.tensor(np.array([encode(r) for r in [*real, *fake]]))
    label = torch.tensor(np.repeat([1.0, 0.0], len(real)), dtype=torch.float32)
    groups = np.concatenate([users, users])
    scores = np.zeros(len(data))
    folds = GroupKFold(5, shuffle=True, random_state=0)
    for train, test in folds.split(data, label, groups):
        model = _Detector(data.shape[2])
        steps = epochs * (len(train) // 64 + 1)
        optimizer = torch.optim.AdamW(model.parameters(), 3e-3, weight_decay=0.05)
        schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 3e-3, steps)
        for _ in range(epochs):
            for batch in torch.randperm(len(train)).split(64):
                rows = torch.as_tensor(train)[batch]
                loss = nn.functional.binary_cross_entropy_with_logits(
                    model(data[rows]), label[rows]
                )
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
                schedule.step()
        model.eval()
        with torch.no_grad():
            scores[test] = torch.sigmoid(model(data[torch.as_tensor(test)])).numpy()
    return scores
