灵感来源：大肥鱼自己画自己 https://www.bilibili.com/video/BV1NjnS6MExJ

# StrokePaint · 逐笔重绘油画动画

> 把一张静态图变成「一笔一笔画出来」的绘画过程视频。每一笔的颜色都取自原图中真实存在的像素，不是生成式重画。
>
> Turn a still image into a painting-process video drawn stroke by stroke. Every stroke uses a color that actually exists in the source image — nothing is generatively repainted.

[中文](#中文) · [English](#english)

---

## 中文

### 它做什么

StrokePaint 把一张图片拆成数万条带**起点、时序、宽度、颜色**的笔触，然后严格串行地把它们画出来。整个过程是先铺大色块定构图，再逐档换细笔刻画细节，最后用勾边笔定形——观感接近真人用圆头画笔层层铺色、逐步细化的过程。

它不调用任何图像生成模型，也不做「AI 重绘」。所有笔触颜色都直接从原图采样，因此成品是对原图的高保真笔触化还原。

### 特性

- **真实取色**：每笔从原图采样真实颜色，主导色量化 + 防跳白，避免脏灰和突兀白点。
- **主体感知**：自动计算构图复杂度与主体焦点，人物、脸、手、脚、头发、衣物的笔触密度和细节优先级高于背景。
- **从粗到细的笔序**：先「构图轮廓」长划铺大色块（高焦点小区域也不会留白），再按笔宽分 13 档由粗到细，勾边层压尾定形。
- **圆头平贴笔触**：无锥形笔锋、无拉长尖笔，颜色平贴、边缘柔和。
- **单文件播放器**：HTML 内嵌全部笔触数据，双击即可播放，也能逐段定位查看。
- **固定 2560×1440 导出**：原图与画布左右并排（竖图同样并排），视频统一横版。
- **全局倍速**：`--speed=2` 把时长减半（5 分 → 2.5 分），整条时间轴等比压缩，笔数、取色、终稿都不变，画质零损失。
- **精简交付**：默认只留播放器 HTML + MP4，分析中间件跑完自动清理；要排查或取成品图就加 `--keep=1`。

### 快速开始

环境准备（skill 本身不含运行时）：

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
```

另需将 **ffmpeg / ffprobe** 加入 `PATH`（录制 MP4 必需；缺 ffmpeg 仍可出图和播放器）。Windows 用户也可直接双击 `setup.bat` 完成依赖安装。

跑一张图：

```bash
python scripts/pipe.py <图片路径> --px=2400
```

- `--px` 是原图长边的目标像素数，直接决定笔触相对粗细：正式交付建议 **2400**，试参数用 900~1600。
- 默认录制 MP4，**跑完自动清理，只留播放器 HTML + 视频**；不要视频加 `--record=0`，要保留分析中间件/成品图/对照图/细节图排查就加 `--keep=1`。
- 嫌片太长加 `--speed=2`（5 分 → 2.5 分），`--speed=1.8/2.2` 可微调；画质零损失，不要靠降 `--px` 缩时长。
- Windows 下可把图片拖到 `run_draw.bat` 上，或调用 `python scripts/draw.py <图片> --px=2400`。

产物输出到 `<当前目录>/strokepaint_out/`，默认 `deliver/` 下只留两样：

```
deliver/播放器_<suffix>.html       # 单文件播放器（笔触数据已内嵌，可独立播放）
deliver/视频_<suffix>_2560x1440.mp4  # 逐笔过程视频
```

### 文档

- `SKILL.md`：触发方式、完整流程、分辨率选择、禁忌与排错入口。
- `references/params.md`：全部参数、各阶段笔宽/网格、笔数占比与调参代价。
- `references/pitfalls.md`：按「症状 → 原因 → 改法」整理的实战踩坑记录。

### 许可与隐私

本仓库只含 Python 脚本与 HTML 模板，不含任何个人数据、示例图片或运行产物。运行时生成的 `strokepaint_out/` 已在 `.gitignore` 中排除，不会被提交。

---

## English

### What it does

StrokePaint turns a still image into a painting-process video drawn stroke by stroke. It decomposes the image into tens of thousands of strokes, each carrying a start point, timing, width, and color, and paints them in strict sequence — broad washes first to establish the composition, then progressively finer passes for detail, finishing with contour strokes that lock in the shapes.

It does **not** call any image-generation model and does no "AI repainting." Every stroke samples a color that genuinely exists in the source, so the result is a high-fidelity, brush-stroke rendition of the original.

### Features

- **True color sampling** — each stroke takes a real color from the image, with dominant-color quantization and anti-jump-to-white to avoid muddy grays and stray white dots.
- **Subject-aware** — automatically estimates structural complexity and a subject-focus map; faces, hands, feet, hair, and clothing receive higher stroke density and detail priority than the background.
- **Coarse-to-fine stroke order** — a "composition" pass lays down long washes first (small high-focus regions never get skipped), then 13 width bins run from thick to thin, with contour strokes held back for the final shaping.
- **Round-tip flat strokes** — no tapered tips or elongated flicks; colors lie flat with soft edges.
- **Single-file player** — all stroke data is embedded in one HTML file: open it and play, or seek to any segment.
- **Fixed 2560×1440 export** — source and canvas side by side (including portrait images), all video rendered in landscape.
- **Global speed multiplier** — `--speed=2` halves the duration (5 min → 2.5 min) by scaling the whole timeline; stroke count, colors, and final image are unchanged, with zero quality loss.
- **Lean delivery** — only the player HTML + MP4 are kept by default and intermediates are auto-cleaned; add `--keep=1` to retain them for debugging or to get the final image.

### Quick start

Set up the runtime (the skill itself ships no runtime):

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
```

You also need **ffmpeg / ffprobe** on your `PATH` for MP4 recording; without it you still get the still image and player. On Windows, double-clicking `setup.bat` handles the Python dependencies.

Run an image:

```bash
python scripts/pipe.py <image> --px=2400
```

- `--px` is the target long-edge resolution and directly controls relative brush thickness: **2400** for final delivery, 900–1600 for quick trials.
- By default it records an MP4 and **auto-cleans intermediates, keeping only the player HTML + video**; add `--record=0` to skip video, or `--keep=1` to retain analysis files / final image / comparison / detail sheets for debugging.
- Too long? Add `--speed=2` (5 min → 2.5 min; `--speed=1.8/2.2` for fine-tuning) — zero quality loss, don't lower `--px` just to shorten runtime.
- On Windows you can drag an image onto `run_draw.bat`, or call `python scripts/draw.py <image> --px=2400`.

Output goes to `<cwd>/strokepaint_out/`; by default `deliver/` keeps only two files:

```
deliver/player_<suffix>.html          # single-file player (strokes embedded, plays standalone)
deliver/video_<suffix>_2560x1440.mp4  # stroke-by-stroke process video
```

### Documentation

- `SKILL.md` — usage, full workflow, resolution guide, pitfalls, and troubleshooting entry points.
- `references/params.md` — all parameters, per-pass widths/grids, stroke-count distribution, and tuning trade-offs.
- `references/pitfalls.md` — field notes organized as symptom → cause → fix.

### License & privacy

This repository contains only Python scripts and HTML templates — no personal data, sample images, or runtime artifacts. Runtime output under `strokepaint_out/` is excluded via `.gitignore` and will not be committed.
