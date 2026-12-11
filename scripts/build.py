# -*- coding: utf-8 -*-
"""把 data.json 注入模板, 产出单文件播放器
用法: python build.py [--slug=xxx]
"""
import json, os, sys
from sp import resolve, parse_args

args, _ = parse_args(sys.argv[1:])
SLUG, OUT, META = resolve(args.get("slug"))

data = json.load(open(OUT + "/data.json", encoding="utf-8"))
tpl = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.html"), encoding="utf-8").read()
for _s in data["paint"]["strokes"]:
    _s[0] = 0                      # path 只用于导出 svg, 播放器走点列

js = json.dumps(data, separators=(",", ":"))
html = tpl.replace("__DATA_JSON__", js)
out = OUT + "/player.html"
open(out, "w", encoding="utf-8").write(html)
print("player.html %.2f MB; strokes %d; %dx%d; bg %s"
      % (os.path.getsize(out) / 1048576, data["paint"]["n"], META["W"], META["H"], META["bg"]))
