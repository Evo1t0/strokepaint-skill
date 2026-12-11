# -*- coding: utf-8 -*-
"""
并行分片录制: 把总帧序列切成 W 段, W 个浏览器实例同时录, 最后 ffmpeg 拼接。
实测 4 路 ≈ 3.45x 加速 (单路 25 帧/s -> 86 帧/s)。
用法: python record_par.py [fps] [workers] [outname] [--slug=xxx]
"""
import asyncio, base64, json, os, subprocess, sys, time
from playwright.async_api import async_playwright
from sp import resolve, parse_args, VIDEO_W, VIDEO_H

HERE = os.path.dirname(os.path.abspath(__file__))
_args, _pos = parse_args(sys.argv[1:])
SLUG, OUTDIR, META = resolve(_args.get("slug"))
URL = "file:///" + (OUTDIR + "/player.html").replace("\\", "/") + "?capture=1"
FPS = int(_pos[0]) if len(_pos) > 0 else 60
WORKERS = int(_pos[1]) if len(_pos) > 1 else 4
OUTNAME = _pos[2] if len(_pos) > 2 else "paint_par.mp4"
OUT = os.path.join(OUTDIR, OUTNAME)
TMP = os.path.join(OUTDIR, "_shards")

# ---- 固定导出 2560x1440 ----
# 竖图也左右并排, 所以无论原图画幅如何都录同一横版视口
# 尺寸来自 sp.py, 改一处即可全管线生效
VW, VH = VIDEO_W, VIDEO_H
VW -= VW % 2
VH -= VH % 2            # h264 要求偶数

ENCODERS = {
    "nvenc": ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr",
              "-cq", "16", "-b:v", "0", "-spatial-aq", "1", "-rc-lookahead", "20"],
    "qsv": ["-c:v", "h264_qsv", "-preset", "slower", "-global_quality", "20"],
    "x264": ["-c:v", "libx264", "-preset", "slow", "-crf", "17", "-x264-params", "aq-mode=3"],
}


def ffmpeg_cmd(enc, out):
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(FPS), "-i", "-",
            *ENCODERS[enc], "-vf", "scale=in_range=full:out_range=tv,format=yuv420p",
            "-pix_fmt", "yuv420p", "-color_range", "tv", "-r", str(FPS),
            "-movflags", "+faststart", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-colorspace", "bt709", "-g", str(FPS * 2), out]


async def pick_encoder(p):
    """探测可用的硬件编码器(起一次浏览器上下文前先试 ffmpeg)"""
    for enc in ("nvenc", "qsv", "x264"):
        pr = subprocess.Popen(ffmpeg_cmd(enc, os.devnull if os.name != "nt" else "NUL"),
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE)
        await asyncio.sleep(0.4)
        if pr.poll() is None:
            pr.stdin.close()
            pr.wait()
            return enc
        pr.stderr.read()
    return "x264"


async def shard(p, idx, f0, f1, dur, pre, enc, bar):
    browser = await p.chromium.launch(args=[
        "--force-color-profile=srgb", "--disable-lcd-text",
        "--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--use-angle=d3d11",
    ])
    page = await browser.new_page(viewport={"width": VW, "height": VH}, device_scale_factor=1)
    await page.goto(URL)
    await page.wait_for_function("window.__ready === true", timeout=60000)
    await page.wait_for_timeout(700)

    cdp = await page.context.new_cdp_session(page)
    await cdp.send("Page.enable")

    out = f"{TMP}/{idx:02d}.mp4"
    proc = subprocess.Popen(ffmpeg_cmd(enc, out), stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 预热: 把起始时刻之前的笔一次性画到 base canvas (分片第一帧即正确状态)
    t_start = max(0.0, min(dur, (f0 - pre) * 1000.0 / FPS))
    if t_start > 0:
        await page.evaluate("t => window.__seek(t)", t_start)

    for f in range(f0, f1):
        t = max(0.0, min(dur, (f - pre) * 1000.0 / FPS))
        await page.evaluate("t => window.__seek(t)", t)
        shot = await cdp.send("Page.captureScreenshot",
                              {"format": "jpeg", "quality": 92, "optimizeForSpeed": True})
        proc.stdin.write(base64.b64decode(shot["data"]))
        bar[idx] += 1

    proc.stdin.close()
    proc.wait()
    await browser.close()
    return out


async def main():
    os.makedirs(TMP, exist_ok=True)
    for f in os.listdir(TMP):
        os.remove(os.path.join(TMP, f))

    async with async_playwright() as p:
        probe = await p.chromium.launch()
        pg = await probe.new_page(viewport={"width": VW, "height": VH})
        await pg.goto(URL)
        await pg.wait_for_function("window.__ready === true", timeout=60000)
        dur = await pg.evaluate("window.__dur")
        await probe.close()

        total = int(dur / 1000 * FPS) + int(FPS * 0.35) + int(FPS * 0.9)
        pre = int(FPS * 0.35)
        enc = await pick_encoder(p)
        print(f"duration={dur/1000:.1f}s fps={FPS} frames={total} workers={WORKERS} encoder={enc} viewport={VW}x{VH}", flush=True)

        step = total // WORKERS
        bounds = [(i * step, total if i == WORKERS - 1 else (i + 1) * step) for i in range(WORKERS)]
        bar = [0] * WORKERS
        t0 = time.time()

        tasks = [asyncio.create_task(shard(p, i, a, b, dur, pre, enc, bar))
                 for i, (a, b) in enumerate(bounds)]
        # 进度
        while any(not t.done() for t in tasks[:]):
            await asyncio.sleep(2)
            done = sum(bar)
            el = time.time() - t0
            eta = el / max(1, done) * (total - done)
            print(f"  {done}/{total}  {el:.0f}s  eta {eta:.0f}s  {done/el:.1f} fps", flush=True)
            if all(t.done() for t in tasks):
                break
        paths = [t.result() for t in tasks]

    # 1) 各片转 mpegts(annexb), 规避 mp4 concat 的 SPS 不一致
    ts_list = []
    for p_ in paths:
        ts = p_[:-4] + ".ts"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", p_,
                        "-c", "copy", "-bsf:v", "h264_mp4toannexb", "-f", "mpegts", ts],
                       check=True)
        ts_list.append(ts)
    listf = TMP + "/list.txt"
    open(listf, "w").write("".join(f"file '{os.path.basename(t)}'\n" for t in ts_list))

    ok = False
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", listf,
                        "-c", "copy", "-movflags", "+faststart", OUT], cwd=TMP,
                       capture_output=True)
    if r.returncode == 0 and os.path.exists(OUT):
        pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                             "-count_packets", "-show_entries", "stream=nb_read_packets",
                             "-of", "csv=p=0", OUT], capture_output=True, text=True)
        try:
            ok = int(pr.stdout.strip()) >= total - WORKERS * 4
        except Exception:
            ok = False
    if ok:
        print("  ts 无损拼接成功(无二次编码)", flush=True)
    else:
        print("  ts 拼接失败, 改为重编码(保持色彩范围, 不再做 full->tv)", flush=True)
        listf2 = TMP + "/list_mp4.txt"
        open(listf2, "w").write("".join(f"file '{os.path.basename(p_)}'\n" for p_ in paths))
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", listf2,
                        *ENCODERS["nvenc"], "-pix_fmt", "yuv420p", "-color_range", "tv",
                        "-r", str(FPS), "-movflags", "+faststart", OUT], cwd=TMP, check=True)
    print(f"done in {time.time()-t0:.0f}s -> {OUT}", flush=True)

asyncio.run(main())
