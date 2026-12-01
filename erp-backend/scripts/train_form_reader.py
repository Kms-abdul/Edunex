"""
Train the handwriting model used to read the box-style application form (one character per box).

Free, open data: EMNIST "byclass" (NIST): handwritten digits, CAPITAL letters (the form asks for capitals)
and some small letters counted as their capital (in case a parent forgets), 28x28 each.
Output: services/form_reader/form_reader.onnx, about 1-2 MB, read on any server with onnxruntime (CPU, no GPU,
no internet). Only the person who builds the ERP runs this; schools just use the .onnx file.

    pip install torch --index-url https://download.pytorch.org/whl/cpu
    python scripts/train_form_reader.py --data <folder with emnist-byclass-*-idx*-ubyte.gz> [--epochs 10]

Classes: 0-9 then A-Z (36). At reading time a field allows only some classes (digits / letters / both),
which removes most confusions (O/0, I/1, S/5, Z/2).
"""
import argparse
import gzip
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "services", "form_reader", "form_reader.onnx")
CLASSES = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def read_idx(path):
    with gzip.open(path, "rb") as f:
        data = f.read()
    magic = int.from_bytes(data[:4], "big")
    dims = magic & 0xFF
    shape = [int.from_bytes(data[4 + 4 * i: 8 + 4 * i], "big") for i in range(dims)]
    return np.frombuffer(data, dtype=np.uint8, offset=4 + 4 * dims).reshape(shape)


def load(data_dir, split):
    """EMNIST byclass (images stored transposed). Labels: 0-9 digits, 10-35 A-Z, 36-61 a-z."""
    img = read_idx(os.path.join(data_dir, f"emnist-byclass-{split}-images-idx3-ubyte.gz")).transpose(0, 2, 1)
    lab = read_idx(os.path.join(data_dir, f"emnist-byclass-{split}-labels-idx1-ubyte.gz")).astype(np.int64)
    return img, lab


def pick(lab, classes, per_class, rng):
    return np.concatenate([rng.permutation(np.where(lab == c)[0])[:per_class] for c in classes])


class CharNet(nn.Module):
    def __init__(self, n=len(CLASSES)):
        super().__init__()

        def block(i, o):
            return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))
        self.f = nn.Sequential(block(1, 32), block(32, 32), nn.MaxPool2d(2),          # 14
                               block(32, 64), block(64, 64), nn.MaxPool2d(2),         # 7
                               block(64, 128), block(128, 128), nn.MaxPool2d(2))      # 3
        self.h = nn.Sequential(nn.Flatten(), nn.Dropout(0.3), nn.Linear(128 * 9, 256), nn.ReLU(inplace=True),
                               nn.Dropout(0.3), nn.Linear(256, n))

    def forward(self, x):
        return self.h(self.f(x))


def augment(x):
    """x: [B,1,28,28] in 0..1. Pen thickness, slant, size, small shifts, scanner noise, box-line leftovers."""
    b = x.shape[0]
    dev = x.device
    # thicker / thinner pen
    r = torch.rand(b, device=dev)
    thick = F.max_pool2d(x, 3, 1, 1)
    thin = -F.max_pool2d(-x, 3, 1, 1)
    x = torch.where((r < 0.25).view(-1, 1, 1, 1), thick, torch.where((r > 0.85).view(-1, 1, 1, 1), thin, x))
    # rotation, shear, scale, shift
    ang = (torch.rand(b, device=dev) - 0.5) * 2 * 0.17
    sh = (torch.rand(b, device=dev) - 0.5) * 2 * 0.2
    sc = 0.85 + torch.rand(b, device=dev) * 0.3
    tx = (torch.rand(b, device=dev) - 0.5) * 2 * 0.1
    ty = (torch.rand(b, device=dev) - 0.5) * 2 * 0.1
    cos, sin = torch.cos(ang) / sc, torch.sin(ang) / sc
    theta = torch.stack([torch.stack([cos, -sin + sh, tx], 1), torch.stack([sin, cos, ty], 1)], 1)
    grid = F.affine_grid(theta, x.shape, align_corners=False)
    x = F.grid_sample(x, grid, align_corners=False, padding_mode="zeros")
    # a short line at an edge (what is left of a box border after cleaning), sometimes
    m = torch.rand(b, device=dev) < 0.12
    if m.any():
        edge = torch.zeros_like(x)
        idx = torch.nonzero(m).flatten()
        for i in idx.tolist():
            side = np.random.randint(4)
            k = np.random.randint(0, 2)
            if side == 0:
                edge[i, 0, k, :] = 0.6
            elif side == 1:
                edge[i, 0, 27 - k, :] = 0.6
            elif side == 2:
                edge[i, 0, :, k] = 0.6
            else:
                edge[i, 0, :, 27 - k] = 0.6
        x = torch.maximum(x, edge)
    # scanner / photo noise
    x = (x + torch.randn_like(x) * 0.05 * torch.rand(b, 1, 1, 1, device=dev)).clamp(0, 1)
    return x


