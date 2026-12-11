# -*- coding: utf-8 -*-
"""笔触生成(通用 + 自适应密度)

相比上一版:
  1) 删除"平坦区拉长笔" —— 长度不再依赖 local flatness, 每笔长度在 lmin..lmax 里随机,
     遇到颜色边界(grow 的 tol)自然截断, 不再出现横跨色块的长条。
  2) 密度随局部色彩复杂度自适应 —— cplx 图(cpl 0..1):
     复杂处: 种子密、笔窄、笔短、落笔慢;  大片近似色块: 种子稀、笔宽、笔短。
  3) 通用化 —— 五官/徽章等细节区由 analyze.py 自动检出(meta.rois), 不再写死坐标。

用法: python gen.py [--slug=xxx] [--target=秒] [--dense=1.0]
"""
import cv2, numpy as np, os, json, math, sys, base64
from sp import imread_uni, resolve, parse_args

args, _pos = parse_args(sys.argv[1:])
SLUG, OUT, META = resolve(args.get("slug"))
SRC = META["src"]
DENSE = float(args.get("dense", 1.0))          # 全局密度总开关(1.0=标准)
COV_K = float(args.get("covk", 0.85))
# ★ 笔形: 细而长(只作用在主体, 背景保持原大笔)
WS = float(args.get("ws", 0.76))
LS = float(args.get("ls", 2.60))          # 判缝用的笔宽系数(1.05 太乐观 / 0.58 太保守)

img = imread_uni(SRC)
H, W = img.shape[:2]
lab_img = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)   # uint8
print("task", SLUG, W, "x", H, "dense", DENSE)

CPL = np.load(OUT + "/cplx.npy").astype(np.float32) / 255.0
EDG = np.load(OUT + "/edge.npy").astype(np.float32) / 255.0
EDGE, EPRX = EDG[0], EDG[1]                       # 轮廓强度 / 离轮廓有多近(0..1)
# ★ 主体焦点: 1=人物主体内部, 0.10=背景。整条管线的"预算分配"由它主导:
#   人物(脸/发/手/腿/脚/衣服) 高密度细笔, 背景只做粗笔概括
FOC = np.load(OUT + "/focus.npy").astype(np.float32) / 255.0
FO = cv2.GaussianBlur(FOC, (0, 0), max(2.0, min(W, H) / 220.0))
BGK = float(args.get("bgk", 0.09))               # 背景保留率(相对主体)
EK = float(args.get("ek", 0.60))                  # 轮廓带对密度的加成权重
layers = np.load(OUT + "/layers.npy")
fld = np.load(OUT + "/dir.npy")
vx, vy, coh = fld[0], fld[1], fld[2]
vx = cv2.GaussianBlur(vx, (0, 0), 3.0)
vy = cv2.GaussianBlur(vy, (0, 0), 3.0)

# ---- 细节区对比补偿: 只抬"自动检出的细节区"里的局部色阶 ----
# 锚点用中值滤波的局部色调(不是全局均值), 只抬局部反差, 不改整体明暗;
# 全图统一抬会在边缘附近放大色差(实测复杂区 dL +13), 所以按细节框加掩膜
_m = np.zeros((H, W), np.float32)
for _r in META.get("rois", []) + META.get("micro", []):
    _m[_r["y0"]:_r["y1"], _r["x0"]:_r["x1"]] = 1.0
# ★ 五官级小框单独一张: 主笔在这里必须缩成"短点", 否则一根 30px 长笔就把眼珠拉平了,
#   后面 2~3px 的微笔再也盖不回来(这是"脸一直糊"的机械原因)
_mm = np.zeros((H, W), np.float32)
for _r in META.get("micro", []):
    _mm[max(0, _r["y0"] - 6):_r["y1"] + 6, max(0, _r["x0"] - 6):_r["x1"] + 6] = 1.0
_m = cv2.GaussianBlur(_m, (0, 0), max(6.0, min(W, H) / 60.0))
_kb = max(9, (int(round(min(W, H) / 24.0)) | 1))
_l = lab_img[..., 0].astype(np.float32)
_base = cv2.medianBlur(lab_img[..., 0], min(_kb, 71)).astype(np.float32)
G = float(args.get("gain", 0.18))
# ★ 亮区(白丝袜/白裙/脚背)的形体只差 3~5 个 L 值, 常规笔触化一定抹平;
#   单独给这些"高亮+主体"的像素再拉一档局部对比, 脚趾/膝盖/纱的褶才留得下来
_bm = ((lab_img[..., 0] > 233) & (FOC > 0.12)).astype(np.float32)
_bm = cv2.GaussianBlur(_bm, (0, 0), max(3.0, min(W, H) / 200.0))
_gain = 1.0 + G * _m + 0.16 * _bm
lab_img = lab_img.copy()
lab_img[..., 0] = np.clip(_base + (_l - _base) * _gain, 0, 255).astype(np.uint8)
print("细节对比补偿: 只在细节区(覆盖 %.1f%%), 增益 1.00~%.2f" % (100 * (_m > .5).mean(), 1 + G))

rng = np.random.default_rng(11)
np.random.seed(11)

AUTO_TARGET = float(args.get("target", 0))
# ★ 全局播放倍速: speed=2 表示时长减半(5分钟→2.5分钟)。只压缩时间轴,
#   不改笔数/取色/路径/终稿, 画质零损失; 录制帧数与 HTML 同步变快。
SPEED = max(0.1, float(args.get("speed", 1.0)))


def cpl_at(x, y):
    return float(CPL[min(H - 1, max(0, int(y))), min(W - 1, max(0, int(x)))])


def sample_dir(x, y):
    xi, yi = int(x), int(y)
    if xi < 1 or yi < 1 or xi >= W - 1 or yi >= H - 1:
        return None, 0.0
    ax, ay = float(vx[yi, xi]), float(vy[yi, xi])
    n = math.hypot(ax, ay) + 1e-6
    return math.atan2(ay / n, ax / n), float(coh[yi, xi])


