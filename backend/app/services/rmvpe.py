"""
RMVPE: robust vocal pitch estimation in polyphonic music (Wei et al., 2023).

Used for the sung melody: it follows a voice through backing vocals and
instrument bleed far better than pYIN, and runs in seconds on the GPU.

The network below is the published model, trimmed from the RVC project's
infer/rmvpe.py (MIT License, Copyright (c) 2023 liujing04, 源文雨, Ftps).
The weights (rmvpe.pt, 181 MB) are downloaded once into torch's hub cache
(a persistent volume in production) and checked against a pinned SHA-256.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import os

import numpy as np

logger = logging.getLogger(__name__)

WEIGHTS_URL = (
    "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/"
    "e6d0c1a17da07c33557852f9dfa2bd44cc75737d/rmvpe.pt"
)
WEIGHTS_SHA256 = "6d62215f4306e3ca278246188607209f09af3dc77ed4232efdd069798c4ec193"
SR = 16000
HOP = 160                 # 10 ms frames
FPS = SR / HOP
_CHUNK_FRAMES = 4096      # ~41 s per pass, keeps GPU memory bounded on long songs


def _weights_path() -> str:
    import torch

    path = os.path.join(torch.hub.get_dir(), "checkpoints", "rmvpe.pt")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        logger.info("Downloading RMVPE weights to %s", path)
        torch.hub.download_url_to_file(WEIGHTS_URL, path, progress=False)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != WEIGHTS_SHA256:
        os.remove(path)
        raise RuntimeError("RMVPE weights failed their checksum; removed, will re-download next time")
    return path


def _build():
    import torch
    from torch import nn

    class ConvBlockRes(nn.Module):
        def __init__(self, cin, cout, momentum=0.01):
            super().__init__()
            self.conv = nn.Sequential(
                nn.Conv2d(cin, cout, (3, 3), (1, 1), (1, 1), bias=False),
                nn.BatchNorm2d(cout, momentum=momentum), nn.ReLU(),
                nn.Conv2d(cout, cout, (3, 3), (1, 1), (1, 1), bias=False),
                nn.BatchNorm2d(cout, momentum=momentum), nn.ReLU(),
            )
            if cin != cout:
                self.shortcut = nn.Conv2d(cin, cout, (1, 1))

        def forward(self, x):
            return self.conv(x) + (self.shortcut(x) if hasattr(self, "shortcut") else x)

    class ResEncoderBlock(nn.Module):
        def __init__(self, cin, cout, kernel_size, n_blocks=1, momentum=0.01):
            super().__init__()
            self.conv = nn.ModuleList([ConvBlockRes(cin, cout, momentum)]
                                      + [ConvBlockRes(cout, cout, momentum) for _ in range(n_blocks - 1)])
            self.kernel_size = kernel_size
            if kernel_size is not None:
                self.pool = nn.AvgPool2d(kernel_size=kernel_size)

        def forward(self, x):
            for c in self.conv:
                x = c(x)
            return (x, self.pool(x)) if self.kernel_size is not None else x

    class Encoder(nn.Module):
        def __init__(self, cin, in_size, n_enc, kernel_size, n_blocks, cout=16, momentum=0.01):
            super().__init__()
            self.bn = nn.BatchNorm2d(cin, momentum=momentum)
            self.layers = nn.ModuleList()
            for _ in range(n_enc):
                self.layers.append(ResEncoderBlock(cin, cout, kernel_size, n_blocks, momentum))
                cin, cout, in_size = cout, cout * 2, in_size // 2
            self.out_channel = cout

        def forward(self, x):
            skips = []
            x = self.bn(x)
            for layer in self.layers:
                t, x = layer(x)
                skips.append(t)
            return x, skips

    class Intermediate(nn.Module):
        def __init__(self, cin, cout, n_inters, n_blocks, momentum=0.01):
            super().__init__()
            self.layers = nn.ModuleList([ResEncoderBlock(cin, cout, None, n_blocks, momentum)]
                                        + [ResEncoderBlock(cout, cout, None, n_blocks, momentum)
                                           for _ in range(n_inters - 1)])

        def forward(self, x):
            for layer in self.layers:
                x = layer(x)
            return x

    class ResDecoderBlock(nn.Module):
        def __init__(self, cin, cout, stride, n_blocks=1, momentum=0.01):
            super().__init__()
            pad = (0, 1) if stride == (1, 2) else (1, 1)
            self.conv1 = nn.Sequential(
                nn.ConvTranspose2d(cin, cout, (3, 3), stride, (1, 1), output_padding=pad, bias=False),
                nn.BatchNorm2d(cout, momentum=momentum), nn.ReLU(),
            )
            self.conv2 = nn.ModuleList([ConvBlockRes(cout * 2, cout, momentum)]
                                       + [ConvBlockRes(cout, cout, momentum) for _ in range(n_blocks - 1)])

        def forward(self, x, skip):
            x = torch.cat((self.conv1(x), skip), dim=1)
            for c in self.conv2:
                x = c(x)
            return x

    class Decoder(nn.Module):
        def __init__(self, cin, n_dec, stride, n_blocks, momentum=0.01):
            super().__init__()
            self.layers = nn.ModuleList()
            for _ in range(n_dec):
                self.layers.append(ResDecoderBlock(cin, cin // 2, stride, n_blocks, momentum))
                cin //= 2

        def forward(self, x, skips):
            for i, layer in enumerate(self.layers):
                x = layer(x, skips[-1 - i])
            return x

    class DeepUnet(nn.Module):
        def __init__(self, kernel_size, n_blocks, en_de_layers=5, inter_layers=4, cin=1, en_out=16):
            super().__init__()
            self.encoder = Encoder(cin, 128, en_de_layers, kernel_size, n_blocks, en_out)
            self.intermediate = Intermediate(self.encoder.out_channel // 2, self.encoder.out_channel,
                                             inter_layers, n_blocks)
            self.decoder = Decoder(self.encoder.out_channel, en_de_layers, kernel_size, n_blocks)

        def forward(self, x):
            x, skips = self.encoder(x)
            return self.decoder(self.intermediate(x), skips)

    class BiGRU(nn.Module):
        def __init__(self, nin, hidden, layers):
            super().__init__()
            self.gru = nn.GRU(nin, hidden, num_layers=layers, batch_first=True, bidirectional=True)

        def forward(self, x):
            return self.gru(x)[0]

    class E2E(nn.Module):
        def __init__(self, n_blocks, n_gru, kernel_size, en_out=16):
            super().__init__()
            self.unet = DeepUnet(kernel_size, n_blocks, 5, 4, 1, en_out)
            self.cnn = nn.Conv2d(en_out, 3, (3, 3), padding=(1, 1))
            self.fc = nn.Sequential(BiGRU(3 * 128, 256, n_gru), nn.Linear(512, 360),
                                    nn.Dropout(0.25), nn.Sigmoid())

        def forward(self, mel):
            x = self.cnn(self.unet(mel.transpose(-1, -2).unsqueeze(1))).transpose(1, 2).flatten(-2)
            return self.fc(x)

    return E2E(4, 1, (2, 2))


@functools.lru_cache(maxsize=1)
def _model():
    import librosa
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"
    net = _build()
    net.load_state_dict(torch.load(_weights_path(), map_location="cpu", weights_only=True))
    net = net.float().eval().to(device)
    mel_basis = torch.from_numpy(
        librosa.filters.mel(sr=SR, n_fft=1024, n_mels=128, fmin=30, fmax=8000, htk=True)
    ).float().to(device)
    return net, mel_basis, device


def _mel(audio, mel_basis, device):
    import torch

    x = torch.from_numpy(audio).float().to(device).unsqueeze(0)
    spec = torch.stft(x, n_fft=1024, hop_length=HOP, win_length=1024,
                      window=torch.hann_window(1024, device=device), center=True, return_complex=True)
    return torch.log(torch.clamp(torch.matmul(mel_basis, spec.abs()), min=1e-5))


_CENTS = np.pad(20 * np.arange(360) + 1997.3794084376191, (4, 4))


def _decode(salience: np.ndarray, threshold: float) -> np.ndarray:
    """Local weighted average of the cents bins around each frame's peak → Hz (0 = unvoiced)."""
    center = np.argmax(salience, axis=1) + 4
    sal = np.pad(salience, ((0, 0), (4, 4)))
    idx = center[:, None] + np.arange(-4, 5)[None, :]
    w = np.take_along_axis(sal, idx, axis=1)
    cents = (w * _CENTS[idx]).sum(1) / np.maximum(w.sum(1), 1e-9)
    hz = 10 * 2 ** (cents / 1200)
    hz[sal.max(axis=1) <= threshold] = 0.0
    return hz


def vocal_f0(y_16k: np.ndarray, threshold: float = 0.03) -> np.ndarray:
    """Pitch of the voice in Hz per 10 ms frame (0 where nothing is sung)."""
    import torch
    import torch.nn.functional as F

    net, mel_basis, device = _model()
    with torch.no_grad():
        mel = _mel(np.ascontiguousarray(y_16k, dtype=np.float32), mel_basis, device)
        n = mel.shape[-1]
        out = []
        for a in range(0, n, _CHUNK_FRAMES):
            m = mel[..., a:a + _CHUNK_FRAMES]
            k = m.shape[-1]
            m = F.pad(m, (0, 32 * ((k - 1) // 32 + 1) - k))
            out.append(net(m)[0, :k].float().cpu().numpy())
    return _decode(np.concatenate(out, axis=0), threshold)
