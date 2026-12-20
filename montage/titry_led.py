#!/usr/bin/env python3
"""Титры «Лёд»: субтитры на холодной матовой стеклянной плашке, слова по одному, ключевое слово ледяным голубым.
titry_led.py src.mp4 words.json out.mp4 [Manrope.ttf] [--plate]  (--plate вернёт стеклянную плашку)
words.json: [[слово, начало, конец], ...] из faster-whisper. Фразы ниже: * вокруг слова = ключевое, | = перенос строки."""
import sys, json, subprocess, numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter

PHRASES = """только *никому*
а тебе как сказали?
только *никому*
про Тимура. ты же *свой*
свой. *чужого* не беру
да все и так знают
*все* знают
и каждому — «только *никому*»
я же только *тебе*
тебе тоже так сказали: | «только *тебе*»
ну и что такого?
деньги на хранение оставят —
покажешь?
деньги — другое
другое. деньги можно *вернуть*
слушай, скажу — легче станет
*тебе* станет
в смысле?
спичку не передавай. | подержи *до* *конца*
жжёт же
вот поэтому все и несут. *жжёт*
и что, терпеть?
*терпеть*
тебе не подарили. *доверили*
а про меня ты кому говорил?
*никому*
почему?
не моё. *твоё*
так что там у Тимура?
не моё.
*Тимура.*""".split("\n")

PLATE = "--plate" in sys.argv; sys.argv = [x for x in sys.argv if x != "--plate"]  # стеклянная плашка: по умолчанию выключена
src, wjson, out = sys.argv[1:4]
font_path = sys.argv[4] if len(sys.argv) > 4 else "Manrope.ttf"
ICE, GLOW, WHITE = (176, 228, 255), (90, 185, 255), (246, 250, 255)
GLASS = np.array([30, 22, 14], np.float32)  # BGR, тёмный холодный тон стекла