def settle_color(pts, jit=1.0, exact=False):
    """取笔触路径上'真实存在'的代表色: 先求中位色, 再选距其最近的若干实像素平均
       (对 L/a/b 各自求中位数会混出原图不存在的灰)"""
    idx = [(min(H - 1, max(0, int(p[1]))), min(W - 1, max(0, int(p[0])))) for p in pts]
    tmp = np.array([lab_img[y, x] for y, x in idx], np.float32)
    if exact:                       # ★ 弱边层: 不做主导色量化(否则 5 个 L 值的差会被并档抹平)
        pick = tmp.mean(0)
    elif len(tmp) >= 5:
        # ★ 取"路径上的主导色"而不是中位色: 一笔跨过色界时, 中位色会变成两个颜色
        #   之间的过渡色(画上去就是脏灰), 主导色则忠实落在其中一边, 色块才分得开
        qq = np.clip((tmp / 11.0).astype(np.int32), 0, 23)
        kk = qq[:, 0] * 576 + qq[:, 1] * 24 + qq[:, 2]
        uu, cc = np.unique(kk, return_counts=True)
        pick = tmp[kk == uu[np.argmax(cc)]].mean(0)
        if pick[0] > tmp.mean(0)[0] + 14.0:      # 防"跳白": 主导色比路径均值亮一档就退回均值
            pick = tmp.mean(0)
    else:
        med = np.median(tmp, axis=0)
        dist = np.linalg.norm(tmp - med, axis=1)
        k = max(1, min(3, len(tmp)))
        pick = tmp[np.argsort(dist)[:k]].mean(0)
    L, a, b = float(pick[0]), float(pick[1]), float(pick[2])
    L += rng.normal(0, 0.65 * jit)
    a = 128.0 + (a - 128.0) * 1.09 + rng.normal(0, 0.55 * jit)
    b = 128.0 + (b - 128.0) * 1.09 + rng.normal(0, 0.55 * jit)
    if L < 58:
        L += (58.0 - L) * 0.07
    px = np.array([[[int(np.clip(L, 0, 255)), int(np.clip(a, 0, 255)), int(np.clip(b, 0, 255))]]], np.uint8)
    r, g, bl = cv2.cvtColor(px, cv2.COLOR_LAB2RGB)[0, 0]
    return [int(r), int(g), int(bl)]


def grow(x, y, width, length, tol=16.0, hard=False, rot=0.0, lock=False, lay=None):
    """沿方向场生长, 遇强颜色边界即止(避免一笔把明暗混成一团)"""
    d, c = sample_dir(x, y)
    if d is None:
        return []
    if c < 0.12:
        d += rng.normal(0, 0.5)
    d += rot
    b0 = lab_img[int(y), int(x)].astype(np.float32)
    pts = [(x, y)]
    step = max(1.6, width * 0.30)
    n = max(2, int(length / step))
    a = d
    for _ in range(n):
        if not lock:
            ld, lc = sample_dir(x, y)
            if ld is None:
                break
            diff = (ld - a + math.pi) % (2 * math.pi) - math.pi
            a += diff * (0.30 + 0.50 * min(1.0, lc * 2))
            a += rng.normal(0, 0.035)
        nx, ny = x + math.cos(a) * step, y + math.sin(a) * step
        if not (1 <= nx < W - 1 and 1 <= ny < H - 1):
            break
        if lay is not None:
            if int(layers[int(ny), int(nx)]) != lay:
                break                                 # ★ 不跨色调层: 大笔也能保住色块边界
            if hard and EDGE[int(ny), int(nx)] > 0.72:
                break                                 # ★ 遇强轮廓线即止: 同为白色, 墙和丝袜也得分开
        if not hard:
            nl = lab_img[int(ny), int(nx)].astype(np.float32)
            if abs(nl[0] - b0[0]) > tol or (abs(nl[1] - b0[1]) + abs(nl[2] - b0[2])) > tol * 1.15:
                break
        x, y = nx, ny
        pts.append((x, y))
    return pts


def to_path(pts):
    q = [(round(p[0], 1), round(p[1], 1)) for p in pts]
    if len(q) < 2:
        return None
    if len(q) == 2:
        return "M%s,%sL%s,%s" % (q[0][0], q[0][1], q[1][0], q[1][1])
    d = "M%s,%sQ%s,%s %s,%s" % (q[0][0], q[0][1], q[1][0], q[1][1], q[2][0], q[2][1])
    for i in range(3, len(q)):
        d += "T%s,%s" % (q[i][0], q[i][1])
    return d


def flat_pts(pts, maxn=12):
    """点列降采样成扁平数组 [x,y,x,y,...]"""
    n = len(pts)
    sel = pts if n <= maxn else [pts[i] for i in np.linspace(0, n - 1, maxn).round().astype(int)]
    out = []
    for q in sel:
        out.append(int(round(q[0])))
        out.append(int(round(q[1])))
    return out


def path_len(pts):
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


strokes = []
cov = np.zeros((H, W), np.float32)
LAYER_ORDER = sorted(range(META["k"]), key=lambda i: -(META["layers"][i]["area"]))

# (wmin, wmax, lmin, lmax, grid_complex, cov_thr, keep_flat, keep_slope)
#   grid_complex: 复杂度 1.0 处的种子网格(最密), 平坦处靠 keep 抽稀
PASSES = [
    (28, 40, 2.0, 4.0, 15.5, 1.01, 0.34, 0.66),   # 铺底色(首版大刷)
    (15, 21, 2.0, 3.6, 10.3, 0.68, 0.32, 0.68),   # 中间调
    (9.5, 13.5, 2.0, 3.2, 5.6, 0.90, 0.30, 0.70),  # 细化
    (5.6, 8.0, 2.0, 2.8, 3.6, 0.985, 0.32, 0.68),    # 精修
]

