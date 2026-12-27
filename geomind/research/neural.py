"""Compact PyTorch/PyG comparison models with a common causal input and output contract."""

from typing import Any

import numpy as np
import torch
from torch import Tensor, nn
from torch.nn import functional as F
from torch_geometric.nn import DenseGATConv, DenseGCNConv, DenseGraphConv

from geomind.research.graph import Relations
from geomind.research.windows import LENGTH

TEMPORAL = ("lstm", "gru", "tcn", "tft", "nbeats")
SPATIAL = ("gcn", "gat", "stgcn", "dcrnn")
ARCHITECTURES = TEMPORAL + SPATIAL


class CausalBlock(nn.Module):
    """Left-padded temporal convolution with gated residual updates."""

    def __init__(self, width: int, dilation: int, dropout: float):
        super().__init__()
        self.left = 2 * dilation
        self.conv = nn.Conv1d(width, width * 2, kernel_size=3, dilation=dilation)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: Tensor) -> Tensor:
        return x + self.drop(F.glu(self.conv(F.pad(x, (self.left, 0))), dim=1))


class DiffusionGRU(nn.Module):
    """One-step bidirectional diffusion in reset, update and candidate maps."""

    def __init__(self, width: int):
        super().__init__()
        self.width = width
        self.gates = nn.Linear(3 * (width + 4), 2 * width)
        self.candidate = nn.Linear(3 * (width + 4), width)

    def forward(self, x: Tensor, forward: Tensor, reverse: Tensor) -> Tensor:
        h = x.new_zeros(x.shape[0], x.shape[1], self.width)

        def diffuse(v: Tensor) -> Tensor:
            return torch.cat([v, forward @ v, reverse @ v], dim=-1)

        for value in x.unbind(2):
            reset, update = torch.sigmoid(self.gates(diffuse(torch.cat([value, h], dim=-1)))).chunk(
                2, dim=-1
            )
            y = torch.tanh(self.candidate(diffuse(torch.cat([value, reset * h], dim=-1))))
            h = update * h + (1 - update) * y
        return h


class NBeats(nn.Module):
    """Generic fully connected stacks with explicit backcast subtraction."""

    def __init__(self, width: int):
        super().__init__()
        inp = LENGTH * 4
        self.blocks = nn.ModuleList(
            nn.Sequential(
                nn.Linear(inp, 2 * width),
                nn.ReLU(),
                nn.Linear(2 * width, 2 * width),
                nn.ReLU(),
                nn.Linear(2 * width, inp + width),
            )
            for _ in range(3)
        )
        self.width = width

    def forward(self, x: Tensor) -> Tensor:
        remaining = x.flatten(-2)
        total = x.new_zeros(*remaining.shape[:-1], self.width)
        for block in self.blocks:
            backcast, forecast = block(remaining).split([remaining.size(-1), self.width], dim=-1)
            remaining = remaining - backcast
            total = total + forecast
        return total


class GatedResidual(nn.Module):
    def __init__(self, w: int):
        super().__init__()
        self.transform = nn.Sequential(nn.Linear(w, w), nn.ELU(), nn.Linear(w, 2 * w), nn.GLU())
        self.norm = nn.LayerNorm(w)

    def forward(self, x: Tensor) -> Tensor:
        return self.norm(x + self.transform(x))


class Fusion(nn.Module):
    """Reduced temporal fusion encoder for fixed, already-known horizons."""

    def __init__(self, w: int, dropout: float):
        super().__init__()
        self.choose = nn.Linear(4 + w, 4)
        self.projections = nn.ModuleList([nn.Linear(1, w) for _ in range(4)])
        self.lstm = nn.LSTM(w, w, batch_first=True)
        self.enrich = GatedResidual(w)
        self.horizons = nn.Embedding(3, w)
        self.attend = nn.MultiheadAttention(w, num_heads=2, dropout=dropout, batch_first=True)
        self.out = GatedResidual(w)

    def forward(self, x: Tensor, context: Tensor) -> Tensor:
        enriched = context[:, None, :].expand(-1, x.size(1), -1)
        weights = F.softmax(self.choose(torch.cat([x, enriched], -1)), dim=-1)
        projected = torch.stack(
            [layer(x[..., i : i + 1]) for i, layer in enumerate(self.projections)], dim=-2
        )
        inputs = (weights.unsqueeze(-1) * projected).sum(-2)
        memory, _ = self.lstm(inputs)
        memory = self.enrich(memory + enriched + inputs)
        query = self.horizons.weight[None] + context[:, None] + memory[:, -1:]
        # The decoder attends only to history; no ground-truth decoder inputs.
        attended, _ = self.attend(query, memory, memory, need_weights=False)
        return self.out(attended + query)


