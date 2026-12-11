# -*- coding: utf-8 -*-
"""手动一键入口: python draw.py <图片路径> [选项]

等价于调用 pipe.py，但默认输出到 <当前目录>/strokepaint_out、默认录 MP4。
视频固定 2560×1440（竖图也左右并排），尺寸只在 sp.py 的 VIDEO_W/VIDEO_H 里定义。
支持 pipe.py 的全部 --key=value 参数；额外快捷开关：

    --no-record        只要图，不要 MP4（等价 --record=0）
    --px=2400          工作副本长边（正式交付推荐 2400）
    --out=目录         改输出根目录
    --suffix=名字      交付文件后缀（默认取图片文件名）
    --name=xx.mp4      指定视频文件名
    --dense=1.0        笔密度

示例:
    python draw.py "D:/pic/立绘.png" --px=2400
    python draw.py "D:/pic/立绘.png" --px=900 --no-record
    python draw.py "D:/pic/立绘.png" --out="D:/out" --suffix=立绘 --no-record
"""
import os, sys, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.join(HERE, "pipe.py")


def main():
    a = list(sys.argv[1:])
    if not a or a[0].startswith("--"):
        print(__doc__)
        return 2
    if "--no-record" in a:
        a.remove("--no-record")
        a.append("--record=0")
    if not any(x.startswith("--out=") for x in a):
        a.append("--out=" + os.path.join(os.getcwd(), "strokepaint_out"))
    cmd = [sys.executable, PIPE] + a
    print("调用: " + " ".join('"%s"' % x if " " in x else x for x in cmd))
    try:
        return subprocess.call(cmd, cwd=HERE)
    except KeyboardInterrupt:
        print("\n已中断")
        return 130


if __name__ == "__main__":
    sys.exit(main())