for pi, (wmin, wmax, lmin, lmax, grid, prob, kf, ks) in enumerate(PASSES):
    covb = cv2.blur(cov, (5, 5))
    born = flat_n = cplx_n = 0
    for li in LAYER_ORDER:
        m = (layers == li)
        seeds = []
        for gy in np.arange(grid * 0.5, H, grid):
            for gx in np.arange(grid * 0.5, W, grid):
                jx = gx + rng.uniform(-grid * .45, grid * .45)
                jy = gy + rng.uniform(-grid * .45, grid * .45)
                ix, iy = int(jx), int(jy)
                if not (1 <= ix < W - 1 and 1 <= iy < H - 1) or not m[iy, ix]:
                    continue
                cp = float(CPL[iy, ix])
                ep = float(EPRX[iy, ix])
                fo = float(FO[iy, ix])
                ch = float(coh[iy, ix])
                # ★ 细节度 = 色彩复杂度 + 轮廓邻近度: 色彩乱的地方密, 物体/人物边界一带也密
                ds = min(1.0, cp + EK * ep)
                # 主体内光滑处(皮肤/丝袜/白裙)也保底一个细节度, 否则人物会被"抽稀"成色块
                dsf = max(ds, 0.50 * fo)
                # ★ 主体焦点: 人物身上几乎不抽稀; 背景只在"铺底色"这一遍画大笔,
                #   后面中间调/细化/精修基本跳过 -> 背景就只有粗笔概括, 笔数省下来给人物
                _bgpart = BGK * (1.0 if pi == 0 else 0.22)
                dens = _bgpart + (1.0 - _bgpart) * fo
                _pk = min(1.0, (kf + ks * dsf) * dens * (1.0 + 0.30 * fo))
                if rng.random() > _pk * DENSE:
                    continue
                # ★ 覆盖门槛也随细节度放宽: 复杂区/轮廓带允许在已经画过的地方再压几笔,
                #   平坦区仍然只有"还没盖住的空隙"才落笔 -> 色块区域笔少而整
                #   上限落在中/细笔上(1.06), 最细的精修笔只到 0.97, 避免堆成噪点
                ceil = 0.97 if pi == 3 else 1.06
                # 主体内允许在已画过的地方再压笔(要密), 背景只有真空隙才落笔(要省)
                thr = prob + (ceil - prob) * min(1.0, dsf + 0.10 * fo)
                if covb[iy, ix] < thr:
                    seeds.append((jx, jy, iy + rng.normal(0, grid), ds, ep, fo, ch))
        seeds.sort(key=lambda s: s[2])
        for (sx, sy, _, ds, ep, fo, ch) in seeds:
            # 平坦处用更宽的刷, 复杂处收窄; 贴着轮廓的笔再收一档, 边界才咬得住
            # ★ 背景再放大一档笔宽: 笔少了, 靠"一笔盖一大片"把底铺满, 不靠笔数堆
            # ★ 细: 只在主体收窄, 背景保持原宽(背景靠大笔概括, 窄了会碎成屑)
            _wsc = 1.0 - (1.0 - WS) * min(1.0, fo / 0.45)
            # ★ 长: 只在主体、且走向明确(相干度 ch)处拉长; 亮而平滑处(皮肤/丝袜/白裙)保持短笔
            _lsv = 1.0 + (LS - 1.0) * min(1.0, fo * 1.45) * (0.40 + 0.85 * ch)
            _lab0 = float(lab_img[min(H - 1, int(sy)), min(W - 1, int(sx))][0])
            if fo > 0.45 and _lab0 > 180 and min(H - 1, int(sy)) >= 0:
                cpl0 = float(CPL[min(H - 1, int(sy)), min(W - 1, int(sx))])
                if cpl0 < 0.40:
                    _lsv = min(_lsv, 1.25)
            if _m[min(H - 1, int(sy)), min(W - 1, int(sx))] > 0.5:
                _lsv = min(_lsv, 1.15)
            _inm = _mm[min(H - 1, int(sy)), min(W - 1, int(sx))] > 0.45
            w = (rng.uniform(wmin, wmax) * (1.0 + 0.08 * (1.0 - dsf)) * (1.0 - 0.20 * ep)
                 * (1.0 + 0.30 * (1.0 - fo)) * (1.0 - 0.18 * fo)) * _wsc
            w = min(w, wmax * 2.05 * _wsc)
            if _inm:                        # 五官框内: 收短 + 限宽(宽笔会整块糊掉眼珠/嘴)
                lk = 1.25
                w = min(w, 5.5)
            else:
                lk = rng.uniform(lmin, lmax) * _lsv
            # ★ 高局部对比 = 细节所在(眼珠/唇线/蕾丝/花纹/丝带边)。这里的笔必须自己收窄收短,
            #   不能指望后面 2px 的微笔来救 —— 一根 6px 长笔横穿 30px 的眼珠, 微笔再也盖不回来。
            #   自动 micro 框只取 cpl 峰值的 44px 小方块, 常落在发饰/饰品上而漏掉眼睛, 所以要按像素兜。
            if cp > 0.52:
                w = min(w, 2.6 + 6.0 * (1.0 - cp))
                lk = min(lk, 2.1)
            ln = min(w * lk * (1.0 - 0.18 * ep) * (1.0 + 0.30 * (1.0 - fo)), (110.0 + 70.0 * (1.0 - fo)) * max(1.0, _lsv * 0.85))
            _bgf = (fo < 0.45 and ep < 0.35)          # 背景且远离边界 -> 用"大笔概括"
            pts = grow(sx, sy, w, ln,
                       tol=(10.0 if _bgf else min(10.0 + w * 0.60, 16.0) * (1.0 - 0.40 * fo)),
                       lay=(None if _bgf else li), hard=False)
            if len(pts) < 2:
                continue
            ln_ = path_len(pts)
            if ln_ < max(5.0, w * 1.15):
                w = w * 0.45 + 1.0                # 撞边的碎笔收窄, 只当细节点
            strokes.append(dict(p=pi, path=to_path(pts), c=settle_color(pts, jit=0.30 + 0.26 * (1.0 - ds)), w=round(w, 2),
                                n=round(ln_, 1), x=round(sx), y=round(sy),
                                ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
            cv2.polylines(cov, [np.array(pts, np.int32)], False, 1.0, max(1, int(w * .58)), cv2.LINE_AA)
            born += 1
            if ds < 0.35:
                flat_n += 1
            elif ds > 0.6:
                cplx_n += 1
    print("pass%d strokes=%d total=%d  (平坦区 %d / 复杂区 %d)" % (pi, born, len(strokes), flat_n, cplx_n))

# ---------------- 构图轮廓: 整张图先用大笔交代出来 ----------------
# ★ 修掉"大刷阶段小面积主体留白": 主体焦点高的区域会被 _wsc 收窄, 又因为 grow 不许跨
#   色层、撞断后宽度塌成 w*0.45+1, 到按笔宽排序时就掉进后面的细笔档。
#   所以先按色层均匀撒一遍大笔: 每层有最低笔数, 宽度不随焦点收窄, 短笔也不缩宽。
LGRID = max(12.0, float(args.get("laygrid", 24.0)))
LW = max(18.0, float(args.get("layw", 34.0)))
LAY_MIN = int(args.get("laymin", 110))
lay_n = 0
for li in LAYER_ORDER:
    _ys, _xs = np.where(layers == li)
    if len(_xs) == 0:
        continue
    _want = min(len(_xs), max(LAY_MIN, int(len(_xs) / (LGRID * LGRID) * 1.25)))
    _pick = rng.choice(len(_xs), size=_want, replace=False)
    _pts0 = sorted([(float(_xs[j]), float(_ys[j])) for j in _pick], key=lambda q: (q[1], q[0]))
    for sx, sy in _pts0:
        w = LW * rng.uniform(0.88, 1.22)
        ln = w * rng.uniform(2.6, 4.0)
        pts = grow(sx, sy, w, ln, tol=22.0, lay=li, hard=False)
        if len(pts) < 2:
            # 色层很窄时仍留一道短划: 构图阶段要看到线条, 不是一枚圆点
            d0, _c0 = sample_dir(sx, sy)
            if d0 is None:
                d0 = 0.0
            r = max(4.0, w * 0.40)
            pts = [(sx - math.cos(d0) * r, sy - math.sin(d0) * r),
                   (sx + math.cos(d0) * r, sy + math.sin(d0) * r)]
        ln_ = path_len(pts)
        strokes.append(dict(p=-1, path=to_path(pts), c=settle_color(pts, jit=0.42),
                            w=round(max(w, LW * 0.88), 2), n=round(ln_, 1),
                            x=round(sx), y=round(sy),
                            ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
        lay_n += 1
print("构图轮廓 strokes=%d (每层至少 %d 笔, 大笔 %.0f~%.0f) total=%d"
      % (lay_n, LAY_MIN, LW * 0.88, LW * 1.22, len(strokes)))

# ---------------- 补洞: 覆盖不足处补中间笔 ----------------
# ★ 覆盖图必须按"真实渲染笔宽"重算: 前面的 cov 用的是半宽(w*0.58),
#   而画布上每笔实际铺开 1.18w, 半宽估计会一直"发现"本来就不存在的缝, 越补越多。
covR = np.zeros((H, W), np.float32)
for _st in strokes:
    if _st["p"] == -1:
        continue          # 构图笔只管"先画出大概", 不参与补洞/扫缝的缺口判定
    cv2.polylines(covR, [np.array(_st["pts"], np.int32)], False, 1.0,
                  max(1, int(_st["w"] * COV_K)), cv2.LINE_AA)
covb = cv2.blur(covR, (3, 3))
holes = []
for gy in np.arange(2.5, H, 4.5):
    for gx in np.arange(2.5, W, 4.5):
        ix, iy = int(gx), int(gy)
        _fo = float(FO[iy, ix])
        if covb[iy, ix] < 0.90:
            holes.append((gx + rng.uniform(-3, 3), gy + rng.uniform(-3, 3), iy + rng.normal(0, 60), _fo))
holes.sort(key=lambda x: x[2])
fill = 0
for (sx, sy, _, _fo) in holes:
    w = rng.uniform(8.0, 11.0) + 10.0 * (1.0 - _fo)
    pts = grow(sx, sy, w, min(w * rng.uniform(1.9, 2.7), 46.0),
               tol=min(7.0 + w * 0.45, 12.0), rot=math.pi / 2, lock=True)
    if len(pts) < 2:
        continue
    ln_ = path_len(pts)
    if ln_ < max(5.0, w * 1.15):
        w = w * 0.5 + 0.8
    strokes.append(dict(p=4, path=to_path(pts), c=settle_color(pts), w=round(w, 2),
                        n=round(ln_, 1), x=round(sx), y=round(sy),
                        ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
    cv2.polylines(covR, [np.array(pts, np.int32)], False, 1.0, max(1, int(w * COV_K)), cv2.LINE_AA)
    fill += 1
print("fill strokes", fill, "total", len(strokes))

# ---------------- 收尾扫缝: 细节笔之后再扫一遍漏底 ----------------
covb = cv2.blur(covR, (3, 3))
last = []
for gy in np.arange(2.0, H, 3.4):
    for gx in np.arange(2.0, W, 3.4):
        ix, iy = int(gx), int(gy)
        _fo = float(FO[iy, ix])
        if covb[iy, ix] < 0.93:
            last.append((gx + rng.uniform(-2, 2), gy + rng.uniform(-2, 2), iy + rng.normal(0, 40), _fo))
last.sort(key=lambda x: x[2])
for (sx, sy, _, _fo) in last:
    w = rng.uniform(6.5, 9.5) + 9.0 * (1.0 - _fo)
    pts = grow(sx, sy, w, min(w * rng.uniform(1.8, 2.6), 40.0),
               tol=min(6.5 + w * 0.45, 11.0), rot=math.pi / 2, lock=True)
    if len(pts) < 2:
        continue
    strokes.append(dict(p=5, path=to_path(pts), c=settle_color(pts), w=round(w, 2),
                        n=round(path_len(pts), 1), x=round(sx), y=round(sy),
                        ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
    cv2.polylines(covR, [np.array(pts, np.int32)], False, 1.0, max(1, int(w * COV_K)), cv2.LINE_AA)
print("扫缝笔", len(last), "total", len(strokes))

# ★ 顺序: 扫缝在细节之前 —— 细节笔是最细的一层(2~5px), 若后面再有 6~9px 的扫缝笔
#   盖上去, 五官会被糊平。这是前几版"脸一直糊"的真正原因。
# ---------------- 主体全域细密层 ----------------
# 腿/脚/脸/白裙这些"低对比平滑区"的 cpl 极低, 自动细节区不会选中它们,
# 可它们正是人物最要命的地方(脚趾、膝窝、丝的阴影)。这里用细长笔按网格薄铺一层,
# 笔窄且严格贴色(tol 小), 只补形体、不破坏色块。
SUB_G = float(args.get("subg", 5.0))
sub_seeds = []
for gy in np.arange(2.5, H, SUB_G):
    for gx in np.arange(2.5, W, SUB_G):
        ix, iy = int(gx), int(gy)
        if not (1 <= ix < W - 1 and 1 <= iy < H - 1):
            continue
        fo = float(FO[iy, ix])
        if fo < 0.55 or float(CPL[iy, ix]) > 0.40:
            continue
        if covR[iy, ix] > 0.96:              # 已经画实的地方不再叠
            continue
        if rng.random() > 0.80:
            continue
        sub_seeds.append((gx + rng.uniform(-2, 2), gy + rng.uniform(-2, 2), iy + rng.normal(0, 30)))
sub_seeds.sort(key=lambda s: s[2])
sub_n0 = len(strokes)
for (sx, sy, _) in sub_seeds:
    w = rng.uniform(3.2, 5.0) * (1.0 - 0.12 * float(FO[int(sy), int(sx)]))
    ln = w * rng.uniform(2.6, 4.6)
    pts = grow(sx, sy, w, ln, tol=5.0 + w * 0.55, lay=int(layers[min(H - 1, int(sy)), min(W - 1, int(sx))]))
    if len(pts) < 2:
        continue
    strokes.append(dict(p=55, path=to_path(pts), c=settle_color(pts, jit=0.16), w=round(w, 2),
                        n=round(path_len(pts), 1), x=round(sx), y=round(sy),
                        ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
    cv2.polylines(covR, [np.array(pts, np.int32)], False, 1.0, max(1, int(w * COV_K)), cv2.LINE_AA)
print("主体细密", len(strokes) - sub_n0, "total", len(strokes))

# ---------------- 自动细节区: 越复杂越密、越细、越慢 ----------------
# 先落"面积型细节区"(发丝/衣纹/小物), 再用微热点(眼睛/嘴/徽章)压最后一层锐度
# 细节笔总预算 = 已落笔数的一个比例: 照片类纹理多的图不会靠细节笔把总笔数顶爆
BASE_N = len(strokes)
BUD_AREA = max(2600.0, 0.62 * BASE_N)
BUD_MICRO = max(1200.0, 0.42 * BASE_N)
det = micro = 0
DET = [(r, False) for r in META.get("rois", [])] + [(m, True) for m in META.get("micro", [])]
for r, is_micro in DET:
    x0, y0, x1, y1 = r["x0"], r["y0"], r["x1"], r["y1"]
    mc = float(r["cpl"])
    area = max(1.0, (x1 - x0) * (y1 - y0))
    if is_micro:                       # 小窗口: 最细的笔, 遇色界即停, 落笔慢
        grid, wmin, wmax, pr, slow = 1.5, 1.7, 2.6, 1.0, 2.8
    else:                              # 面积型: 固定笔数预算(网格随框大小走), 保边界
        grid = float(np.clip(math.sqrt(area) / 22.0, 2.6, 6.5))
        wmin, wmax = grid * 0.46, grid * 0.72
        pr = 0.88
        slow = 1.0 + 1.7 * max(0.0, mc - 0.55)
    _foc = float(FO[y0:y1, x0:x1].mean())       # ★ 背景上的细节区只留很少一点
    pr *= DENSE * (0.14 + 0.86 * _foc)
    # 预算摊薄: 后面还有框没画, 就把这一步的落笔率压下来
    exp = area / (grid * grid) * pr
    left = (BUD_MICRO - micro) if is_micro else (BUD_AREA - det)
    if exp > max(1.0, left):
        pr *= max(0.0, left) / exp
    if pr < 0.02:
        continue
    seeds = []
    for gy in np.arange(y0, y1, grid):
        for gx in np.arange(x0, x1, grid):
            jx = gx + rng.uniform(-grid * .45, grid * .45)
            jy = gy + rng.uniform(-grid * .45, grid * .45)
            ix, iy = int(jx), int(jy)
            if x0 <= ix < min(x1, W) and y0 <= iy < min(y1, H) and rng.random() <= pr:
                seeds.append((jx, jy, iy + rng.normal(0, 10)))
    seeds.sort(key=lambda s: s[2])
    for (sx, sy, _) in seeds:
        w = rng.uniform(wmin, wmax)
        ln = w * rng.uniform(2.0, 3.4) if is_micro else w * rng.uniform(1.9, 3.0)
        tl = (6.5 + w * 0.55) if is_micro else min(9.0 + w * 0.55, 14.0)
        pts = grow(sx, sy, w, ln, tol=tl, hard=False)
        if len(pts) < 2:
            continue
        strokes.append(dict(p=6, path=to_path(pts), c=settle_color(pts, jit=0.22), w=round(w, 2),
                            n=round(path_len(pts), 1), x=round(sx), y=round(sy), z=mc, slow=slow,
                            ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
        det += 1
        micro += 1 if is_micro else 0
print("detail strokes", det, "(其中微笔 %d)" % micro, "total", len(strokes))


# ---------------- 弱边描摹层 ----------------
# 脚趾缝、丝袜阴影、蕾丝边这些"只差 3~6 个 L 值"的边, 强边检测(EDGE)抓不到,
# 宽笔一盖就没了。这里专门在"弱梯度"处落极细的笔, 沿边界走向走, 把它们勾出来。
_L = cv2.GaussianBlur(lab_img[..., 0].astype(np.float32), (0, 0), 1.0)
_gx = cv2.Sobel(_L, cv2.CV_32F, 1, 0, ksize=3)
_gy = cv2.Sobel(_L, cv2.CV_32F, 0, 1, ksize=3)
_gm = cv2.GaussianBlur(cv2.magnitude(_gx, _gy), (0, 0), 1.2)
we_seeds = []
for gy in np.arange(2.0, H, 3.2):
    for gx in np.arange(2.0, W, 3.2):
        ix, iy = int(gx), int(gy)
        if not (1 <= ix < W - 1 and 1 <= iy < H - 1):
            continue
        if float(FO[iy, ix]) < 0.50 and float(CPL[iy, ix]) < 0.52:
            continue
        g = float(_gm[iy, ix])
        _lo = 3.6 if _L[iy, ix] > 230 else 5.4
        if not (_lo < g < 46.0):
            continue
        if rng.random() > 0.44:
            continue
        we_seeds.append((gx + rng.uniform(-1.2, 1.2), gy + rng.uniform(-1.2, 1.2), iy + rng.normal(0, 20), g))
we_seeds.sort(key=lambda t: t[2])
we0 = len(strokes)
for (sx, sy, _, g) in we_seeds:
    w = rng.uniform(1.9, 3.2) * (1.0 + 0.18 * max(0.0, 1.0 - g / 46.0))
    ln = w * rng.uniform(2.6, 4.6)
    pts = grow(sx, sy, w, ln, tol=3.2 + w * 0.42)
    if len(pts) < 2:
        continue
    strokes.append(dict(p=56, path=to_path(pts), c=settle_color(pts, jit=0.0, exact=True), w=round(w, 2),
                        n=round(path_len(pts), 1), x=round(sx), y=round(sy),
                        ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
    cv2.polylines(covR, [np.array(pts, np.int32)], False, 1.0, max(1, int(w * COV_K)), cv2.LINE_AA)
print("弱边描摹", len(strokes) - we0, "(候选 %d) total %d" % (len(we_seeds), len(strokes)))

# ---------------- 高对比精修层(眼珠/唇线/花纹/蕾丝/丝带边) ----------------
# 主笔再窄也有 4~6px, 对一张 1080 宽原图里的 30px 眼珠来说就是"一根笔横穿"。
# 这里只在 cpl>0.68 的像素上, 用 1.2~2.2px 的笔沿梯度走一遍, 取色不做量化(保 8 个 L 值的紫阶)。
hc_seeds = []
_hg = 1.6
for gy in np.arange(1.5, H, _hg):
    for gx in np.arange(1.5, W, _hg):
        ix, iy = int(gx), int(gy)
        if not (1 <= ix < W - 1 and 1 <= iy < H - 1):
            continue
        if float(CPL[iy, ix]) < 0.68 or float(FO[iy, ix]) < 0.40:
            continue
        if rng.random() > 0.58:
            continue
        hc_seeds.append((gx + rng.uniform(-.8, .8), gy + rng.uniform(-.8, .8), iy + rng.normal(0, 16)))
hc_seeds.sort(key=lambda t: t[2])
hc0 = len(strokes)
for (sx, sy, _) in hc_seeds:
    w = rng.uniform(1.2, 2.2)
    pts = grow(sx, sy, w, w * rng.uniform(2.4, 4.0), tol=3.0)
    if len(pts) < 2:
        continue
    strokes.append(dict(p=57, path=to_path(pts), c=settle_color(pts, jit=0.0, exact=True), w=round(w, 2),
                        n=round(path_len(pts), 1), x=round(sx), y=round(sy),
                        ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
print("高对比精修", len(strokes) - hc0, "(候选 %d) total %d" % (len(hc_seeds), len(strokes)))

# ---------------- 暗线描摹层 ----------------
# 比局部背景暗 16 个 L 值以上的"细线"(脚趾缝、睫毛、发丝分界、蕾丝边、褶),
# 宽笔一盖就没。这里用 1.2~2.0px 的极细笔, 严格沿线的走向勾一遍。
_Lb = cv2.medianBlur(lab_img[..., 0], max(5, (int(round(min(W, H) / 90.0)) | 1)))
_dk = (cv2.GaussianBlur(_Lb.astype(np.float32) - lab_img[..., 0].astype(np.float32), (0, 0), 0.8)) > 15.0
_dk = _dk & ((FO > 0.45) | ((CPL > 0.40) & (EPRX > 0.20)))
dk_seeds = []
for gy in np.arange(1.5, H, 2.0):
    for gx in np.arange(1.5, W, 2.0):
        ix, iy = int(gx), int(gy)
        if not (1 <= ix < W - 1 and 1 <= iy < H - 1):
            continue
        _pb = 0.64 if float(lab_img[iy, ix][0]) > 228 else 0.50
        if not _dk[iy, ix] or rng.random() > _pb:
            continue
        dk_seeds.append((gx + rng.uniform(-1, 1), gy + rng.uniform(-1, 1), iy + rng.normal(0, 18)))
dk_seeds.sort(key=lambda t: t[2])
dk0 = len(strokes)
for (sx, sy, _) in dk_seeds:
    w = rng.uniform(1.0, 1.9)
    pts = grow(sx, sy, w, w * rng.uniform(3.0, 6.0), tol=4.5)
    if len(pts) < 2:
        continue
    strokes.append(dict(p=58, path=to_path(pts), c=settle_color(pts, jit=0.02, exact=True), w=round(w, 2),
                        n=round(path_len(pts), 1), x=round(sx), y=round(sy),
                        ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
print("暗线描摹", len(strokes) - dk0, "(候选 %d) total %d" % (len(dk_seeds), len(strokes)))

# ---------------- 轮廓描边: 沿物体/人物边界再压一层细短笔 ----------------
# 前四遍已经按"轮廓邻近度"加密了种子; 这一遍专门"咬边":
# 只贴在强边界上, 笔极窄极短, 方向沿结构张量切向(边界走向),
# 让轮廓是清楚的线, 而不是被上一遍的宽笔刷糊掉。
covb = cv2.blur(covR, (3, 3))
ec = []
es = np.arange(1.5, max(2.5, W - 1.5), 2.4)
for gy in np.arange(1.5, max(2.5, H - 1.5), 2.4):
    iy = int(gy)
    for gx in es:
        ix = int(gx)
        e = float(EDGE[iy, ix])
        if e < 0.42:
            continue
        if float(FO[iy, ix]) < 0.45 and e < 0.80:     # 背景只描最硬的边, 其余留给粗笔概括
            continue
        ec.append((gx + rng.uniform(-1.6, 1.6), gy + rng.uniform(-1.6, 1.6), iy, e))
BUD_EDGE = int(0.46 * BASE_N)
if len(ec) > BUD_EDGE:                      # 超出预算就按比例抽样, 保持沿轮廓均匀分布
    keep = BUD_EDGE / len(ec)
    ec = [t for t in ec if rng.random() < keep]
ec.sort(key=lambda t: t[2])
edg = 0
for (sx, sy, _, e) in ec:
    _fo7 = float(FO[min(H - 1, int(sy)), min(W - 1, int(sx))])
    w = rng.uniform(1.4, 2.4) * (1.0 + 0.22 * (1.0 - e)) * (1.0 - 0.14 * _fo7)   # 勾边细到 2px, 脚趾缝/睫毛/蕾丝才分得开
    ln = w * rng.uniform(3.0, 5.2)
    pts = grow(sx, sy, w, ln, tol=6.5 + w * 0.55)
    if len(pts) < 2:
        continue
    strokes.append(dict(p=7, path=to_path(pts), c=settle_color(pts, jit=0.12, exact=True), w=round(w, 2),
                        n=round(path_len(pts), 1), x=round(sx), y=round(sy), z=e,
                        ex=round(pts[-1][0]), ey=round(pts[-1][1]), pts=pts))
    cv2.polylines(covR, [np.array(pts, np.int32)], False, 1.0, max(1, int(w * COV_K)), cv2.LINE_AA)
    edg += 1
print("轮廓描边", edg, "(候选 %d) total %d" % (len(ec), len(strokes)))

# ---------------- 质量自检: 模拟画布 vs 原图 ----------------
BGC = META["bg"]
_bg = np.array([int(BGC[5:7], 16), int(BGC[3:5], 16), int(BGC[1:3], 16)], np.uint8)   # RGB
sim = np.full((H, W, 3), _bg[::-1], np.uint8)                                          # BGR
for st in strokes:
    cv2.polylines(sim, [np.array(st["pts"], np.int32)], False,
                  (st["c"][2], st["c"][1], st["c"][0]), max(1, int(st["w"] * .95)), cv2.LINE_AA)
lab_s = cv2.cvtColor(sim, cv2.COLOR_BGR2LAB).astype(np.float32)
lab_t = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
err = np.abs(lab_s - lab_t).max(2)
print("模拟画布: 平均色差 %.1f,  >8 的像素 %.1f%%,  L 均值 %.1f vs 原图 %.1f,  Lσ %.1f vs %.1f"
      % (err.mean(), 100 * (err > 8).mean(), lab_s[:, :, 0].mean(), lab_t[:, :, 0].mean(),
         lab_s[:, :, 0].std(), lab_t[:, :, 0].std()))


# ---------------- 密度自检: 复杂区 vs 平坦区 ----------------
flat_area = float((CPL < 0.35).sum())
cplx_area = float((CPL > 0.60).sum())
flat_n = sum(1 for s in strokes if CPL[min(H - 1, s["y"]), min(W - 1, s["x"])] < 0.35)
cplx_n = sum(1 for s in strokes if CPL[min(H - 1, s["y"]), min(W - 1, s["x"])] > 0.60)
sub_area2 = float((FO > 0.5).mean())
sub_n = sum(1 for s in strokes if FO[min(H - 1, s["y"]), min(W - 1, s["x"])] > 0.5)
bg_area2 = max(1.0, H * W - sub_area2 * H * W)
print("密度: 主体(人物) %.0f 笔/万像素 vs 背景 %.0f 笔/万像素  (%.1fx),  主体占画面 %.1f%%, 占笔数 %.1f%%"
      % (1e4 * sub_n / max(1.0, sub_area2 * H * W), 1e4 * (len(strokes) - sub_n) / bg_area2,
         (sub_n / max(1.0, sub_area2 * H * W)) / max(1e-9, (len(strokes) - sub_n) / bg_area2),
         100 * sub_area2, 100.0 * sub_n / max(1, len(strokes))))

edge_area = float((EPRX > 0.5).sum())
edge_n = sum(1 for s in strokes if EPRX[min(H - 1, s["y"]), min(W - 1, s["x"])] > 0.5)
print("密度: 轮廓带 %.0f 笔/万像素 vs 非轮廓区 %.0f 笔/万像素 (%.1fx)"
      % (1e4 * edge_n / max(1.0, edge_area),
         1e4 * (len(strokes) - edge_n) / max(1.0, H * W - edge_area),
         (edge_n / max(1.0, edge_area)) / max(1e-9, (len(strokes) - edge_n) / max(1.0, H * W - edge_area))))
print("密度: 平坦区 %.0f 笔/万像素, 复杂区 %.0f 笔/万像素  (倍率 %.1fx)"
      % (1e4 * flat_n / max(1.0, flat_area), 1e4 * cplx_n / max(1.0, cplx_area),
         (cplx_n / max(1.0, cplx_area)) / max(1e-9, flat_n / max(1.0, flat_area))))

# ---------------- 笔序: 全局从粗到细 ----------------
# 真实油画是「大刷铺底 → 中笔塑形 → 尖笔勾细节」。原来按功能阶段排(p 升序),
# 细笔之后还会冒出扫缝/补洞的粗笔, 观感反复(用户反馈的正是这一点)。
# 这里按笔宽分档重排: 档与档之间严格由粗到细, 档内按 y 从上往下扫, 像真实作画。
WSTEPS = [1.7, 2.3, 3.0, 4.0, 5.2, 6.8, 8.8, 11.5, 15.0, 19.5, 25.5, 34.0, 1e9]
WNAMES = ["尖笔勾线", "极细笔", "细笔", "小笔", "窄笔", "中细笔",
          "中笔", "阔笔", "大笔", "大刷", "大刷铺底", "板刷", "铺底大板"]


def _wbin(w):
    i = 0
    while i < len(WSTEPS) - 1 and w > WSTEPS[i]:
        i += 1
    return i


for s in strokes:
    # 构图笔固定最粗档, 且强制排在整条序列最前面(不受层内撞断影响的宽度束缚)
    s["_wb"] = 12 if s["p"] == -1 else _wbin(float(s["w"]))
# 档内先短后长: 1~2px 的短点若压在最上层, 就是一层碎屑(第二张图的鼻梁/指缝就是这么糊的);
# 长笔(勾边、暗线、轮廓)才是"最后一笔", 让它们落在每档的末尾。
ORDER = args.get("order", "w2")
if ORDER == "p":
    strokes.sort(key=lambda s: s["p"])            # A/B 对照用: 回到按生成阶段排
elif ORDER == "w2":
    # ★ 勾边层(高对比精修/暗线/轮廓收边)从粗细序列里抽出来, 永远压在最后;
    # ★ 构图层 p=-1 永远在最前: 先把整张图大致形状交代完, 再进入粗→细的正篇。
    strokes.sort(key=lambda s: (1 if s["p"] in (57, 58, 7) else 0,
                                0 if s["p"] == -1 else 1,
                                -_wbin(float(s["w"])),
                                -s["n"] if s["p"] == -1 else s["n"]))
    # 构图笔按"先长划后短划"排: 上一版用档内统一的先短后长, 结果开头 8 秒
    # 全是撞断后的短点(中位 11px), 看起来像点彩而不是运笔。
else:
    strokes.sort(key=lambda s: (-s["_wb"], -s["n"] if s["p"] == -1 else s["n"]))
_hist = {}
for s in strokes:
    _hist[s["_wb"]] = _hist.get(s["_wb"], 0) + 1
print("笔宽分档(粗→细): " + " · ".join("%s %d" % (WNAMES[k], _hist[k]) for k in sorted(_hist, reverse=True)))

# ---------------- 时序 ----------------
TARGET = AUTO_TARGET if AUTO_TARGET > 0 else float(np.clip(len(strokes) * 0.0059, 60.0, 240.0))
BASEDUR = {-1: 20.0, 0: 27.0, 1: 12.0, 2: 9.0, 3: 8.0, 4: 10.0, 5: 8.0, 55: 7.0, 6: 9.0, 56: 6.0, 57: 4.5, 58: 5.0, 7: 7.0}
for s in strokes:
    base = BASEDUR.get(s["p"], 9.0)
    if s["p"] == 6:
        base *= s.get("slow", 1.0)
    # ★ 宽笔给更长的动作时间: 大刷抹一下本来就要比尖笔点一下慢。
    #   不这么做的话, 几百支大刷只占片头 6% 时长, \"从粗到细\"一闪就过。
    base *= 0.55 + 0.85 * min(1.0, float(s["w"]) / 22.0)
    s["dur"] = base
raw = sum(s["dur"] for s in strokes)
scale = (TARGET * 1000) / max(1.0, raw)
t = 0.0
stage_t = {}
for i, s in enumerate(strokes):
    s["s"] = round(t, 1)
    s["dur"] = round(max(2.5, s["dur"] * scale), 1)
    if s["_wb"] not in stage_t:
        stage_t[s["_wb"]] = s["s"]
    s["e"] = s["s"] + s["dur"]
    t += s["dur"]
    if i and ORDER != "p" and strokes[i - 1]["_wb"] != s["_wb"]:
        t += 120.0            # 换笔档时停顿一下, 层次感更强
total_ms = t
# ★ 全局倍速: 整条时间轴等比压缩(含 s/e/dur 与换档停顿), 笔序/取色/终稿不变。
#   放在阶段表与导出之前, 让阶段时间、总时长、播放器、录制帧数一起同步。
#   dur 下限也跟着除(原来 2.5ms, speed=2 -> 1.25ms), 否则 77% 卡在下限的细笔压不动。
if SPEED != 1.0:
    for s in strokes:
        s["s"] = round(s["s"] / SPEED, 2)
        s["dur"] = round(max(0.05, s["dur"] / SPEED), 2)
        s["e"] = round(s["s"] + s["dur"], 2)
    total_ms = total_ms / SPEED
    print("播放倍速 %.2fx -> 时长 %.1fs" % (SPEED, total_ms / 1000))
print("strokes=%d duration=%.1fs avg=%.1fms/笔" % (len(strokes), total_ms / 1000, total_ms / len(strokes)))
_tt = {}
for s in strokes:
    _tt[s["_wb"]] = _tt.get(s["_wb"], 0.0) + s["dur"]
print("档位时长: " + " · ".join("%s %.0f%%" % (WNAMES[k], 100 * _tt[k] / total_ms)
                              for k in sorted(_tt, reverse=True)))

# ---------------- 导出 ----------------
# 播放器的阶段名 = "此刻正在用什么笔": 按笔序等分 12 段, 用段内中位宽度的档名
NB = 12
stages = []
_lay = [x for x in strokes if x["p"] == -1]
_rest = [x for x in strokes if x["p"] != -1]
if _lay:
    stages.append(dict(name="构图轮廓", t0=round(_lay[0]["s"]), t1=round(_lay[-1]["e"])))
for _i in range(NB):
    _a = int(len(_rest) * _i / NB)
    if _a >= len(_rest):
        break
    _b = max(_a + 1, int(len(_rest) * (_i + 1) / NB))
    _seg = _rest[_a:_b]
    _md = float(np.median([x["w"] for x in _seg]))
    stages.append(dict(name=WNAMES[_wbin(_md)], t0=round(_seg[0]["s"]), t1=round(_seg[-1]["e"])))
data = [[s["path"], "rgb(%d,%d,%d)" % tuple(s["c"]), s["w"], s["s"], s["dur"], s["n"],
         s["x"], s["y"], s.get("ex", 0), s.get("ey", 0), flat_pts(s["pts"])] for s in strokes]

tw = min(940, W)
th = int(round(H * tw / W))
thumb = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
_, buf = cv2.imencode(".jpg", thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 93])
ref_b64 = base64.b64encode(buf.tobytes()).decode()

json.dump(dict(ref=ref_b64, refw=tw, refh=th,
               paint=dict(W=W, H=H, dur=int(total_ms), n=len(strokes), bg=META["bg"],
                          cpl=round(float(CPL.mean()), 2), stages=stages, strokes=data)),
          open(OUT + "/data.json", "w"), separators=(",", ":"))

parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d">' % (W, H),
         '<rect width="%d" height="%d" fill="%s"/>' % (W, H, META["bg"])]
for s in strokes:
    parts.append('<path d="%s" fill="none" stroke="rgb(%d,%d,%d)" stroke-width="%s" stroke-linecap="round"/>'
                 % (s["path"], s["c"][0], s["c"][1], s["c"][2], s["w"]))
parts.append("</svg>")
open(OUT + "/strokes.svg", "w", encoding="utf-8").write("".join(parts))
print("wrote data.json %.1f MB; strokes.svg %.1f MB"
      % (os.path.getsize(OUT + "/data.json") / 1048576, os.path.getsize(OUT + "/strokes.svg") / 1048576))
print("done")
