"""Shared temporal model and its one-hop endpoint graph extension."""

from pathlib import Path

import numpy as np
import torch
from safetensors.torch import save_file
from torch import nn

from geomind.io import staged
from geomind.traffic.features import STEPS, Design, Panel
from geomind.traffic.prepare import TRAIN


class LinkNet(nn.Module):
    def __init__(self, matrix: np.ndarray, graph: bool, hidden: int = 16):
        super().__init__()
        self.graph = graph
        self.register_buffer("w", torch.as_tensor(matrix, dtype=torch.float32))
        self.project = nn.Linear(7, hidden)
        if graph:
            self.message = nn.Linear(hidden, hidden, bias=False)
        self.temporal = nn.LSTM(hidden, hidden, batch_first=True)
        self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.SiLU(), nn.Linear(hidden, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # Batch, history step, sensor, feature.
        b, s, n, _ = x.shape
        h = self.project(x)
        if self.graph:
            h = h + self.message(self.w @ h)
        sequence = torch.tanh(h).transpose(1, 2).reshape(b * n, s, -1)
        _, (last, _) = self.temporal(sequence)
        return self.head(last[-1]).reshape(b, n)


def inputs(x: np.ndarray, steps: int = STEPS) -> torch.Tensor:
    if steps < 1 or x.ndim != 3:
        raise ValueError("Expected time × link × feature input")
    data = torch.from_numpy(np.pad(x, ((steps - 1, 0), (0, 0), (0, 0))))
    return data.unfold(0, steps, 1).movedim(-1, 1)


def predict(model: LinkNet, x: torch.Tensor, batch: int = 48) -> np.ndarray:
    model.eval()
    with torch.inference_mode():
        return torch.cat([model(part) for part in x.split(batch)], dim=0).numpy()


def train(
    p: Panel,
    d: Design,
    graph: bool,
    file: Path,
    threads: int = 2,
    epochs: int = 8,
    cut: int = TRAIN,
) -> tuple[np.ndarray, dict]:
    seed = 42
    torch.set_num_threads(threads)
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    model = LinkNet(p.matrix, graph)
    x = inputs(d.temporal)
    y = torch.from_numpy(d.target(p))
    mask = torch.from_numpy(d.valid)
    train_times = np.flatnonzero(d.valid[:cut].any(axis=1))
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.006, weight_decay=0.0001)
    loss = nn.SmoothL1Loss(beta=0.10)
    trace = []
    for _ in range(epochs):
        model.train()
        rng.shuffle(train_times)
        total = 0.0
        for i in range(0, len(train_times), 24):
            batch = train_times[i : i + 24]
            take = mask[batch]
            optimizer.zero_grad(set_to_none=True)
            error = loss(model(x[batch])[take], y[batch][take])
            error.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            total += float(error.detach()) * int(take.sum())
        trace.append(total / int(mask[:cut].sum()))
    with staged(file) as tmp:
        save_file(model.state_dict(), str(tmp))
    return d.restore(predict(model, x)), {
        "network": "GCN-LSTM" if graph else "LSTM",
        "parameters": sum(v.numel() for v in model.parameters()),
        "steps": STEPS,
        "seed": seed,
        "epochs": epochs,
        "train_loss": trace,
        "loss": "Smooth L1 log change, beta 0.10",
        "device": "cpu",
        "threads": threads,
        "torch": torch.__version__,
    }