class Forecaster(nn.Module):
    """Forecast three nonnegative counts per zone with a shared seasonal skip.

    The no-graph ablation preserves parameter dimensions and a learned local
    transformation. It changes the supports to identity instead of deleting layers.
    """

    def __init__(
        self,
        architecture: str,
        graph: Relations,
        context_dim: int,
        width: int = 16,
        dropout: float = 0.1,
        connected: bool = True,
    ):
        super().__init__()
        if architecture not in ARCHITECTURES or width < 4 or width % 2:
            raise ValueError("Unknown architecture or invalid even width")
        graph.validate()
        self.arch = architecture
        self.n = len(graph.ids)
        self.width = width
        self.connected = connected
        self.node = nn.Embedding(self.n, width)
        self.context = nn.Linear(context_dim, width)
        self.drop = nn.Dropout(dropout)
        self.norm = nn.LayerNorm(width)
        self.output = nn.Linear(width, 3 if architecture != "tft" else 1)
        nn.init.normal_(self.output.weight, std=0.02)
        nn.init.zeros_(self.output.bias)
        self.temporal: Any
        self.spatial: Any
        if architecture in ("tcn", "stgcn"):
            self.temporal = nn.Sequential(
                nn.Conv1d(4, width, 1),
                CausalBlock(width, 1, dropout),
                CausalBlock(width, 2, dropout),
                CausalBlock(width, 4, dropout),
            )
        elif architecture in ("lstm", "gru"):
            encoder = nn.LSTM if architecture == "lstm" else nn.GRU
            self.temporal = encoder(4, width, batch_first=True)
        elif architecture == "tft":
            self.temporal = Fusion(width, dropout)
        elif architecture == "nbeats":
            self.temporal = NBeats(width)
        elif architecture == "dcrnn":
            self.temporal = DiffusionGRU(width)
        else:
            self.temporal = nn.Linear(LENGTH * 4, width)
        if architecture in SPATIAL:
            eye = np.eye(self.n, dtype="f")
            for name, a in (("outbound", graph.outbound), ("inbound", graph.inbound)):
                self.register_buffer(
                    name, torch.as_tensor(a if connected else eye), persistent=False
                )
            if architecture != "dcrnn":
                # One set of learnable relation weights shared across times.
                static = np.stack([graph.queen, graph.distance, graph.outbound, graph.inbound])
                self.register_buffer("static_graphs", torch.from_numpy(static), persistent=False)
                self.register_buffer("timed", torch.from_numpy(graph.periodic), persistent=False)
                self.register_buffer("identity", torch.from_numpy(eye), persistent=False)
                self.mix = nn.Parameter(torch.zeros(5))
                if architecture == "gat":
                    self.spatial = DenseGATConv(width, width // 2, heads=2, dropout=dropout)
                elif architecture == "gcn":
                    self.spatial = DenseGCNConv(width, width)
                else:
                    self.spatial = DenseGraphConv(width, width, aggr="add")
                    self.refine = nn.Sequential(
                        nn.Linear(width, 2 * width), nn.GLU(), nn.Linear(width, width)
                    )

    def support(self, band: Tensor) -> Tensor:
        if not self.connected:
            return self.identity.unsqueeze(0)
        w = self.mix.softmax(dim=0)
        static = (self.static_graphs * w[:4, None, None]).sum(0)
        return static.unsqueeze(0) + w[-1] * self.timed.index_select(0, band)

    def forward(self, history: Tensor, context: Tensor, prior: Tensor, band: Tensor) -> Tensor:
        b, n, t, c = history.shape
        if n != self.n or t != LENGTH or c != 4 or prior.shape != (b, n, 3):
            raise ValueError("Unexpected time, node or feature shape")
        emb = self.context(context) + self.node.weight.unsqueeze(0)
        seq = history.reshape(b * n, t, c)
        if self.arch == "tft":
            fusion = self.temporal(seq, emb.reshape(b * n, -1))
            delta = self.output(self.drop(fusion)).reshape(b, n, 3)
        else:
            if self.arch in ("gru", "lstm"):
                signal = self.temporal(seq)[0][:, -1].reshape(b, n, -1)
            elif self.arch in ("tcn", "stgcn"):
                signal = self.temporal(seq.transpose(1, 2))[:, :, -1].reshape(b, n, -1)
            elif self.arch == "dcrnn":
                signal = self.temporal(history, self.outbound, self.inbound)
            elif self.arch == "nbeats":
                signal = self.temporal(history)
            else:
                signal = self.temporal(history.flatten(-2))
            state = self.norm(signal + emb)
            if self.arch in ("stgcn", "gcn", "gat"):
                adj = self.support(band)
                message = self.spatial(state, adj)
                state = self.norm(state + self.drop(F.silu(message)))
                if self.arch == "stgcn":
                    state = state + self.drop(self.refine(state))
            delta = self.output(self.drop(state))
        # Residual multiplicative count link. A small floor lets zero priors recover.
        return (prior + 0.35) * torch.exp(delta.clamp(-7, 4))