pr = json.loads(subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=width,height,r_frame_rate","-of","json",src],capture_output=True,text=True).stdout)["streams"][0]
W, H = pr["width"], pr["height"]; n, d = map(int, pr["r_frame_rate"].split("/")); FPS = n / d
K = H / 720
FS, PADX, PADY, RAD, GAP, LH = int(44*K), int(30*K), int(15*K), int(20*K), int(11*K), int(56*K)
BASE_Y = int(H * 0.845)  # центр плашки
font = ImageFont.truetype(font_path, FS); font.set_variation_by_axes([800])

words = [w for w in json.load(open(wjson)) if w[2] - w[1] > 0.12 or len(w[0]) < 3]
words = [[t, max(s, e - 0.55), e] for t, s, e in words]

# раскладка фраз
phr, wi = [], 0
for line in PHRASES:
    toks, rows = [], [[]]
    for raw in line.split():
        if raw == "|": rows.append([]); continue
        if raw in ("—",) and rows[-1]: rows[-1][-1]["t"] += " —"; continue
        key = "*" in raw; rows[-1].append({"t": raw.replace("*", ""), "key": key})
    for r in rows:
        for tk in r:
            tk["s"], tk["e"] = words[wi][1], words[wi][2]; wi += 1
    phr.append({"rows": rows, "s": rows[0][0]["s"] - 0.08, "e": rows[-1][-1]["e"] + 0.55})
print("слов использовано", wi, "из", len(words), "| хвост:", [w[0] for w in words[wi:]])
for a, b in zip(phr, phr[1:]): a["e"] = min(a["e"], b["s"] - 0.04)

def layer_for(tk):
    """Слой слова RGBA с тенью (и свечением у ключевого), с полями."""
    m = int(26*K); w = int(font.getlength(tk["t"])); L = Image.new("RGBA", (w + 2*m, LH + 2*m), (0,0,0,0))
    if tk["key"]:
        g = Image.new("RGBA", L.size, (0,0,0,0)); ImageDraw.Draw(g).text((m, m), tk["t"], font=font, fill=GLOW + (255,))
        L.alpha_composite(g.filter(ImageFilter.GaussianBlur(9*K)))
    sh = Image.new("RGBA", L.size, (0,0,0,0)); ImageDraw.Draw(sh).text((m, m + int(2*K)), tk["t"], font=font, fill=(4, 10, 18, 170 if PLATE else 255))
    if not PLATE:  # без плашки: широкая мягкая тень, чтобы текст читался на светлом поле
        wide = sh.filter(ImageFilter.GaussianBlur(9*K)); L.alpha_composite(wide); L.alpha_composite(wide)
    L.alpha_composite(sh.filter(ImageFilter.GaussianBlur(3*K)))
    ImageDraw.Draw(L).text((m, m), tk["t"], font=font, fill=(ICE if tk["key"] else WHITE) + (255,))
    return L, m, w

for p in phr:
    rw = []
    for r in p["rows"]:
        x = 0
        for tk in r:
            tk["L"], tk["m"], tk["w"] = layer_for(tk); tk["x"] = x; x += tk["w"] + GAP
        rw.append(x - GAP)
    pw, ph = max(rw) + 2*PADX, LH*len(p["rows"]) + 2*PADY
    p["box"] = ((W - pw)//2, BASE_Y - ph//2, pw, ph)
    for r, w_ in zip(p["rows"], rw):
        for j, tk in enumerate(r):
            tk["px"] = (W - w_)//2 + tk["x"]; tk["py"] = p["box"][1] + PADY + LH*p["rows"].index(r) - int(4*K)
    S = 4; mk = Image.new("L", (pw*S, ph*S), 0); ImageDraw.Draw(mk).rounded_rectangle((0,0,pw*S-1,ph*S-1), RAD*S, fill=255)
    p["mask"] = np.asarray(mk.resize((pw, ph), Image.LANCZOS), np.float32)[..., None] / 255
    # стекло: блик сверху, тонкая холодная кромка
    deco = Image.new("RGBA", (pw*S, ph*S), (0,0,0,0)); dd = ImageDraw.Draw(deco)
    dd.rounded_rectangle((S//2, S//2, pw*S-1-S//2, ph*S-1-S//2), RAD*S, outline=(205, 236, 255, 150), width=int(1.4*S*K))
    deco = deco.resize((pw, ph), Image.LANCZOS)
    grad = np.zeros((ph, pw, 4), np.float32); grad[..., :3] = 255
    grad[..., 3] = (np.clip(1 - np.arange(ph)/ (ph*0.55), 0, 1)**2 * 34)[:, None]
    g = Image.fromarray(grad.astype(np.uint8), "RGBA"); g.alpha_composite(deco); p["deco"] = np.asarray(g, np.float32)

def ease(t): t = min(max(t, 0), 1); return 1 - (1 - t)**3

dec = subprocess.Popen(["ffmpeg","-v","error","-i",src,"-f","rawvideo","-pix_fmt","bgr24","-"], stdout=subprocess.PIPE)
enc = subprocess.Popen(["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","bgr24","-s",f"{W}x{H}","-r",f"{n}/{d}","-i","-","-i",src,
    "-map","0:v","-map","1:a?","-c:v","libx264","-crf","15","-preset","slow","-pix_fmt","yuv420p","-c:a","copy","-movflags","+faststart","-shortest",out], stdin=subprocess.PIPE)
i = 0
while True:
    buf = dec.stdout.read(W*H*3)
    if len(buf) < W*H*3: break
    fr = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy(); t = i / FPS; i += 1
    p = next((p for p in phr if p["s"] <= t < p["e"]), None)
    if p:
        a = ease((t - p["s"]) / 0.14) * ease((p["e"] - t) / 0.12)
        x, y, pw, ph = p["box"]; reg = fr[y:y+ph, x:x+pw].astype(np.float32)
        pad = int(40*K); big = fr[max(0,y-pad):y+ph+pad, max(0,x-pad):x+pw+pad]
        bl = cv2.GaussianBlur(big, (0,0), 13*K)[y-max(0,y-pad):, x-max(0,x-pad):][:ph, :pw].astype(np.float32)
        gl = bl*0.50 + GLASS*0.50                                   # матовое тёмно-синее стекло
        da = p["deco"][..., 3:4]/255; gl = gl*(1-da) + p["deco"][..., 2::-1]*da
        m = p["mask"]*a
        if PLATE: fr[y:y+ph, x:x+pw] = (reg*(1-m) + gl*m).astype(np.uint8)
        for r in p["rows"]:
            for tk in r:
                k = (t - (tk["s"] - 0.05)) / 0.17
                if k <= 0: continue
                e = ease(k); L = tk["L"]
                if e < 0.999: L = L.filter(ImageFilter.GaussianBlur((1-e)*7*K))
                la = np.asarray(L, np.float32); al = la[..., 3:4]/255 * e * a
                X, Y = tk["px"] - tk["m"], tk["py"] - tk["m"] + int((1-e)*10*K)
                hh, ww = la.shape[:2]; y0, x0 = max(Y,0), max(X,0); y1, x1 = min(Y+hh,H), min(X+ww,W)
                sub = fr[y0:y1, x0:x1].astype(np.float32); la = la[y0-Y:y1-Y, x0-X:x1-X]; al = al[y0-Y:y1-Y, x0-X:x1-X]
                fr[y0:y1, x0:x1] = (sub*(1-al) + la[..., 2::-1]*al).astype(np.uint8)
    enc.stdin.write(fr.tobytes())
enc.stdin.close(); enc.wait(); print(i, "кадров ->", out)
