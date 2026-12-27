"""Small, fully convolutional or transformer backbones for geographically held-out patches.

These models train from scratch on the ten physical channels. No ImageNet weights.
"""

import torch
from torch import Tensor, nn
from torch.nn import functional as F

MODEL_NAMES = ("unet", "deeplabv3plus", "segformer", "siamese")


def resize(x: Tensor, target: Tensor) -> Tensor:
    return F.interpolate(x, size=target.shape[-2:], mode="bilinear", align_corners=False)


def conv(
    inc: int, out: int, k: int = 3, stride: int = 1, dilation: int = 1, groups: int = 1
) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(inc, out, k, stride, (k // 2) * dilation, dilation, groups, bias=False),
        nn.BatchNorm2d(out),
        nn.ReLU(inplace=True),
    )


def double(inc: int, out: int) -> nn.Sequential:
    return nn.Sequential(conv(inc, out), conv(out, out))


class Pyramid(nn.Module):
    def __init__(self, channels: int):
        super().__init__()
        self.layers = nn.ModuleList(
            [double(channels, 12), double(12, 24), double(24, 48), double(48, 72)]
        )

    def forward(self, x: Tensor) -> list[Tensor]:
        levels = []
        for i, layer in enumerate(self.layers):
            if i:
                x = F.max_pool2d(x, 2)
            x = layer(x)
            levels.append(x)
        return levels


class SegmentationHead(nn.Module):
    def __init__(self, classes: int):
        super().__init__()
        self.up = nn.ModuleList([double(72 + 48, 48), double(48 + 24, 24), double(24 + 12, 12)])
        self.logits = nn.Conv2d(12, classes, 1)

    def forward(self, levels: list[Tensor]) -> Tensor:
        x = levels[-1]
        for block, other in zip(self.up, reversed(levels[:-1]), strict=True):
            x = block(torch.cat([resize(x, other), other], 1))
        return self.logits(x)


class UNet(nn.Module):
    def __init__(self, channels: int, classes: int = 3):
        super().__init__()
        self.encoder = Pyramid(channels)
        self.decoder = SegmentationHead(classes)

    def forward(self, x: Tensor) -> Tensor:
        return self.decoder(self.encoder(x))


class Siamese(nn.Module):
    """Symmetric change probability from absolute differences of shared feature maps."""

    def __init__(self, channels: int):
        super().__init__()
        self.channels = channels
        self.encoder = Pyramid(channels)
        self.decoder = SegmentationHead(2)

    def forward(self, pair: Tensor) -> Tensor:
        if pair.shape[1] != 2 * self.channels:
            raise ValueError("Expected both dates in a fixed channel order")
        a, b = pair.split(self.channels, dim=1)
        levels = self.encoder(torch.cat([a, b], 0))
        return self.decoder([torch.abs(x - y) for x, y in (t.chunk(2, dim=0) for t in levels)])


def separable(inc: int, out: int, stride: int = 1, dilation: int = 1) -> nn.Module:
    return nn.Sequential(conv(inc, inc, 3, stride, dilation, groups=inc), conv(inc, out, 1))


class DeepLabV3Plus(nn.Module):
    """Stride-eight encoder, parallel atrous context, image pooling and low-level decoder."""

    def __init__(self, channels: int):
        super().__init__()
        self.low = nn.Sequential(
            conv(channels, 24, stride=2), separable(24, 32, 2), separable(32, 32)
        )
        self.high = nn.Sequential(
            separable(32, 48, 2), separable(48, 72), separable(72, 96, dilation=2)
        )
        self.skip = conv(32, 12, 1)
        self.pool = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Conv2d(96, 24, 1), nn.ReLU())
        self.aspp = nn.ModuleList(
            [conv(96, 24, 1)] + [separable(96, 24, dilation=r) for r in (2, 4, 6)]
        )
        self.fuse = nn.Sequential(conv(5 * 24, 48, 1), nn.Dropout2d(0.1))
        self.decoder = nn.Sequential(separable(60, 48), separable(48, 32), nn.Conv2d(32, 3, 1))

    def forward(self, x: Tensor) -> Tensor:
        a = self.low(x)
        z = self.high(a)
        branches = [layer(z) for layer in self.aspp] + [resize(self.pool(z), z)]
        context = self.fuse(torch.cat(branches, 1))
        decoded = self.decoder(torch.cat([self.skip(a), resize(context, a)], dim=1))
        return resize(decoded, x)


def tokens(x: Tensor) -> Tensor:
    return x.flatten(2).transpose(1, 2)


def spatial(x: Tensor, h: int, w: int) -> Tensor:
    return x.transpose(1, 2).reshape(x.shape[0], -1, h, w)


class MixStage(nn.Module):
    """Overlapping embedding, efficient attention and a depthwise Mix-FFN."""

    def __init__(self, inc: int, out: int, heads: int, reduction: int, first: bool):
        super().__init__()
        self.embed = nn.Conv2d(inc, out, 7 if first else 3, 4 if first else 2, 3 if first else 1)
        self.initial = nn.LayerNorm(out)
        self.norm = nn.LayerNorm(out)
        self.sr = nn.Conv2d(out, out, reduction, reduction) if reduction > 1 else nn.Identity()
        self.kvnorm = nn.LayerNorm(out) if reduction > 1 else nn.Identity()
        self.attention = nn.MultiheadAttention(out, heads, batch_first=True)
        self.second = nn.LayerNorm(out)
        self.mix = nn.Sequential(
            nn.Conv2d(out, out * 4, 1),
            nn.Conv2d(out * 4, out * 4, 3, padding=1, groups=out * 4),
            nn.GELU(),
            nn.Conv2d(out * 4, out, 1),
        )
        self.final = nn.LayerNorm(out)

    def forward(self, x: Tensor) -> Tensor:
        patches = self.embed(x)
        h, w = patches.shape[-2:]
        z = self.initial(tokens(patches))
        q = self.norm(z)
        kv = self.kvnorm(tokens(self.sr(spatial(q, h, w))))
        z = z + self.attention(q, kv, kv, need_weights=False)[0]
        z = z + tokens(self.mix(spatial(self.second(z), h, w)))
        return spatial(self.final(z), h, w)


class SegFormer(nn.Module):
    """A reduced four-stage Mix Transformer with a multiscale MLP segmentation head."""

    def __init__(self, channels: int):
        super().__init__()
        widths = [channels, 16, 32, 48, 64]
        self.levels = nn.ModuleList(
            [
                MixStage(widths[i], widths[i + 1], i + 1, r, i == 0)
                for i, r in enumerate((4, 2, 2, 1))
            ]
        )
        self.project = nn.ModuleList([nn.Conv2d(w, 32, 1) for w in widths[1:]])
        self.head = nn.Sequential(conv(128, 48, 1), nn.Dropout2d(0.1), nn.Conv2d(48, 3, 1))

    def forward(self, x: Tensor) -> Tensor:
        z = x
        levels = []
        for layer, project in zip(self.levels, self.project, strict=True):
            z = layer(z)
            levels.append(project(z))
        return resize(self.head(torch.cat([resize(t, levels[0]) for t in levels], 1)), x)


def create(name: str, channels: int = 10) -> nn.Module:
    types = {
        "unet": UNet,
        "deeplabv3plus": DeepLabV3Plus,
        "segformer": SegFormer,
        "siamese": Siamese,
    }
    if name not in types:
        raise ValueError("Unknown segmentation network")
    return types[name](channels)
