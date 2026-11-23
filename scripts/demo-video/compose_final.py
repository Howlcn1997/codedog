#!/usr/bin/env python3
"""正式版：真实操作录屏 + 一镜到底的镜头 + 卡点字幕 + BGM，输出 build/demo-video/codedog-intro.mp4。

素材：build/demo-video/rec/<scene>.mp4（record.py 录制，外接 4K 屏），<scene>.events.json，<scene>.terminal.json（find_terminal.py）。
用法：python3 compose_final.py            渲染整片
      python3 compose_final.py 12.5 30   只渲染这些时间点的预览帧到 /tmp/fin-<t>.png
"""
import json, math, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compose_demo import (W, H, FPS, BEAT, HIT, MUSIC, MUSIC_OFFSET, background, caption, ease, ease_out, fade, blur,
                          paste_clip, title_layer, zoom)

ROOT = Path(__file__).resolve().parents[2]
REC = ROOT / "build/demo-video/rec"
OUT = ROOT / "build/demo-video/codedog-intro.mp4"
WIN = (640, 300, 2560, 1600)            # App 窗口在录像中的像素位置
RADIUS = 22                             # 窗口圆角（源像素）
XF = 0.45                               # 场景间交叉渐变时长
B = BEAT

# 场景：录像、入点（相对场景起点 t0，即 events.start）、时长（拍）、字幕、镜头关键帧（场景内时间, cx, cy, 缩放）
# 镜头坐标是 App 窗口内的源像素；缩放 = 输出像素 / 源像素（整窗约 0.6）
SCENES = [
    dict(id="s02_scan", inn=2.1, beats=16, cap=("自动发现所有项目", "选好代码目录，Git · Node · Go · Python · Rust · Swift 全都认得"),
         cam=[(0, 1280, 800, 0.60), (7.8, 1280, 790, 0.66)]),
    dict(id="s03_cards", inn=0.0, beats=16, cap=("每个项目的状态，一眼看清", "运行中、等你回复、未提交的改动，都标在卡片上"),
         cam=[(0.0, 1280, 790, 0.66), (1.3, 1330, 470, 0.98), (7.8, 1380, 470, 1.02)]),
    dict(id="s04_filter", inn=0.0, beats=20, cap=("AI 答完了，不会错过", "「等你回复」汇总所有在等你下一句的项目"),
         cam=[(0.0, 1380, 470, 1.02), (1.1, 950, 560, 0.86), (9.75, 930, 560, 0.9)]),
    dict(id="s05_search", inn=0.0, beats=26, cap=("搜名字，也搜依赖和备注", "命中在哪里一目了然；Command + Shift + L 切换卡片与列表"),
         cam=[(0.0, 930, 560, 0.9), (1.1, 1900, 260, 1.1), (3.0, 1450, 420, 0.8), (8.4, 1450, 430, 0.8), (9.4, 1280, 760, 0.7), (12.6, 1280, 770, 0.7)]),
    dict(id="s06_detail", inn=0.0, beats=22, cap=("一个项目的全部信息", "提交与 AI 活动、花费估算、Git 状态、README 和备注"),
         cam=[(0.0, 1280, 770, 0.7), (1.4, 2020, 780, 0.86), (10.7, 2060, 800, 0.9)]),
    dict(id="s07_resume", inn=0.0, beats=22, cap=("一键续上 AI 会话", "在终端执行 claude --resume，上下文原样回来"),
         cam=[(0.0, 2060, 800, 0.9), (1.2, 2150, 470, 1.12), (4.6, 2160, 470, 1.14)],
         term=dict(switch=2.5, still_t=8.4, cam=[(0.0, 1160, 500, 0.80), (8.0, 1160, 520, 0.84)])),
    dict(id="s08_launcher", inn=0.3, beats=22, cap=("在任何地方，一键呼出", "Command + Shift + 空格，输入几个字母，Command + 回车续上会话"),
         cam=[(0.0, 1280, 800, 0.66), (0.9, 1280, 560, 0.98), (8.4, 1280, 560, 1.0)],
         term=dict(switch=6.4, still_t=13.0, cam=[(0.0, 1160, 420, 0.82), (4.5, 1160, 430, 0.86)])),
    dict(id="s09_cleanup", inn=0.0, beats=16, cap=("依赖太占空间？一键清理", "node_modules 这类可再生目录移到废纸篓，随时还原"),
         cam=[(0.0, 1280, 800, 0.62), (1.2, 900, 560, 0.82), (3.2, 1000, 640, 0.8), (4.2, 1280, 820, 0.78), (7.8, 1280, 820, 0.8)]),
]

