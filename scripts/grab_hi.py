# -*- coding: utf-8 -*-
"""截"画完的终稿", 但走 canvas.toDataURL 取内在分辨率(SS=2), 不受版面缩放影响。
用法: python grab_hi.py [--slug=xxx] [--tag=final]
"""
import asyncio, sys, base64
import numpy as np, cv2
from playwright.async_api import async_playwright
from sp import imread_uni, imwrite_uni, resolve, parse_args, VIDEO_W, VIDEO_H

args, _ = parse_args(sys.argv[1:])
SLUG, OUT, META = resolve(args.get("slug"))
TAG = args.get("tag", "final")


async def grab():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--force-color-profile=srgb", "--disable-lcd-text"])
        pg = await b.new_page(viewport={"width": VIDEO_W, "height": VIDEO_H}, device_scale_factor=1)
        pg.on("pageerror", lambda e: print("PAGEERR", e))
        await pg.goto("file:///" + (OUT + "/player.html").replace("\\", "/") + "?capture=1")
        await pg.wait_for_function("window.__ready === true", timeout=120000)
        await pg.wait_for_timeout(1200)
        await pg.evaluate("window.__seek(window.__dur)")
        await pg.wait_for_timeout(1200)
        url = await pg.evaluate("document.getElementById('base').toDataURL('image/png')")
        await b.close()
        return url


url = asyncio.run(grab())
raw = base64.b64decode(url.split(",", 1)[1])
im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
print("shot", im.shape)
W, H = META["W"], META["H"]
if im.shape[1] != W or im.shape[0] != H:
    im = cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA)
imwrite_uni(OUT + "/canvas_%s.png" % TAG, im)
print("ok ->", OUT + "/canvas_%s.png" % TAG)
