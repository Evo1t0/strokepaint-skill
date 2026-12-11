# -*- coding: utf-8 -*-
"""图像分析(通用): 色调分层 / 结构张量方向场 / 复杂度图 / 自动细节 ROI / 画布底色
用法: python analyze.py <图片路径> [--k=5]

不再依赖任何手写坐标: 五官、徽章、纹理密集处全部由"复杂度图"自动检出。
"""
import cv2, numpy as np, os, json, sys, math
from sp import imread_uni, imwrite_uni, slug_of, parse_args, set_current, lab2hex, OUTROOT

args, pos = parse_args(sys.argv[1:])
SRC = args.get("src") or (pos[0] if pos else "")
if not SRC:
    raise SystemExit("用法: python analyze.py <图片路径> [--k=5]")
SRC = os.path.abspath(SRC)
SLUG = args.get("slug") or slug_of(SRC)
K = int(args.get("k", 5))
OUT = os.path.join(OUTROOT, SLUG)
os.makedirs(OUT, exist_ok=True)

img = imread_uni(SRC)
if img is None:
    raise SystemExit("读不到图片: " + SRC)
H, W = img.shape[:2]
print("src", SRC)
print("slug", SLUG, "size", W, H, "K", K)

# ---------- 网格标尺(调试用) ----------
step = max(100, int(round(max(W, H) / 9 / 50.0) * 50))
grid = img.copy()
for x in range(0, W, step):
    cv2.line(grid, (x, 0), (x, H), (0, 255, 0), 1)
    cv2.putText(grid, str(x), (x + 3, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1, cv2.LINE_AA)
for y in range(0, H, step):
    cv2.line(grid, (0, y), (W, y), (0, 255, 0), 1)
    cv2.putText(grid, str(y), (3, y + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1, cv2.LINE_AA)
imwrite_uni(OUT + "/grid.png", grid)

# ---------- 色调分层: L + S + 归一化位置 ----------
lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
L = lab[:, :, 0] / 255.0
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
S = hsv[:, :, 1] / 255.0
V = hsv[:, :, 2] / 255.0

yy, xx = np.mgrid[0:H, 0:W]
feat = np.stack([L.ravel(), S.ravel(),
                 (xx.ravel() / W).astype(np.float32) * 0.35,
                 (yy.ravel() / H).astype(np.float32) * 0.35], 1).astype(np.float32)
crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.001)
_, labels, centers = cv2.kmeans(feat, K, None, crit, 6, cv2.KMEANS_PP_CENTERS)
labels = labels.ravel().reshape(H, W)

stats = []
for k in range(K):
    m = labels == k
    n = int(m.sum())
    stats.append(dict(k=k, area=n, pct=round(100 * n / (W * H), 1),
                      L=round(float(L[m].mean()), 3), S=round(float(S[m].mean()), 3),
                      V=round(float(V[m].mean()), 3),
                      cx=round(float(xx[m].mean())), cy=round(float(yy[m].mean())),
                      rgb=[int(img[:, :, 2][m].mean()), int(img[:, :, 1][m].mean()), int(img[:, :, 0][m].mean())]))
stats.sort(key=lambda d: -d["area"])
palette = [(60, 70, 235), (90, 200, 110), (235, 150, 70), (80, 210, 230), (220, 90, 210), (170, 170, 60)]
vis = np.full((H, W, 3), 24, np.uint8)
for i, s in enumerate(stats):
    vis[labels == s["k"]] = palette[i % len(palette)]
    cv2.putText(vis, "k%d %s%% L%s" % (s["k"], s["pct"], s["L"]),
                (max(4, int(s["cx"]) - 60), int(s["cy"])), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                (255, 255, 255), 1, cv2.LINE_AA)
    print(stats[i])
imwrite_uni(OUT + "/layers.png", vis)

# ---------- 结构张量: 笔触方向 = 垂直主梯度 ----------
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
gs = cv2.GaussianBlur(gray, (0, 0), 1.2)
gx = cv2.Sobel(gs, cv2.CV_32F, 1, 0, ksize=3)
gy = cv2.Sobel(gs, cv2.CV_32F, 0, 1, ksize=3)
sig = 3.0
gxx = cv2.GaussianBlur(gx * gx, (0, 0), sig)
gxy = cv2.GaussianBlur(gx * gy, (0, 0), sig)
gyy = cv2.GaussianBlur(gy * gy, (0, 0), sig)
theta = 0.5 * np.arctan2(2 * gxy, gxx - gyy)
vx, vy = -np.sin(theta), np.cos(theta)
coh = np.sqrt((gxx - gyy) ** 2 + 4 * gxy ** 2) / (gxx + gyy + 1e-5)
np.save(OUT + "/dir.npy", np.stack([vx, vy, coh], 0).astype(np.float32))
np.save(OUT + "/layers.npy", labels)


# ---------- 复杂度图: 0=大片近似色块 255=色彩/结构杂乱 ----------
def norm01(v, lo=2.0, hi=98.0):
    a, b = np.percentile(v, lo), np.percentile(v, hi)
    return np.clip((v - a) / max(1e-6, b - a), 0, 1)


kb = max(5, int(round(min(W, H) / 90.0)) | 1)          # 局部窗口随分辨率走(≈9px @950)
m1 = cv2.blur(lab, (kb, kb))
m2 = cv2.blur(lab * lab, (kb, kb))
sd = np.sqrt(np.maximum(m2 - m1 * m1, 0)).mean(axis=2)  # 局部色彩标准差
ed = np.hypot(cv2.Sobel(gray, cv2.CV_32F, 1, 0, 3), cv2.Sobel(gray, cv2.CV_32F, 0, 1, 3))
ed = cv2.GaussianBlur(ed, (0, 0), max(1.0, kb / 4.0))
raw = 0.60 * norm01(sd) + 0.40 * norm01(ed)
cpl = norm01(raw, 2.0, 98.0)
cpl = cv2.GaussianBlur(cpl, (0, 0), max(1.2, kb / 5.0))
cpl = np.clip(cpl, 0, 1)
np.save(OUT + "/cplx.npy", (cpl * 255).astype(np.uint8))
imwrite_uni(OUT + "/cplx.png", cv2.applyColorMap((cpl * 255).astype(np.uint8), cv2.COLORMAP_INFERNO))
print("复杂度: 均值 %.2f  p50 %.2f  p90 %.2f  复杂区(cpl>.6) 占 %.1f%%"
      % (cpl.mean(), np.median(cpl), np.percentile(cpl, 90), 100 * (cpl > 0.6).mean()))

# ---------- 轮廓图: 物体/人物边界(笔触密度要在这里也加密) ----------
# EDGE : 归一化梯度强度(0=平坦, 1=强边界)
# EPRX : "离边界多近" —— 强边界做高斯扩散, 边界上=1, 往外 6~10px 衰减到 0
edge = norm01(ed, 3.0, 99.0)
sig_p = max(3.0, min(W, H) / 110.0)
strong = (edge > 0.55).astype(np.float32)
strong = cv2.morphologyEx(strong, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
eprx = cv2.GaussianBlur(strong, (0, 0), sig_p)
eprx = np.clip(eprx * 2.1, 0, 1)
np.save(OUT + "/edge.npy", np.stack([(edge * 255).astype(np.uint8),
                                     (eprx * 255).astype(np.uint8)], 0))
imwrite_uni(OUT + "/edge.png", cv2.applyColorMap((eprx * 255).astype(np.uint8), cv2.COLORMAP_TURBO))
print("轮廓: 强边界占 %.1f%%, 边界带(eprx>.5) 占 %.1f%%, 扩散 sigma %.1f"
      % (100 * (edge > 0.55).mean(), 100 * (eprx > 0.5).mean(), sig_p))

# ---------- 主体焦点图: 自动识别"画面主体(人物)", 让笔触预算向它集中 ----------
# 用中心矩形初始化的 GrabCut 做前景分割(小尺寸上跑, 再上采样掩膜):
# 背景(墙面/桌面/外挂物件)被剔出主体, 人物连同其轮廓内的座椅一起留在主体里。
# 后面 gen.py 用这张 0..1 的软焦点图决定"哪里密、哪里粗、哪里略"。
_sc = 760.0 / max(W, H)
if _sc < 1.0:
    sw, sh = max(32, int(W * _sc)), max(32, int(H * _sc))
    small = cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
else:
    sw, sh, small = W, H, img
gm = np.full((sh, sw), cv2.GC_PR_BGD, np.uint8)
mx, my = int(sw * 0.09), int(sh * 0.07)
gm[my:sh - my, mx:sw - mx] = cv2.GC_PR_FGD
_bd = max(2, int(min(sw, sh) * 0.03))
gm[:_bd] = cv2.GC_BGD; gm[-_bd:] = cv2.GC_BGD
gm[:, :_bd] = cv2.GC_BGD; gm[:, -_bd:] = cv2.GC_BGD
# 再给一小片"确定前景"种子(中心区里结构复杂的像素): 没有它时 GrabCut 会把白丝袜
# 和背景白墙混为一谈, 人脸/脚掌这种"同色相邻"的部位会被判成背景
_cs = cv2.resize(cpl, (sw, sh), interpolation=cv2.INTER_AREA)
_fx0, _fy0, _fx1, _fy1 = int(sw * .27), int(sh * .27), int(sw * .73), int(sh * .73)
_sub = _cs[_fy0:_fy1, _fx0:_fx1]
_seed = np.zeros((sh, sw), np.uint8)
_seed[_fy0:_fy1, _fx0:_fx1] = (_sub > np.percentile(_sub, 62)).astype(np.uint8)
gm[_seed > 0] = cv2.GC_FGD
print("主体前景种子 %.1f%%" % (100 * _seed.mean()))
cv2.setRNGSeed(12345)                                 # grabCut 的 GMM 初始化带随机, 固定后结果可复现
cv2.grabCut(small, gm, None, np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64),
            6, cv2.GC_INIT_WITH_MASK)
sb = np.where((gm == cv2.GC_FGD) | (gm == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
if (sw, sh) != (W, H):
    sb = cv2.resize(sb, (W, H), interpolation=cv2.INTER_LINEAR)
SUBJ = (sb > 127).astype(np.uint8)
# 补"凹口": 手脚这类从主体末端伸出、又同色贴着背景的细长部位会被漏掉,
# 它们正好落在主体形成的凹口里, 中等尺度的闭运算能把它们收回, 而大块背景不会被吞
_kf = max(9, int(round(min(W, H) * 0.045)) | 1)
SUBJ = cv2.morphologyEx(SUBJ, cv2.MORPH_CLOSE,
                        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_kf, _kf)))

aml0 = float(W * H)
kcl = max(5, int(round(min(W, H) / 40.0)) | 1)
s2 = cv2.morphologyEx(SUBJ, cv2.MORPH_CLOSE, np.ones((kcl, kcl), np.uint8))
ncc0, lb0, st0, ct0 = cv2.connectedComponentsWithStats(s2, 8)
best, bscore = 0, -1.0
for i in range(1, ncc0):
    if st0[i, 4] < 0.02 * aml0:
        continue
    dist = math.hypot((ct0[i][0] - W * 0.5) / (W * 0.5), (ct0[i][1] - H * 0.5) / (H * 0.5))
    sc = float(st0[i, 4]) * (1.0 - 0.50 * min(1.0, dist))
    if sc > bscore:
        bscore, best = sc, i
SUBJ = (lb0 == best).astype(np.uint8) if best else np.zeros((H, W), np.uint8)
if best:                                              # 把夹在主体框里的碎块并进来(发梢/手臂/裙摆)
    bx, by, bw_, bh_ = [int(v) for v in st0[best][:4]]
    for i in range(1, ncc0):
        if i == best or st0[i, 4] < 0.003 * aml0:
            continue
        ix = max(0, min(bx + bw_, st0[i, 0] + st0[i, 2]) - max(bx, st0[i, 0]))
        iy = max(0, min(by + bh_, st0[i, 1] + st0[i, 3]) - max(by, st0[i, 1]))
        if ix * iy > 0.35 * st0[i, 4]:
            SUBJ[lb0 == i] = 1
SUBJ = cv2.morphologyEx(SUBJ, cv2.MORPH_CLOSE, np.ones((kcl, kcl), np.uint8))
if best:                                              # 填内部空洞(否则衣服里会漏成背景)
    ff = SUBJ.copy()
    msk = np.zeros((H + 2, W + 2), np.uint8)
    cv2.floodFill(ff, msk, (0, 0), 1)
    SUBJ = SUBJ | (1 - ff)
sub_area = float(SUBJ.mean())
if sub_area < 0.06 or sub_area > 0.82:                # 没抓到主体(风景/纹理图) -> 退回近均匀
    print("焦点: 未检出明确主体(面积 %.1f%%), 退回全图均匀分配" % (100 * sub_area))
    FOC = np.full((H, W), 0.60, np.float32)
    SUBJ = np.ones((H, W), np.uint8)
else:
    soft = cv2.GaussianBlur(SUBJ.astype(np.float32), (0, 0), max(3.0, min(W, H) / 90.0))
    FOC = np.clip(0.10 + 0.90 * soft, 0, 1)           # 主体 1.0, 主体外 0.10
    print("焦点: 主体面积 %.1f%%, bbox (%d,%d)-(%d,%d)"
          % (100 * sub_area, st0[best][0], st0[best][1],
             st0[best][0] + st0[best][2], st0[best][1] + st0[best][3]))
np.save(OUT + "/focus.npy", (FOC * 255).astype(np.uint8))
_vf = img.copy()
_vf[SUBJ == 0] = (0.28 * _vf[SUBJ == 0] + 0.72 * 18).astype(np.uint8)
imwrite_uni(OUT + "/focus.png", _vf)

# ---------- 自动细节 ROI: 复杂度高的连通块 ----------
# 先做"细节密度"统计(不要整图闭运算, 否则散落的高光点会被连成一整块),
# 密度高的地方才是真正的细节区(眼睛/发丝/徽章/织物纹理)
kd = max(7, int(round(min(W, H) / 14.0)) | 1)
dd = cv2.blur((cpl > 0.58).astype(np.float32), (kd, kd))
thr = max(0.28, float(np.percentile(dd, 88)))
mask = (dd >= thr).astype(np.uint8) * 255
mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
mask = cv2.dilate(mask, np.ones((5, 5), np.uint8))
print("细节密度阈值 %.2f, 细节区面积 %.1f%%" % (thr, 100 * (mask > 0).mean()))

ncc, _, st, _ = cv2.connectedComponentsWithStats(mask, 8)
aml = W * H
cand = []
for i in range(1, ncc):
    x, y, w_, h_, area = [int(v) for v in st[i]]
    if area < aml * 0.0015 or area > aml * 0.09:
        continue
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w_), min(H, y + h_)
    mc = float(cpl[y0:y1, x0:x1].mean())
    fo = float(FOC[y0:y1, x0:x1].mean())
    # 细节区排序把"是不是主体"算进去: 主体上的细节区优先, 背景上的细节区往后排
    score = mc * (min(area, aml * 0.04) ** 0.5) * (0.40 + 0.60 * fo)
    cand.append(dict(x0=x0, y0=y0, x1=x1, y1=y1, area=int(area), cpl=round(mc, 3),
                     foc=round(fo, 3), score=round(score, 2)))
