# -*- coding: utf-8 -*-
"""通用管线小工具: 路径约定 / 中文路径读写 / 参数解析 / 当前任务(slug)

目录约定:
    out/<slug>/meta.json     分析结果(尺寸/底色/自动 ROI)
    out/<slug>/layers.npy    5 层分区
    out/<slug>/dir.npy       结构张量方向场 (vx, vy, coherence)
    out/<slug>/cplx.npy      复杂度图 (uint8, 0-255: 0=大片近似色, 255=色彩杂乱细节)
    out/<slug>/data.json     笔触时序
    out/<slug>/player.html   单文件播放器
    out/_current.txt         最近一次分析的 slug (其余脚本默认读它)
"""
import os, sys, json, hashlib
import cv2, numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
# ★ 视频导出尺寸唯一来源: 所有脚本都从这里读, 不再按画幅自适应
VIDEO_W, VIDEO_H = 2560, 1440
# 输出目录: 环境变量 STROKE_OUT 优先, 否则 <当前目录>/strokepaint_out
# (技能目录只放代码, 所有产物都落在用户工程目录里)
OUTROOT = os.environ.get("STROKE_OUT") or os.path.join(os.getcwd(), "strokepaint_out")
DELIVER = os.path.join(OUTROOT, "deliver")
CURRENT = os.path.join(OUTROOT, "_current.txt")
os.makedirs(OUTROOT, exist_ok=True)


def imread_uni(path):
    return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite_uni(path, im, params=None):
    ext = os.path.splitext(path)[1].lower() or ".png"
    ok, buf = cv2.imencode(ext, im, params or [])
    if ok:
        buf.tofile(path)
    return ok


def slug_of(src):
    """把任意文件名压成安全 ASCII 目录名"""
    base = os.path.splitext(os.path.basename(src))[0]
    keep = "".join(c if (c.isascii() and (c.isalnum() or c in "-_")) else "_" for c in base)
    keep = "_".join([p for p in keep.split("_") if p])[:40]
    if not base.isascii():
        keep = "img_" + hashlib.md5(src.encode("utf-8")).hexdigest()[:8]
    return keep or "img"


def parse_args(argv):
    """--k=v 形式; 其余进 pos"""
    a, pos = {}, []
    for t in argv:
        if t.startswith("--"):
            k, _, v = t[2:].partition("=")
            a[k] = v if v != "" else "1"
        else:
            pos.append(t)
    return a, pos


def current_slug():
    if os.path.exists(CURRENT):
        s = open(CURRENT, encoding="utf-8").read().strip()
        if s and os.path.isfile(os.path.join(OUTROOT, s, "meta.json")):
            return s
    cand = [d for d in sorted(os.listdir(OUTROOT))
            if os.path.isfile(os.path.join(OUTROOT, d, "meta.json"))]
    if not cand:
        raise SystemExit("out/ 下没有已分析的任务, 先跑: python analyze.py <图片>")
    return cand[-1]


def resolve(slug=None):
    """返回 (slug, outdir, meta)"""
    slug = slug or current_slug()
    d = os.path.join(OUTROOT, slug)
    if not os.path.isfile(os.path.join(d, "meta.json")):
        raise SystemExit("找不到任务 %s (缺 meta.json)" % slug)
    meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
    return slug, d, meta


def set_current(slug):
    os.makedirs(OUTROOT, exist_ok=True)
    open(CURRENT, "w", encoding="utf-8").write(slug)


def lab2hex(lab):
    px = np.array([[lab]], np.uint8)
    r, g, b = cv2.cvtColor(px, cv2.COLOR_LAB2RGB)[0, 0]
    return "#%02x%02x%02x" % (int(r), int(g), int(b))
