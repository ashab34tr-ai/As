#!/usr/bin/env python3
"""Рендер HTML-графики в PNG с прозрачностью и настоящим смазом движения (как у камеры, затвор 180°).

render_hud.py hud.html папка_кадров --dur 14.45 [--fps 30] [--size 1080x1920] [--samples 8] [--max 32] [--shutter 180]
              [--from 0] [--workers 3]

Страница должна уметь window.setT(секунды): так уже устроены наши hud_*.html.
Каждый кадр собирается из нескольких моментов внутри выдержки. Где ничего не движется, хватает одного снимка, поэтому
неподвижные панели остаются резкими, а рендер не становится в 8 раз дольше.
--samples 1: без смаза (быстрый черновик). --max: потолок снимков на самых быстрых кадрах.
"""
import argparse, os, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

LIN = (np.arange(256, dtype=np.float32) / 255) ** 2.2


def browser():
    """Свой браузер через CHROME=путь; в облачной среде Claude берётся установленный; иначе тот, что у Playwright."""
    p = os.environ.get("CHROME") or "/opt/pw-browsers/chromium"
    return p if Path(p).is_file() else None


def shot(page, t):
    page.evaluate("t => window.setT(t)", t)
    b = page.screenshot(omit_background=True, type="png")
    return cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_UNCHANGED)


def change(a, b):
    """Где кадры различаются на глаз: цвет или прозрачность."""
    return np.abs(a.astype(np.int16) - b).max(2) > 10


def average(shots):
    """Среднее в линейном свете с учётом прозрачности: светлое в движении не темнеет."""
    rgb, al = 0, 0
    for s in shots:
        a = s[..., 3:4].astype(np.float32) / 255
        rgb, al = rgb + LIN[s[..., :3]] * a, al + a
    c = np.where(al > 1e-4, rgb / np.maximum(al, 1e-4), 0)
    return np.dstack((np.power(c, 1 / 2.2) * 255 + 0.5, al / len(shots) * 255 + 0.5)).clip(0, 255).astype(np.uint8)


def work(job):
    from playwright.sync_api import sync_playwright
    html, out, ids, fps, W, H, samples, limit, shutter = job
    span, blurred = shutter / 360 / fps, 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=browser())
        page = b.new_page(viewport={"width": W, "height": H})
        page.goto(Path(html).resolve().as_uri())
        page.evaluate("() => document.fonts.ready")
        page.wait_for_timeout(300)
        if not page.evaluate("() => typeof window.setT === 'function'"):
            b.close()
            raise SystemExit("В странице нет window.setT(секунды).")
        for i in ids:
            t = i / fps
            first = shot(page, t)
            res = first
            if samples > 1:
                last = shot(page, t + span)
                moved = change(first, last)
                if moved.mean() > 0.0004:  # движется больше 0,04% кадра
                    n = samples
                    near = shot(page, t + span / (n - 1))
                    # сколько пикселей проходит край между соседними снимками: больше трёх уже видно как гребёнку
                    edge = max(1, np.count_nonzero(cv2.Canny(first[..., 3], 60, 160)), np.count_nonzero(cv2.Canny(last[..., 3], 60, 160)))
                    n = min(limit, int(np.ceil((n - 1) * max(1, np.count_nonzero(change(first, near)) / edge / 3))) + 1)
                    mid = [near] if n == samples else []
                    mid += [shot(page, t + span * k / (n - 1)) for k in range(1 + len(mid), n - 1)]
                    res, blurred = average([first, *mid, last]), blurred + 1
            cv2.imwrite(str(Path(out) / f"{i:05d}.png"), res, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        b.close()
    return len(ids), blurred


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("html"); a.add_argument("out")
    a.add_argument("--dur", type=float, required=True); a.add_argument("--from", dest="start", type=float, default=0)
    a.add_argument("--fps", type=float, default=30); a.add_argument("--size", default="1080x1920")
    a.add_argument("--samples", type=int, default=8); a.add_argument("--max", type=int, default=32)
    a.add_argument("--shutter", type=float, default=180)
    a.add_argument("--workers", type=int, default=3)
    a = a.parse_args()
    W, H = map(int, a.size.split("x"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.glob("*.png")):
        sys.exit(f"В папке {out} уже есть кадры. Укажи новую папку.")
    ids = list(range(round(a.start * a.fps), round((a.start + a.dur) * a.fps)))
    jobs = [(a.html, str(out), ids[k::a.workers], a.fps, W, H, a.samples, a.max, a.shutter) for k in range(a.workers)]
    with ProcessPoolExecutor(a.workers) as ex:
        r = list(ex.map(work, jobs))
    print("готово:", sum(x[0] for x in r), "кадров, со смазом", sum(x[1] for x in r))


if __name__ == "__main__":
    main()