cand.sort(key=lambda r: -r["score"])


def iou(a, b):
    ix = max(0, min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]))
    iy = max(0, min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]))
    inter = ix * iy
    return inter / max(1.0, (a["x1"] - a["x0"]) * (a["y1"] - a["y0"]) + (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]) - inter)


ROIS, budget = [], 0.32 * aml
for r in cand:
    if len(ROIS) >= 14:
        break
    if any(iou(r, q) > 0.55 for q in ROIS):
        continue
    a_ = (r["x1"] - r["x0"]) * (r["y1"] - r["y0"])
    if budget - a_ < 0:
        continue
    budget -= a_
    ROIS.append(r)
if not ROIS:                                  # 兜底: 整图最复杂的一小块
    ys, xs = np.unravel_index(np.argmax(cv2.blur(cpl, (kd, kd))), cpl.shape)
    half = int(min(W, H) * 0.08)
    ROIS = [dict(x0=max(0, xs - half), y0=max(0, ys - half), x1=min(W, xs + half), y1=min(H, ys + half),
                 area=(2 * half) ** 2, cpl=float(cpl[ys, xs]), score=0.0)]
ROIS.sort(key=lambda r: -(r["x1"] - r["x0"]) * (r["y1"] - r["y0"]))   # 大块先落笔, 细节后压
visr = img.copy()
for i, r in enumerate(ROIS):
    cv2.rectangle(visr, (r["x0"], r["y0"]), (r["x1"], r["y1"]), (60, 220, 255), 2)
    cv2.putText(visr, "%d c=%.2f" % (i, r["cpl"]), (r["x0"] + 4, max(14, r["y0"] + 16)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (60, 220, 255), 1, cv2.LINE_AA)
imwrite_uni(OUT + "/rois.png", visr)
print("自动 ROI %d 个, 覆盖 %.1f%%" % (len(ROIS), 100 * sum((r["x1"] - r["x0"]) * (r["y1"] - r["y0"]) for r in ROIS) / aml))
for r in ROIS:
    print("   (%4d,%4d)-(%4d,%4d) cpl=%.2f" % (r["x0"], r["y0"], r["x1"], r["y1"], r["cpl"]))

# ---------- 微细节热点: 小窗口内复杂度峰值(眼睛/嘴/小徽章), 用最细的笔压锐 ----------
km = max(13, int(round(min(W, H) / 24.0)) | 1)
sm = cv2.blur(cpl, (km, km)) * (0.30 + 0.70 * FOC)   # 峰值也要往主体上落
mrg = int(min(W, H) * 0.03)                     # 贴边的峰值多半是画框/发梢, 不是五官
sm[:mrg] = 0; sm[-mrg:] = 0; sm[:, :mrg] = 0; sm[:, -mrg:] = 0
MICRO, tmp = [], sm.copy()
half = km // 2
for _ in range(5):
    ys, xs = np.unravel_index(int(np.argmax(tmp)), tmp.shape)
    if float(tmp[ys, xs]) < 0.36:
        break
    MICRO.append(dict(x0=int(max(0, xs - half)), y0=int(max(0, ys - half)),
                      x1=int(min(W, xs + half)), y1=int(min(H, ys + half)),
                      cpl=round(float(sm[ys, xs]), 3), cx=int(xs), cy=int(ys)))
    tmp[max(0, ys - half * 2):min(H, ys + half * 2), max(0, xs - half * 2):min(W, xs + half * 2)] = 0
for m in MICRO:
    cv2.rectangle(visr, (m["x0"], m["y0"]), (m["x1"], m["y1"]), (120, 255, 120), 2)
    print("   微热点 (%4d,%4d)-(%4d,%4d) cpl=%.2f" % (m["x0"], m["y0"], m["x1"], m["y1"], m["cpl"]))
imwrite_uni(OUT + "/rois.png", visr)

# ---------- 画布底色: 取图像"亮部场"的中位色, 提亮 + 略去饱和 ----------
# 用整图亮部(而不是外框环带)取色, 缝隙里露出的就是画面自身的浅色, 不会出现灰斑
lum = lab[..., 0]
mid = np.median(lab.reshape(-1, 3), 0)                             # 全图色相(偏主调)
Lbg = float(np.clip(np.median(lum) + 26.0, 176.0, 212.0))          # 比画面中调亮一档, 但不到最亮
bg_lab = np.array([Lbg, 128.0 + (mid[1] - 128.0) * 0.45,
                   128.0 + (mid[2] - 128.0) * 0.45])
BG = lab2hex(np.clip(bg_lab, 0, 255).astype(np.uint8).tolist())
print("画布底色", BG, "LAB", [round(float(v), 1) for v in bg_lab])

meta = dict(src=SRC, slug=SLUG, W=W, H=H, k=K, bg=BG,
            bg_lab=[round(float(v), 2) for v in bg_lab],
            rois=ROIS, micro=MICRO, layers=stats,
            subj_area=round(float(sub_area), 4), subj_box=[int(v) for v in st0[best][:4]] if best else [0, 0, W, H],
            foc_mean=round(float(FOC.mean()), 3),
            cpl_mean=round(float(cpl.mean()), 3), cpl_p90=round(float(np.percentile(cpl, 90)), 3))
json.dump(meta, open(OUT + "/meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
set_current(SLUG)
print("done ->", OUT)
