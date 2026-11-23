#!/usr/bin/env python3
"""在录像里找 Terminal 窗口：位置（最后一帧的亮色大矩形）、出现时间、需要打码的行区间。
输出 build/demo-video/rec/<scene>.terminal.json"""
import json, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image

REC = Path(__file__).resolve().parents[2] / "build/demo-video/rec"


def frame(video, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(2160, 3840, 3).astype(int)


def duration(video):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                capture_output=True, text=True).stdout)


for scene in sys.argv[1:]:
    v = REC / f"{scene}.mp4"
    d = duration(v)
    last = frame(v, d - 0.5)
    bright = last.sum(2) > 690          # 终端白底
    band = bright[700:1500]
    cols = np.where(band.mean(0) > 0.85)[0]
    x0, x1 = int(cols.min()), int(cols.max())
    rows = np.where(bright[:, x0 + 50:x1 - 50].mean(1) > 0.85)[0]
    # 取包含 700–1500 的最长连续段
    y0, y1 = int(rows.min()), int(rows.max())
    seg = rows[(rows > 300)]
    y0 = int(seg.min())
    y1 = int(rows.max())
    crop = last[y0:y1, x0:x1]
    lum = crop.sum(2) / 3
    # 深色整行（用户消息高亮条）与浅灰分隔线
    dark_rows = np.where((lum[:, 20:-20] < 90).mean(1) > 0.8)[0]
    sep_rows = np.where(((lum[:, 20:-20] > 120) & (lum[:, 20:-20] < 200)).mean(1) > 0.9)[0]
    dark_rows = dark_rows[dark_rows > 120]
    first_dark = int(dark_rows.min()) if len(dark_rows) else 280
    seps = [int(r) for r in sep_rows if r > first_dark]
    # 分隔线是 1–2px，合并相邻
    merged = []
    for r in seps:
        if not merged or r - merged[-1] > 4:
            merged.append(r)
    bottom_sep = merged[1] if len(merged) > 1 else (merged[0] + 60 if merged else y1 - y0 - 200)
    # 出现时间：终端矩形区域与最后一帧的差异首次足够小
    appear = None
    t = 0.5
    while t < d:
        f = frame(v, t)
        diff = np.abs(f[y0 + 60:y0 + 300, x0:x1] - last[y0 + 60:y0 + 300, x0:x1]).mean()
        if diff < 12:
            appear = round(t, 2); break
        t += 0.25
    out = dict(rect=[x0, y0, x1 - x0, y1 - y0], blur_top=[0, first_dark - 8], blur_bottom=[bottom_sep + 4, y1 - y0], appear=appear)
    (REC / f"{scene}.terminal.json").write_text(json.dumps(out))
    print(scene, out)
