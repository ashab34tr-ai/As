#!/usr/bin/env python3
"""Маска по глубине: всё, что ближе к камере, чем графика (руки, рукава, очки, чашка), закроет её собой.

maska.py ролик.mp4 маска.mkv [--plane 0.2] [--start 1.5] [--end 4.8] [--preview проверка.jpg]
         [--depth глубина.mkv] [--from-depth глубина.mkv] [--models папка]

--plane: на какой глубине стоит графика. 0 = у дальней стены, 1 = у самой камеры. Меньше число: больше предметов перед ней.
--preview: картинка для проверки, закрывающие предметы подкрашены красным. Смотреть до полного рендера.
--depth / --from-depth: сохранить карту глубины и потом менять --plane за секунды, без пересчёта.
Модель Depth Anything V2 Small, лицензия Apache 2.0 (коммерция разрешена), 99 МБ, скачивается один раз.
"""
import argparse, json, os, subprocess, sys, urllib.request
from pathlib import Path

import cv2
import numpy as np

URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def model(folder):
    p = Path(folder) / "depth-anything-v2-small.onnx"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        print("скачиваю модель глубины, 99 МБ", flush=True)
        tmp = p.with_name(p.name + ".part")
        urllib.request.urlretrieve(URL, tmp)
        tmp.rename(p)
    import onnxruntime as ort
    return ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])


def probe(path):
    s = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height,r_frame_rate", "-of", "json", path], capture_output=True, text=True, check=True).stdout)["streams"][0]
    return s["width"], s["height"], s["r_frame_rate"]


def read(path, W, H, start=0, end=None, pix="rgb24"):
    """Кадры по одному, без загрузки всего ролика в память."""
    c = 3 if pix == "rgb24" else 1
    cut = (["-ss", str(start)] if start else []) + (["-t", str(end - start)] if end else [])
    p = subprocess.Popen(["ffmpeg", "-v", "error", *cut, "-i", path, "-f", "rawvideo", "-pix_fmt", pix, "-"], stdout=subprocess.PIPE)
    try:
        while len(b := p.stdout.read(W * H * c)) == W * H * c:
            yield np.frombuffer(b, np.uint8).reshape((H, W, 3) if c == 3 else (H, W))
    finally:  # остановились раньше конца ролика: тихо закрываем ffmpeg
        p.kill()
        p.wait()


def frames(*a, **k):
    return list(read(*a, **k))


def depth_maps(fr, net):
    H, W = fr[0].shape[:2]
    s = 518 / min(H, W)
    size = tuple(int(round(v * s / 14)) * 14 for v in (W, H))
    out, ref = [], None
    for i, f in enumerate(fr):
        g = np.power(f / 255.0, 0.7).astype(np.float32)  # тёмные кадры: поднимаем тени только для модели
        x = ((cv2.resize(g, size, interpolation=cv2.INTER_AREA) - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
        d = net.run(None, {"pixel_values": x})[0][0]
        if ref is None:
            lo, hi = np.percentile(d, (1, 99))
            d = (d - lo) / (hi - lo)
        else:  # масштаб глубины у модели гуляет от кадра к кадру: выравниваем по неподвижной части картинки
            a, b = d[::6, ::6].ravel(), ref[::6, ::6].ravel()
            keep = np.ones(a.size, bool)
            for _ in range(4):
                k, c = np.polyfit(a[keep], b[keep], 1)
                r = np.abs(k * a + c - b)
                keep = r <= max(np.percentile(r, 60), 1e-4)
            d = k * d + c
        ref = d
        out.append(np.clip(d, 0, 1).astype(np.float32))
        if i % 30 == 29:
            print(i + 1, "/", len(fr), flush=True)
    return out


def guided(I, p, r, eps):
    """Направленный фильтр: край маски садится на край предмета в кадре."""
    b = lambda x: cv2.boxFilter(x, -1, (r, r))
    mi, mp = b(I), b(p)
    a = (b(I * p) - mi * mp) / (b(I * I) - mi * mi + eps)
    return b(a) * I + b(mp - a * mi)


def cover(frame, d, plane, soft=0.035):
    """1 = предмет перед графикой."""
    H, W = frame.shape[:2]
    t = np.clip((cv2.resize(d, (W, H), interpolation=cv2.INTER_CUBIC) - plane) / soft + 0.5, 0, 1)
    g = np.power(cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) / 255.0, 0.6).astype(np.float32)
    m = guided(g, t.astype(np.float32), max(5, int(min(W, H) / 120) | 1), 3e-4)
    return np.clip((m - 0.15) / 0.7, 0, 1)


def save_gray(path, imgs, W, H, rate):
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", rate,
        "-i", "-", "-c:v", "ffv1", "-pix_fmt", "gray", path], stdin=subprocess.PIPE)
    for x in imgs:
        p.stdin.write(x.tobytes())
    p.stdin.close()
    if p.wait():
        sys.exit("ffmpeg не записал " + path)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("src"); a.add_argument("out")
    a.add_argument("--plane", type=float, default=0.2)
    a.add_argument("--start", type=float, default=0); a.add_argument("--end", type=float)
    a.add_argument("--preview"); a.add_argument("--depth"); a.add_argument("--from-depth", dest="ready")
    a.add_argument("--models", default=str(Path.home() / ".cache/nitti-motion"))
    a = a.parse_args()
    W, H, rate = probe(a.src)
    fr = frames(a.src, W, H, a.start, a.end)
    if not fr:
        sys.exit("В этом куске нет кадров: проверь --start и --end.")
    if a.ready:
        w, h, _ = probe(a.ready)
        deps = [x.astype(np.float32) / 255 for x in frames(a.ready, w, h, pix="gray")]
        if len(deps) != len(fr):
            sys.exit(f"В карте глубины {len(deps)} кадров, а в куске {len(fr)}: --start и --end должны совпадать.")
    else:
        deps = depth_maps(fr, model(a.models))
        if a.depth:
            h, w = deps[0].shape
            save_gray(a.depth, ((d * 255 + 0.5).astype(np.uint8) for d in deps), w, h, rate)
    masks = [(cover(f, d, a.plane) * 255 + 0.5).astype(np.uint8) for f, d in zip(fr, deps)]
    n = len(masks)
    # медиана по трём кадрам закрывает пропуски маски; отнимать ей нельзя: сотрёт тонкое и быстрое (оправу, ручку)
    full = (np.maximum(masks[i], np.median([masks[max(0, i - 1)], masks[i], masks[min(n - 1, i + 1)]], 0).astype(np.uint8)) for i in range(n))
    save_gray(a.out, full, W, H, rate)
    if a.preview:
        tiles = []
        for i in np.linspace(0, n - 1, 6).astype(int):
            m = masks[i][..., None] / 255.0
            v = np.power(fr[i] / 255.0, 0.7) * 255
            v = v * (1 - 0.55 * m) + np.array([255, 40, 40]) * 0.55 * m
            tiles.append(cv2.resize(v.astype(np.uint8), (360, 360 * H // W), interpolation=cv2.INTER_AREA))
        cv2.imwrite(a.preview, np.hstack(tiles)[..., ::-1])
    print("готово:", a.out, n, "кадров, графика на глубине", a.plane)


if __name__ == "__main__":
    main()
