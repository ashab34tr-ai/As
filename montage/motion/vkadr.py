#!/usr/bin/env python3
"""Ставит графику ВНУТРЬ кадра, а не поверх: рука закрывает панель, свет панели ложится на руку и стол.

vkadr.py ролик.mp4 графика итог.mp4 --mask маска.mkv [--start 1.5] [--spill 1.0] [--wrap 1.0] [--bloom 0.5]
         [--opacity 1.0] [--soft 0.6] [--front] [--audio]

графика: папка с PNG (прозрачный фон, по одному на кадр ролика, по порядку имён) или видео с прозрачностью (.mov, .webm, .mkv).
Что делает: считает в линейном свете, прячет графику за маской, добавляет отсвет на сцену (в чёрном ничего не светится),
световую кромку на руке, свечение и то же зерно, что у ролика.
--spill/--wrap/--bloom: сила отсвета, кромки, свечения; 0 выключает.  --front: графика перед рукой (титры).
"""
import argparse, itertools, subprocess, sys
from pathlib import Path

import cv2
import numpy as np

from maska import probe, read

LUM = np.array([0.2126, 0.7152, 0.0722], np.float32)


def lin(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)


LUT = lin(np.arange(256, dtype=np.float32) / 255)


def blur(x, sigma, scale=4):
    """Широкое размытие через уменьшенную копию: быстро и без ступеней."""
    H, W = x.shape[:2]
    if sigma < 6:
        return cv2.GaussianBlur(x, (0, 0), sigma)
    s = cv2.resize(x, (W // scale, H // scale), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(s, (0, 0), sigma / scale), (W, H), interpolation=cv2.INTER_CUBIC)


def grain_level(f):
    """Зерно ролика: разброс мелких деталей на самых ровных участках."""
    g = f.astype(np.float32) @ LUM
    hp = g - cv2.GaussianBlur(g, (0, 0), 1.2)
    return float(np.median(np.abs(hp[8:-8, 8:-8]))) * 1.48


class Scene:
    """Общие настройки посадки; compose() принимает кадр, графику и маску одного момента."""

    def __init__(self, W, H, spill=1.0, wrap=1.0, bloom=0.5, opacity=1.0, soft=0.6, front=False, grain=0.0):
        self.k = min(W, H) / 1080
        self.__dict__.update(spill=spill, wrap=wrap, bloom=bloom, opacity=opacity, soft=soft, front=front, grain=grain)
        self.rng = np.random.default_rng(7)

    def compose(self, frame, rgba, mask):
        """frame: uint8 RGB; rgba: float 0..1, sRGB, цвет НЕ умножен на прозрачность; mask: 0..1, 1 = перед графикой."""
        k, bg = self.k, LUT[frame]
        if not rgba[..., 3].any():
            return frame
        a = rgba[..., 3:4] * self.opacity
        g = lin(rgba[..., :3]) * a  # светимость графики, уже умножена на прозрачность
        if self.soft:               # резкость компьютерной графики мягче, ближе к объективу
            ga = cv2.GaussianBlur(np.dstack((g, a)), (0, 0), max(0.3, self.soft * k))
            g, a = ga[..., :3], ga[..., 3:4]
        m = np.zeros_like(a) if self.front else mask[..., None]
        glow = 0.55 * blur(g, 60 * k) + 0.45 * blur(g, 190 * k)
        # отсвет: сцена отражает свет настолько, насколько сама светла, поэтому чёрное остаётся чёрным
        tone = bg / (bg @ LUM + 0.012)[..., None]
        albedo = np.clip(np.sqrt(bg @ LUM), 0, 0.8)[..., None] * (0.45 + 0.55 * np.clip(tone, 0, 1.6))
        lit = bg + self.spill * 2.2 * glow * albedo
        out = (lit + self.bloom * 0.22 * blur(g, 16 * k)) * (1 - a) + g
        if not self.front:
            hand = bg + 0.3 * (lit - bg)  # графика светит сзади: на стороне руки, обращённой к камере, отсвет слабый
            if self.wrap:           # а край руки со стороны графики свет цепляет сильно
                edge = m * np.clip(1 - blur(m[..., 0], 7 * k)[..., None], 0, 1) * 2
                hand = hand + self.wrap * 1.5 * edge * blur(g, 11 * k) * (0.25 + albedo)
            out = out * (1 - m) + hand * m
        out = srgb(out) * 255
        if self.grain > 0.25:       # зерно только там, где лежит графика: остальной кадр уже зернистый
            n = cv2.GaussianBlur(self.rng.normal(0, 1, frame.shape[:2]).astype(np.float32), (0, 0), 0.6) * 2.0
            out += (n * self.grain)[..., None] * a * (1 - m)
        return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def graphics(path, W, H):
    p = Path(path)
    if p.is_dir():
        for f in sorted(p.glob("*.png")):
            x = cv2.imread(str(f), cv2.IMREAD_UNCHANGED)
            if x is None or x.ndim != 3 or x.shape[2] != 4:
                sys.exit(f"{f.name}: нужен PNG с прозрачностью.")
            if x.shape[:2] != (H, W):
                sys.exit(f"{f.name}: размер {x.shape[1]}x{x.shape[0]}, а ролик {W}x{H}.")
            yield cv2.cvtColor(x, cv2.COLOR_BGRA2RGBA).astype(np.float32) / 255
        return
    pre = ["-c:v", "libvpx-vp9"] if p.suffix == ".webm" else []  # иначе прозрачность webm теряется
    q = subprocess.Popen(["ffmpeg", "-v", "error", *pre, "-i", str(p), "-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgba", "-"], stdout=subprocess.PIPE)
    while len(b := q.stdout.read(W * H * 4)) == W * H * 4:
        yield np.frombuffer(b, np.uint8).reshape(H, W, 4).astype(np.float32) / 255


def encoder(path, W, H, rate, audio=None, start=0):
    snd = ["-ss", str(start), "-i", audio, "-map", "0:v", "-map", "1:a?", "-c:a", "aac", "-b:a", "192k", "-shortest"] if audio else []
    return subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", rate, "-i", "-",
        *snd, "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p",
        "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("src"); a.add_argument("graphics"); a.add_argument("out")
    a.add_argument("--mask"); a.add_argument("--start", type=float, default=0)
    for n, v in (("spill", 1.0), ("wrap", 1.0), ("bloom", 0.5), ("opacity", 1.0), ("soft", 0.6)):
        a.add_argument("--" + n, type=float, default=v)
    a.add_argument("--front", action="store_true"); a.add_argument("--audio", action="store_true")
    a = a.parse_args()
    if not a.mask and not a.front:
        sys.exit("Нужна маска (--mask, см. maska.py) или --front, если графика должна быть перед рукой.")
    W, H, rate = probe(a.src)
    masks = read(a.mask, W, H, pix="gray") if a.mask else itertools.repeat(np.zeros((H, W), np.uint8))
    sc = Scene(W, H, a.spill, a.wrap, a.bloom, a.opacity, a.soft, a.front)
    enc = encoder(a.out, W, H, rate, a.src if a.audio else None, a.start)
    done = 0
    for g, m, f in zip(graphics(a.graphics, W, H), masks, read(a.src, W, H, a.start)):
        if not done:
            sc.grain = grain_level(f)
        enc.stdin.write(sc.compose(f, g, m.astype(np.float32) / 255).tobytes())
        done += 1
    enc.stdin.close()
    if enc.wait() or not done:
        sys.exit("Ролик не собран: проверь папку с графикой, маску и --start.")
    print(f"готово: {a.out}, {done} кадров (длина по самому короткому: графика, маска или ролик)")


if __name__ == "__main__":
    main()