MUSIC_LEN = 96.198 - MUSIC_OFFSET       # 音乐剩余长度，片尾与音乐同时结束
for s in SCENES:
    s["dur"] = s["beats"] * B
    ev = json.loads((REC / f"{s['id']}.events.json").read_text())
    s["t0"] = ev["start"]
    tj = REC / f"{s['id']}.terminal.json"
    if "term" in s and tj.exists():
        s["term"].update(json.loads(tj.read_text()))
        # 终端里对话完整显示的那一刻（静帧时间）之后才用实时画面
        s["term"]["at"] = s["term"]["still_t"] - s["t0"] - s["inn"]
        # 就绪那一刻的静帧：点击后到就绪前用它顶上，跳过窗口弹出的过程
        x, y, w, h = WIN
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{s['term']['still_t']:.2f}", "-i", str(REC / f"{s['id']}.mp4"),
                              "-frames:v", "1", "-vf", f"crop={w}:{h}:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True).stdout
        s["term"]["still"] = Image.frombuffer("RGB", (w, h), raw)
starts, acc = [], HIT
for s in SCENES:
    starts.append(acc); acc += s["dur"]
T_OUTRO = acc
TOTAL = max(T_OUTRO + 4.5, MUSIC_LEN)


# ---------------------------------------------------------------- 素材读取
class Reader:
    """顺序读取一段录像中 App 窗口区域的帧（2560×1600）。"""

    def __init__(self, s):
        x, y, w, h = WIN
        self.w, self.h = w, h
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{s['t0'] + s['inn']:.3f}", "-i", str(REC / f"{s['id']}.mp4"),
                                   "-t", f"{s['dur'] + 0.2:.3f}", "-vf", f"crop={w}:{h}:{x}:{y},fps={FPS}",
                                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        self.last = None

    def next(self):
        raw = self.p.stdout.read(self.w * self.h * 3)
        if len(raw) == self.w * self.h * 3:
            self.last = Image.frombuffer("RGB", (self.w, self.h), raw)
        return self.last


def interp(keys, t):
    """非均匀 Catmull-Rom，缩放走对数空间。"""
    ks = [(k[0], k[1], k[2], math.log(k[3])) for k in keys]
    if t <= ks[0][0]:
        k = ks[0]; return k[1], k[2], math.exp(k[3])
    if t >= ks[-1][0]:
        k = ks[-1]; return k[1], k[2], math.exp(k[3])
    i = max(j for j in range(len(ks) - 1) if ks[j][0] <= t)
    p0, p1, p2, p3 = ks[max(0, i - 1)], ks[i], ks[i + 1], ks[min(len(ks) - 1, i + 2)]
    h = p2[0] - p1[0]; u = (t - p1[0]) / h
    out = []
    for c in (1, 2, 3):
        m1 = (p2[c] - p0[c]) / (p2[0] - p0[0]) * h if p0 is not p1 else 0.0
        m2 = (p3[c] - p1[c]) / (p3[0] - p1[0]) * h if p3 is not p2 else 0.0
        out.append((2*u**3 - 3*u**2 + 1) * p1[c] + (u**3 - 2*u**2 + u) * m1 + (-2*u**3 + 3*u**2) * p2[c] + (u**3 - u**2) * m2)
    return out[0], out[1], math.exp(out[2])


# 全局 App 镜头：把各场景关键帧接到输出时间轴上
GLOBAL_CAM = []
for s, st in zip(SCENES, starts):
    for (t, cx, cy, sc) in s["cam"]:
        if GLOBAL_CAM and abs(GLOBAL_CAM[-1][0] - (st + t)) < 0.05:
            continue
        GLOBAL_CAM.append((st + t, cx, cy, sc))


