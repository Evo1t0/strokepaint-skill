# -*- coding: utf-8 -*-
"""生成交付成果图(不渲染视频): 全图对比 + 细节四联
用法: python mk_sheet.py [--slug=xxx] [--tag=final] [--suffix=兔耳] [--boxes=名字:x0,y0,x1,y1;...]
"""
import os, sys, json
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from sp import imread_uni, resolve, parse_args, DELIVER

args, _ = parse_args(sys.argv[1:])
SLUG, OUT, META = resolve(args.get("slug"))
TAG = args.get("tag", "final")
SUF = args.get("suffix", "新版")
DEL = DELIVER        # 总交付目录, 不是任务目录下的 deliver
os.makedirs(DEL, exist_ok=True)

ref = imread_uni(META["src"])
can = imread_uni(OUT + "/canvas_%s.png" % TAG)
assert ref.shape == can.shape, (ref.shape, can.shape)
H, W = ref.shape[:2]

FONT_C = ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc",
          "/System/Library/Fonts/PingFang.ttc",
          "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
          "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
def f(sz, bold=False):
    cands = FONT_C[1:2] + FONT_C[0:1] if bold else FONT_C[0:1]
    for q in FONT_C:
        if bold and "bd" in q:
            cands = [q] + cands
        if os.path.exists(q) and (not bold or "bd" in q or "Bold" in q):
            try:
                return ImageFont.truetype(q, sz)
            except Exception:
                pass
    for q in FONT_C:
        if os.path.exists(q):
            try:
                return ImageFont.truetype(q, sz)
            except Exception:
                pass
    return ImageFont.load_default()
def bgr2pil(im):
    return Image.fromarray(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))

n_stroke = len(json.load(open(OUT + "/data.json", encoding="utf-8"))["paint"]["strokes"])

# ---------------- 1) 全图对比 ----------------
pad, gap = 56, 16
cv1 = Image.new("RGB", (W * 2 + gap, H + pad), (250, 248, 247))
cv1.paste(bgr2pil(ref), (0, pad))
cv1.paste(bgr2pil(can), (W + gap, pad))
d = ImageDraw.Draw(cv1)
d.rectangle([0, 0, W * 2 + gap, pad - 1], fill=(255, 255, 255))
d.text((18, 14), "原图", font=f(28, True), fill=(90, 88, 96))
d.text((W + gap + 18, 14), "逐笔重绘  %d 笔" % n_stroke, font=f(28, True), fill=(198, 74, 96))
p1 = DEL + "/对比_原图_vs_%s.png" % SUF
cv1.save(p1)

# ---------------- 2) 细节四联 ----------------
BOX = []
for item in (args.get("boxes") or "").split(";"):
    if not item.strip():
        continue
    name, _, xy = item.partition(":")
    x0, y0, x1, y1 = [int(v) for v in xy.split(",")]
    BOX.append((name, (x0, y0, x1, y1)))
if not BOX:                      # 没给坐标: 自动兜底(主体上的高复杂度小块, 大小统一、互不重叠)
    FOC = np.load(OUT + "/focus.npy").astype(np.float32) / 255.0
    mwh = min(W, H)
    rad_lo, rad_hi = int(0.055 * mwh), int(0.13 * mwh)
    cands = []
    for m in META.get("micro", []):
        cx, cy = (m["x0"] + m["x1"]) // 2, (m["y0"] + m["y1"]) // 2
        rad = int(max(m["x1"] - m["x0"], m["y1"] - m["y0"]) * 1.7)
        cands.append((m["cpl"] * (0.25 + 0.75 * float(FOC[cy, cx])) * (1.25 - 0.25 * cy / H), cx, cy,
                      max(rad_lo, min(rad_hi, rad))))
    for r in META.get("rois", []):
        bw, bh = r["x1"] - r["x0"], r["y1"] - r["y0"]
        frac = bw * bh / float(W * H)
        if not (0.015 < frac < 0.10):        # 太大块的不是"细节"
            continue
        cx, cy = (r["x0"] + r["x1"]) // 2, (r["y0"] + r["y1"]) // 2
        cands.append((r["cpl"] * (0.25 + 0.75 * float(FOC[cy, cx])) * (1.25 - 0.25 * cy / H), cx, cy,
                      max(rad_lo, min(rad_hi, max(bw, bh) // 2))))
    cands.sort(key=lambda t: -t[0])
    used = []
    for sc_, cx, cy, rad in cands:
        if any(abs(cx - u[0]) < rad + u[2] and abs(cy - u[1]) < rad + u[2] for u in used):
            continue
        used.append((cx, cy, rad))
        BOX.append(("细节 %d  cpl %.2f" % (len(BOX) + 1, sc_),
                    (max(0, cx - rad), max(0, cy - rad), min(W, cx + rad), min(H, cy + rad))))
        if len(BOX) == 4:
            break
BOX = BOX[:4]
CW, CH, CPAD, HEAD = 720, 520, 46, 46      # 每个面板: 两条图并排, 各占 (CW-8)/2
half = (CW - 8) // 2
sheet = Image.new("RGB", (CW * 2 + 40, (CH + CPAD) * 2 + 30), (250, 248, 247))
dr = ImageDraw.Draw(sheet)
for i, (name, (x0, y0, x1, y1)) in enumerate(BOX[:4]):
    a = bgr2pil(ref[y0:y1, x0:x1])
    b = bgr2pil(can[y0:y1, x0:x1])
    sc = min(CH / a.height, half / a.width)
    tw, th = int(a.width * sc), int(a.height * sc)
    a = a.resize((tw, th), Image.LANCZOS)
    b = b.resize((tw, th), Image.LANCZOS)
    cx = (i % 2) * (CW + 20) + 20
    cy = (i // 2) * (CH + CPAD) + 14
    dr.text((cx, cy), name, font=f(26, True), fill=(60, 58, 68))
    dr.text((cx + dr.textlength(name, font=f(26, True)) + 14, cy + 4),
            "左 原图 / 右 笔触", font=f(19), fill=(150, 146, 154))
    top = cy + HEAD + (CH - th) // 2
    sheet.paste(a, (cx, top))
    sheet.paste(b, (cx + tw + 8, top))
    dr.rectangle([cx + tw + 3, top, cx + tw + 7, top + th - 1], fill=(228, 224, 222))
p2 = DEL + "/细节_%s.png" % SUF
sheet.save(p2)
print("saved ->", p1)
print("saved ->", p2)
