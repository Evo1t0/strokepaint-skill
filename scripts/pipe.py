# -*- coding: utf-8 -*-
"""逐笔重绘 一键管线: 缩放工作副本 -> 分析 -> 生成笔触 -> 打包播放器 -> 终稿截图/对比图 ->(可选)录屏

用法:
    python pipe.py <图片路径> [选项]

要点选项:
    --px=1600        工作分辨率(长边); 不缩放就加 --px=0
    --out=<目录>     产物根目录(默认 <当前目录>/strokepaint_out)
    --still=1        出终稿 PNG + 对比图 + 细节四联(=1 默认开; 只要数据就 --still=0)
    --record=0       不录 MP4(默认就录; 视口固定 2560x1440, 竖图也左右排列)
    --fps=60 --workers=4 --name=xxx.mp4
    --k=5            k-means 色层数
    --dense=1.0      全局密度总开关(1.15 更密/更慢)
    --ws=0.76       笔宽系数(主体)    --ls=2.60 笔长系数(主体)
    --bgk=0.09      背景保留率(越小背景越概括)
    --boxes="名字:x0,y0,x1,y1;..."  细节四联的裁剪框(不给就自动挑五官热点)
    --suffix=名字    交付文件后缀(默认用图片 slug)
    --keep=1         保留全部中间文件(默认清理, 只留视频 + 播放器 HTML)
"""
import os, json, subprocess, sys, shutil
import cv2, numpy as np
from sp import (parse_args, slug_of, imread_uni, imwrite_uni,
                OUTROOT, DELIVER, VIDEO_W, VIDEO_H)

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
args, pos = parse_args(sys.argv[1:])
if not pos:
    raise SystemExit(__doc__)

SRC = os.path.abspath(pos[0])
if not os.path.isfile(SRC):
    raise SystemExit("读不到图片: " + SRC)
if args.get("out"):
    OUTROOT = os.path.abspath(args["out"])
    DELIVER = os.path.join(OUTROOT, "deliver")
os.makedirs(OUTROOT, exist_ok=True)
os.environ["STROKE_OUT"] = OUTROOT

SLUG = slug_of(SRC)
SUF = args.get("suffix") or SLUG
PX = int(float(args.get("px", 1600) or 0))
K = args.get("k", "5")


def run(mod, *a, **kw):
    cmd = [PY, os.path.join(HERE, mod)] + [str(x) for x in a]
    print("\n$ " + os.path.basename(mod) + " " + " ".join(str(x) for x in a), flush=True)
    r = subprocess.run(cmd, cwd=HERE, env=os.environ.copy(), **kw)
    if r.returncode != 0:
        raise SystemExit("%s 失败 (exit %d)" % (mod, r.returncode))


# ---------- 1) 工作副本: 顺带解决超大图/中文路径/带 alpha 的问题 ----------
im = imread_uni(SRC)
if im is None:
    raise SystemExit("解码失败: " + SRC)
h, w = im.shape[:2]
if PX and max(w, h) > PX:
    sc = float(PX) / max(w, h)
    work = cv2.resize(im, (max(1, int(round(w * sc))), max(1, int(round(h * sc)))),
                      interpolation=cv2.INTER_AREA)
elif PX and max(w, h) < PX * 0.75:      # 太小的图先上采样, 不然笔宽相对太粗
    sc = float(PX) / max(w, h)
    work = cv2.resize(im, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_CUBIC)
else:
    work = im
_sd = os.path.join(OUTROOT, "_src")
os.makedirs(_sd, exist_ok=True)
WORK = os.path.join(_sd, SLUG + ".png")
imwrite_uni(WORK, work)
print("工作副本 %dx%d -> %s" % (work.shape[1], work.shape[0], WORK))

# ---------- 2) 分析与生成 ----------
run("analyze.py", "--src=" + WORK, "--slug=" + SLUG, "--k=" + str(K))
_p = []
for k in ("target", "speed", "dense", "ws", "ls", "bgk", "covk", "ek", "gain", "order",
          "laygrid", "layw", "laymin"):
    if k in args:
        _p.append("--%s=%s" % (k, args[k]))
run("gen.py", "--slug=" + SLUG, *_p)
run("build.py", "--slug=" + SLUG)

# ---------- 3) 终稿图(默认出) ----------
if args.get("still", "1") not in ("0", "", "no"):
    run("grab_hi.py", "--slug=" + SLUG, "--tag=final")
    _s = []
    if args.get("boxes"):
        _s.append("--boxes=" + args["boxes"])
    run("mk_sheet.py", "--slug=" + SLUG, "--tag=final", "--suffix=" + SUF, *_s)
    # 终稿与播放器各复制一份到总交付目录, 方便一次取走
    os.makedirs(DELIVER, exist_ok=True)
    for _f, _n in (("canvas_final.png", "成品_%s.png" % SUF), ("player.html", "播放器_%s.html" % SUF)):
        _src = os.path.join(OUTROOT, SLUG, _f)
        if os.path.exists(_src):
            dst = os.path.join(DELIVER, _n)
            open(dst, "wb").write(open(_src, "rb").read())
            print("复制 ->", dst)

# ---------- 4) 可选录屏 ----------
if args.get("record", "1") not in ("0", "", "no"):
    # 视频统一由 sp.py 的 VIDEO_W/VIDEO_H 决定（竖图也左右排列）
    _vs = "%dx%d" % (VIDEO_W, VIDEO_H)
    name = args.get("name") or ("%s_%s.mp4" % (SUF, _vs))
    run("record_par.py", args.get("fps", 60), args.get("workers", 4), name, "--slug=" + SLUG)
    _mp4 = os.path.join(OUTROOT, SLUG, name)
    if os.path.exists(_mp4):
        os.makedirs(DELIVER, exist_ok=True)
        dst = os.path.join(DELIVER, "视频_%s" % name)
        open(dst, "wb").write(open(_mp4, "rb").read())
        print("复制 ->", dst)

# ---------- 5) 精简交付: deliver/ 里只留渲染视频 + 播放器 HTML ----------
# player.html 已把笔触数据整份内嵌, 删掉 data.json/npy/分析图照样能独立播放;
# 视频已烧录完成, 分片 _shards 和工作副本也没用了。--keep=1 可保留全部中间文件。
if args.get("keep", "0") in ("0", "", "no"):
    work = os.path.join(OUTROOT, SLUG)
    os.makedirs(DELIVER, exist_ok=True)
    # 先把播放器补进 deliver (still=0 跳过截图时也要有), 再删工作目录才不会丢
    _php = os.path.join(work, "player.html")
    _dst = os.path.join(DELIVER, "播放器_%s.html" % SUF)
    if os.path.exists(_php) and not os.path.exists(_dst):
        open(_dst, "wb").write(open(_php, "rb").read())
    # deliver 只留 html + mp4
    for f in os.listdir(DELIVER):
        p = os.path.join(DELIVER, f)
        if os.path.isfile(p) and not (f.endswith(".html") or f.endswith(".mp4")):
            os.remove(p)
        elif os.path.isdir(p):
            shutil.rmtree(p)
    # 删掉整个工作目录 / 工作副本 / 任务标记
    for p in (work, os.path.join(OUTROOT, "_src"), os.path.join(OUTROOT, "_current.txt")):
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.isfile(p):
            os.remove(p)
    print("\n已清理中间文件, 交付目录只保留:")
    for f in sorted(os.listdir(DELIVER)):
        print("  保留 ->", os.path.join(DELIVER, f))

print("\n全部完成 -> " + os.path.join(OUTROOT, SLUG))
print("交付目录   -> " + DELIVER)