# ---------------------------------------------------------------- 卡片绘制
_shadow_cache = {}


def card(img, cx, cy, sc, radius=RADIUS):
    """把源图 img 作为悬浮窗口画到透明层：源点 (cx, cy) 放到画面中心，缩放 sc。只裁剪可见部分再缩放。"""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    w, h = img.size
    x0, y0 = W / 2 - cx * sc, H / 2 - cy * sc
    ow, oh = w * sc, h * sc
    # 阴影
    key = (w, h)
    if key not in _shadow_cache:
        base = 0.25
        sw, sh = int(w * base), int(h * base)
        pad = 60
        m = Image.new("L", (sw + pad * 2, sh + pad * 2), 0)
        ImageDraw.Draw(m).rounded_rectangle((pad, pad + 10, pad + sw, pad + sh + 10), int(radius * base * 2), fill=110)
        _shadow_cache[key] = (m.filter(ImageFilter.GaussianBlur(18)), base, pad)
    m, base, pad = _shadow_cache[key]
    k = sc / base
    sm = m.resize((max(1, int(m.width * k)), max(1, int(m.height * k))), Image.BILINEAR)
    shadow = Image.new("RGBA", sm.size, (24, 20, 48, 0))
    shadow.putalpha(sm)
    paste_clip(layer, shadow, int(x0 - pad * k), int(y0 - pad * k))
    # 可见区域
    vx0, vy0 = max(0, x0), max(0, y0)
    vx1, vy1 = min(W, x0 + ow), min(H, y0 + oh)
    if vx1 <= vx0 or vy1 <= vy0:
        return layer
    sx0, sy0 = (vx0 - x0) / sc, (vy0 - y0) / sc
    sx1, sy1 = (vx1 - x0) / sc, (vy1 - y0) / sc
    part = img.crop((int(sx0), int(sy0), int(math.ceil(sx1)), int(math.ceil(sy1)))).resize(
        (int(round(vx1 - vx0)), int(round(vy1 - vy0))), Image.LANCZOS if sc < 0.8 else Image.BILINEAR)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((x0, y0, x0 + ow - 1, y0 + oh - 1), radius * sc * 2, fill=255)
    part = part.convert("RGBA")
    part.putalpha(mask.crop((int(round(vx0)), int(round(vy0)), int(round(vx0)) + part.width, int(round(vy0)) + part.height)))
    layer.alpha_composite(part, (int(round(vx0)), int(round(vy0))))
    return layer


def terminal_img(frame, term):
    """从窗口区域帧里裁出 Terminal，并把含个人信息的区域（标题栏、路径、模型、状态栏）打码。"""
    x, y, w, h = term["rect"]
    im = frame.crop((x - WIN[0], y - WIN[1], x - WIN[0] + w, y - WIN[1] + h))
    for a, b in (term["blur_top"], term["blur_bottom"]):
        if b > a:
            r = im.crop((0, a, w, b)).filter(ImageFilter.GaussianBlur(16))
            r = Image.blend(r, Image.new("RGB", r.size, (246, 246, 248)), 0.35)
            im.paste(r, (0, a))
    return im


def scene_layer(i, t_rel, frame):
    """场景 i 在场景内时间 t_rel 的卡片层（含 App → 终端的切换）。"""
    s = SCENES[i]
    cx, cy, sc = interp(GLOBAL_CAM, starts[i] + t_rel)
    app = None
    term = s.get("term")
    k = 0.0
    if term and "at" in term:
        k = ease((t_rel - term["switch"]) / 0.5)
    if k < 1:
        if term and "at" in term:
            if t_rel <= term["switch"]:
                term["frozen"] = frame
            frame_app = term.get("frozen", frame) if t_rel > term["switch"] else frame
        else:
            frame_app = frame
        app = card(frame_app, cx, cy, sc * (1 + 0.04 * k))
        if k > 0:
            app = fade(app, 1 - k)
    if k > 0:
        tcx, tcy, tsc = interp(term["cam"], t_rel - term["switch"])
        src = frame if t_rel >= term["at"] else term["still"]
        tl = card(terminal_img(src, term), tcx, tcy, tsc * (0.94 + 0.06 * k), radius=12)
        tl = fade(tl, k)
        if app is not None:
            app.alpha_composite(tl)
            return app
        return tl
    return app