def masked_accuracy(model, imgs, labels, allowed):
    model.eval()
    correct = 0
    mask = torch.full((len(CLASSES),), float("-inf"))
    mask[allowed] = 0
    with torch.no_grad():
        for i in range(0, len(imgs), 2048):
            x = torch.from_numpy(imgs[i:i + 2048]).float().unsqueeze(1) / 255.0
            p = (model(x) + mask).argmax(1).numpy()
            correct += int((p == labels[i:i + 2048]).sum())
    return correct / len(imgs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--digits-per-class", type=int, default=9000)
    ap.add_argument("--capitals-per-class", type=int, default=12000)
    ap.add_argument("--small-per-class", type=int, default=1500)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    torch.manual_seed(7)
    np.random.seed(7)
    torch.set_num_threads(max(1, os.cpu_count() or 1))

    rng = np.random.RandomState(7)
    img, lab = load(a.data, "train")
    d = pick(lab, range(10), a.digits_per_class, rng)
    c = pick(lab, range(10, 36), a.capitals_per_class, rng)
    s = pick(lab, range(36, 62), a.small_per_class, rng)
    x = np.concatenate([img[d], img[c], img[s]])
    y = np.concatenate([lab[d], lab[c], lab[s] - 26])  # small letter counts as its capital
    print(f"training on {len(x)} characters ({len(d)} digits, {len(c)} capitals, {len(s)} small letters)", flush=True)
    timg, tlab = load(a.data, "test")
    tdi, tdl = timg[tlab < 10], tlab[tlab < 10]
    cap = (tlab >= 10) & (tlab < 36)
    tli, tll = timg[cap], tlab[cap]

    model = CharNet()
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    bs = 256
    steps = a.epochs * (len(x) // bs)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-3, total_steps=steps)
    xt = torch.from_numpy(x)
    yt = torch.from_numpy(y)
    for ep in range(a.epochs):
        model.train()
        perm = torch.randperm(len(xt))
        t0, total = time.time(), 0.0
        for s in range(len(xt) // bs):
            ids = perm[s * bs:(s + 1) * bs]
            xb = augment(xt[ids].float().unsqueeze(1) / 255.0)
            loss = F.cross_entropy(model(xb), yt[ids], label_smoothing=0.05)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            total += loss.item()
        dacc = masked_accuracy(model, tdi, tdl, list(range(10)))
        lacc = masked_accuracy(model, tli, tll, list(range(10, 36)))
        print(f"epoch {ep + 1}/{a.epochs} loss {total / (len(xt) // bs):.3f}  digits {dacc:.4f}  letters {lacc:.4f}"
              f"  ({time.time() - t0:.0f}s)", flush=True)

    model.eval()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    torch.onnx.export(model, torch.zeros(1, 1, 28, 28), a.out, input_names=["image"], output_names=["logits"],
                      dynamic_axes={"image": {0: "n"}, "logits": {0: "n"}}, opset_version=13)
    print(f"saved {a.out} ({os.path.getsize(a.out) // 1024} KB)  test digits {dacc:.4f}  test capitals {lacc:.4f}")


if __name__ == "__main__":
    sys.exit(main())