def render(t, frames):
    f = background(t)
    if t < HIT + 0.3:
        k = ease((t - (HIT - 0.9)) / 1.1)
        f.alpha_composite(fade(blur(zoom(title_layer(t), 1 + 0.18 * k), 30 * k), 1 - k))
    i = max([j for j, st in enumerate(starts) if st - 0.9 <= t] or [-1])
    if i >= 0 and t < T_OUTRO + 0.7:
        st = starts[i]
        layer = scene_layer(i, max(0.0, t - st), frames[i])
        # 片头入场：从下方浮上来
        if i == 0 and t < st + 0.4:
            a = ease((t - (st - 0.9)) / 1.3)
            layer = fade(layer, a)
            shifted = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            shifted.alpha_composite(layer, (0, int(260 * (1 - a))))
            layer = shifted
        # 场景切换：上一场景最后一帧在新场景开头淡出
        if i > 0 and t - st < XF and frames.get(i - 1) is not None:
            prev = scene_layer(i - 1, SCENES[i - 1]["dur"], frames[i - 1])
            k = ease((t - st) / XF)
            prev.alpha_composite(fade(layer, k))
            layer = prev
        # 片尾：缩小淡出
        o = ease((t - (T_OUTRO - 0.3)) / 0.9)
        if o > 0:
            layer = fade(zoom(layer, 1 - 0.07 * o), 1 - o)
        f.alpha_composite(layer)
        if t < T_OUTRO:
            s = SCENES[i]
            caption(f, s["cap"][0], s["cap"][1], t - st, s["dur"])
    if t >= T_OUTRO - 0.1:
        f.alpha_composite(title_layer(t - (T_OUTRO - 0.1), outro=True))
    return f


def main():
    preview = [float(v) for v in sys.argv[1:]]
    print(f"total {TOTAL:.2f}s, outro at {T_OUTRO:.2f}s, music left {MUSIC_LEN:.2f}s")
    readers = {}
    frames = {}
    if preview:
        for t in preview:
            i = max([j for j, st in enumerate(starts) if st - 0.9 <= t] or [-1])
            if i >= 0:
                r = Reader(SCENES[i])
                for _ in range(int(max(0.0, t - starts[i]) * FPS) + 1):
                    frames[i] = r.next()
                r.p.kill()
                if i > 0 and t - starts[i] < XF:
                    rp = Reader(SCENES[i - 1])
                    for _ in range(int(SCENES[i - 1]["dur"] * FPS) + 1):
                        frames[i - 1] = rp.next()
                    rp.p.kill()
            render(t, frames).convert("RGB").resize((960, 540)).save(f"/tmp/fin-{t}.png")
        return
    ff = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-ss", f"{MUSIC_OFFSET:.3f}", "-i", str(MUSIC),
        "-filter_complex", f"[1:a]afade=t=in:d=0.6,afade=t=out:st={TOTAL - 2.5:.2f}:d=2.5,volume=0.9[a]",
        "-map", "0:v", "-map", "[a]", "-shortest",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(OUT)], stdin=subprocess.PIPE)
    n = int(TOTAL * FPS)
    for fi in range(n):
        t = fi / FPS
        # 场景帧推进（场景开始前 0.9 秒就要第一帧，用于入场）
        for j, st in enumerate(starts):
            if st - 0.9 <= t < st + SCENES[j]["dur"] + 0.05:
                if j not in readers:
                    readers[j] = Reader(SCENES[j])
                    frames[j] = readers[j].next()
                elif t >= st:
                    frames[j] = readers[j].next()
            elif j in readers and t >= st + SCENES[j]["dur"] + 0.05:
                readers.pop(j).p.kill()
        ff.stdin.write(render(t, frames).convert("RGB").tobytes())
        if fi % 150 == 0:
            print(f"  {t:5.1f}s / {TOTAL:.1f}s", flush=True)
    ff.stdin.close()
    ff.wait()
    print("→", OUT)


if __name__ == "__main__":
    main()
