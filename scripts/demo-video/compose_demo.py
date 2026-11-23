#!/usr/bin/env python3
"""风格样片：真实界面截图 + 镜头推拉 + 卡点字幕 + BGM，输出 build/demo-video/style-demo.mp4。

用法：python3 -I compose_demo.py
素材：build/demo-video/shots/{grid,waiting,detail,launcher}.png，build/demo-video/music/motivating-mornings.mp3
"""
import math, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/demo-video"
SHOTS = OUT / "shots"
W, H, FPS = 1920, 1080, 30
FONT = "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/86ba2c91f017a3749571a82f2c6d890ac7ffb2fb.asset/AssetData/PingFang.ttc"
SF = "/System/Library/Fonts/SFNS.ttf"
MUSIC = OUT / "music/motivating-mornings.mp3"
BEAT = 60 / 123.08
HIT = 5.85            # 音乐能量跃升在成片中的位置
MUSIC_OFFSET = 12.13 - HIT
BAR2 = 8 * BEAT       # 每个场景两小节


def font(size, weight="Semibold"):
    return ImageFont.truetype(FONT, size, index={"Regular": 3, "Medium": 7, "Semibold": 11}[weight])


def ease(t):  # easeInOutCubic
    t = max(0.0, min(1.0, t))
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def spring(t):  # 带一点回弹
    t = max(0.0, min(1.0, t))
    return 1 - math.exp(-6 * t) * math.cos(9 * t)


# ---------------------------------------------------------------- 背景
def make_bg():
    bg = Image.new("RGB", (W + 200, H + 120), "#F4F1FA")
    blobs = Image.new("RGB", bg.size, "#F4F1FA")
    d = ImageDraw.Draw(blobs)
    for (x, y, r, c) in [(260, 180, 520, "#C9D8FF"), (1700, 240, 560, "#F7C8DE"), (1100, 1000, 620, "#D9CCFA"),
                         (300, 1050, 480, "#C8EEDD"), (1950, 1050, 420, "#FFE3C2")]:
        d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    return blobs.filter(ImageFilter.GaussianBlur(160))


BG = make_bg()


def background(t):
    dx = int(100 + 60 * math.sin(t * 0.25))
    dy = int(60 + 40 * math.cos(t * 0.2))
    return BG.crop((dx, dy, dx + W, dy + H)).convert("RGBA")


# ---------------------------------------------------------------- 素材
def rounded(img, r):
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, img.width - 1, img.height - 1), r, fill=255)
    if img.mode == "RGBA":
        m = Image.composite(img.getchannel("A"), Image.new("L", img.size, 0), m)
    img = img.convert("RGBA")
    img.putalpha(m)
    return img


def with_shadow(img, blur=40, offset=24, alpha=70):
    pad = blur * 3
    canvas = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    a = img.getchannel("A").point(lambda v: v * alpha // 255)
    sh.paste((20, 20, 40, 255), (pad, pad + offset), a)
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    canvas.alpha_composite(sh)
    canvas.alpha_composite(img, (pad, pad))
    return canvas, pad


def load_window(name):
    img = Image.open(SHOTS / f"{name}.png").convert("RGBA")
    img = rounded(img, 26)
    return with_shadow(img)


WINDOWS = {n: load_window(n) for n in ("grid", "waiting", "detail")}
launcher_raw = Image.open(SHOTS / "launcher.png").convert("RGBA")
ICON = Image.open(ROOT / "docs/assets/icon.png").convert("RGBA")


def place(frame, src, cx, cy, scale):
    """把带阴影的素材 (img, pad) 以内容中心 (cx, cy) 和缩放 scale 贴到画面上。
    cx/cy 是源图内容坐标（不含阴影 pad）中想放到画面中心的点。"""
    img, pad = src
    sw, sh = int(img.width * scale), int(img.height * scale)
    im = img.resize((sw, sh), Image.BILINEAR)
    x = int(W / 2 - (cx + pad) * scale)
    y = int(H / 2 - (cy + pad) * scale)
    frame.alpha_composite(im, (x, y)) if 0 <= x and 0 <= y and x + sw <= W and y + sh <= H else paste_clip(frame, im, x, y)
    return x + pad * scale, y + pad * scale


def paste_clip(frame, im, x, y):
    l, t = max(0, -x), max(0, -y)
    r, b = min(im.width, W - x), min(im.height, H - y)
    if r > l and b > t:
        frame.alpha_composite(im.crop((l, t, r, b)), (x + l, y + t))


# ---------------------------------------------------------------- 字幕
def caption(frame, title, sub, t, dur):
    """底部居中的毛玻璃胶囊：标题 + 副标题。进场上滑淡入，退场淡出。"""
    a_in = ease_out((t - 0.35) / 0.45)
    a_out = 1 - ease((t - (dur - 0.35)) / 0.3)
    a = max(0.0, min(a_in, a_out))
    if a <= 0:
        return
    ft, fs = font(54), font(28, "Medium")
    tw = ft.getbbox(title)[2]
    sw = fs.getbbox(sub)[2] if sub else 0
    bw = max(tw, sw) + 120
    bh = 150 if sub else 104
    x0 = (W - bw) // 2
    y0 = H - bh - 56 + int(30 * (1 - a_in))
    # 毛玻璃：模糊背后的画面再叠深色
    region = frame.crop((x0, y0, x0 + bw, y0 + bh)).filter(ImageFilter.GaussianBlur(24))
    glass = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    glass.alpha_composite(region)
    glass.alpha_composite(Image.new("RGBA", (bw, bh), (22, 20, 34, 200)))
    mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw - 1, bh - 1), 30, fill=int(255 * a))
    layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    layer.paste(glass, (0, 0), mask)
    d = ImageDraw.Draw(layer)
    d.text(((bw - tw) // 2, 22), title, font=ft, fill=(255, 255, 255, int(255 * a)))
    if sub:
        d.text(((bw - sw) // 2, 94), sub, font=fs, fill=(205, 200, 225, int(255 * a)))
    frame.alpha_composite(layer, (x0, y0))


def ring(frame, box, t, color=(255, 122, 40)):
    """高亮框：描边 + 呼吸。box 为画面坐标。"""
    a = ease_out(t / 0.4)
    if a <= 0:
        return
    pulse = 0.5 + 0.5 * math.sin(t * 2 * math.pi / (BEAT * 2))
    x0, y0, x1, y1 = box
    g = 6 + 6 * pulse
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((x0 - g, y0 - g, x1 + g, y1 + g), 16, outline=color + (int(110 * a),), width=10)
    layer = layer.filter(ImageFilter.GaussianBlur(6))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((x0 - 4, y0 - 4, x1 + 4, y1 + 4), 12, outline=color + (int(255 * a),), width=4)
    frame.alpha_composite(layer)


# ---------------------------------------------------------------- 时间线（一镜到底）
T_GRID = HIT
T_WAIT = HIT + BAR2
T_DETAIL = HIT + 2 * BAR2
T_LAUNCH = HIT + 3 * BAR2
T_OUTRO = HIT + 4 * BAR2
TOTAL = T_OUTRO + BAR2 + 1.5

# 镜头关键帧：(时间, 截图内容坐标 cx, cy, 缩放)。曲线经过所有关键帧且速度连续。
CAM = [
    (T_GRID - 0.9, 1280, 260, 0.52),     # 从画面下方浮上来
    (T_GRID + 0.4, 1280, 820, 0.60),
    (T_WAIT - 0.45, 1300, 770, 0.665),
    (T_WAIT + 0.55, 980, 510, 0.92),
    (T_DETAIL - 0.45, 900, 480, 0.99),
    (T_DETAIL + 0.55, 1960, 640, 0.99),
    (T_LAUNCH - 0.45, 2050, 615, 1.06),
    (T_LAUNCH + 0.7, 1280, 800, 0.54),
    (TOTAL, 1280, 800, 0.48),
]
CONTENT = [(T_GRID, "grid"), (T_WAIT, "waiting"), (T_DETAIL, "detail")]
CAPTIONS = [
    (T_GRID, T_WAIT, "自动发现电脑上的所有项目", "Git · Node · Go · Python · Rust · Swift，只读不改"),
    (T_WAIT, T_DETAIL, "AI 答完了，一眼就知道", "「等你回复」汇总所有在等你下一句的项目"),
    (T_DETAIL, T_LAUNCH, "一键续上 AI 会话", "在终端执行 claude --resume，上下文原样回来"),
    (T_LAUNCH, T_OUTRO, "在任何地方，一键呼出", "输入几个字母，回车用编辑器打开，Command + 回车续上 AI 会话"),
]
RINGS = [((22, 300, 412, 360), T_WAIT + 0.9, T_DETAIL - 0.25), ((1660, 402, 2490, 494), T_DETAIL + 0.9, T_LAUNCH - 0.25)]


def camera(t):
    """非均匀 Catmull-Rom（缩放在对数空间插值）。"""
    ks = [(k[0], k[1], k[2], math.log(k[3])) for k in CAM]
    if t <= ks[0][0]:
        k = ks[0]; return k[1], k[2], math.exp(k[3])
    if t >= ks[-1][0]:
        k = ks[-1]; return k[1], k[2], math.exp(k[3])
    i = max(j for j in range(len(ks) - 1) if ks[j][0] <= t)
    p0, p1, p2, p3 = ks[max(0, i - 1)], ks[i], ks[i + 1], ks[min(len(ks) - 1, i + 2)]
    h = p2[0] - p1[0]
    u = (t - p1[0]) / h
    out = []
    for c in (1, 2, 3):
        m1 = (p2[c] - p0[c]) / (p2[0] - p0[0]) * h if p0 is not p1 else 0.0
        m2 = (p3[c] - p1[c]) / (p3[0] - p1[0]) * h if p3 is not p2 else 0.0
        h00, h10, h01, h11 = 2*u**3 - 3*u**2 + 1, u**3 - 2*u**2 + u, -2*u**3 + 3*u**2, u**3 - u**2
        out.append(h00 * p1[c] + h10 * m1 + h01 * p2[c] + h11 * m2)
    return out[0], out[1], math.exp(out[2])


_blend_cache = {}


def window_at(t):
    """当前窗口内容；切换点附近两张截图交叉渐变（窗口几何相同）。"""
    for (b, name), (b2, nxt) in zip(CONTENT, CONTENT[1:]):
        if b2 - 0.25 <= t <= b2 + 0.3:
            k = round(ease((t - (b2 - 0.25)) / 0.55), 2)
            key = (name, nxt, k)
            if key not in _blend_cache:
                a, pad = WINDOWS[name]
                _blend_cache[key] = (Image.blend(a, WINDOWS[nxt][0], k), pad)
            return _blend_cache[key]
    name = [n for b, n in CONTENT if b - 0.25 <= t] or ["grid"]
    return WINDOWS[name[-1]]


def fade(layer, a):
    if a >= 0.999:
        return layer
    layer.putalpha(layer.getchannel("A").point(lambda v: int(v * max(0.0, a))))
    return layer


def zoom(layer, s):
    if abs(s - 1) < 1e-3:
        return layer
    w, h = int(W * s), int(H * s)
    im = layer.resize((w, h), Image.BILINEAR)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    paste_clip(out, im, (W - w) // 2, (H - h) // 2)
    return out


def blur(layer, r):
    if r < 0.5:
        return layer
    small = layer.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(r / 4))
    return small.resize((W, H), Image.BILINEAR)


def title_layer(t, outro=False):
    f = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    k = spring((t - 0.2) / 0.9)
    size = int(220 * max(0.01, k))
    icon = ICON.resize((size, size), Image.LANCZOS)
    icon_s, pad = with_shadow(rounded(icon, int(size * 0.22)), blur=24, offset=14, alpha=60)
    cy = H // 2 - 110
    f.alpha_composite(icon_s, (W // 2 - size // 2 - pad, cy - size // 2 - pad))
    d = ImageDraw.Draw(f)
    a1 = ease_out((t - 0.7) / 0.5)
    fn = ImageFont.truetype(SF, 112)
    nw = d.textbbox((0, 0), "codedog", font=fn)[2]
    d.text(((W - nw) // 2, cy + 130 + int(20 * (1 - a1))), "codedog", font=fn, fill=(29, 29, 31, int(255 * a1)))
    a2 = ease_out((t - (1.6 if not outro else 1.2)) / 0.6)
    tag = "看见所有项目，最快打开它"
    ft = font(46, "Medium")
    tw = d.textbbox((0, 0), tag, font=ft)[2]
    d.text(((W - tw) // 2, cy + 290 + int(16 * (1 - a2))), tag, font=ft, fill=(90, 86, 110, int(255 * a2)))
    if outro:
        a3 = ease_out((t - 2.0) / 0.6)
        url = "github.com/Howlcn1997/codedog"
        fu = font(30, "Regular")
        uw = d.textbbox((0, 0), url, font=fu)[2]
        d.text(((W - uw) // 2, cy + 380), url, font=fu, fill=(120, 116, 140, int(255 * a3)))
    return f


LAUNCHER_SRC = with_shadow(launcher_raw, blur=40, offset=26, alpha=90)


def launcher_layer(t):
    f = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    keys = ["⌘", "⇧", "Space"]
    fk = ImageFont.truetype(SF, 64)
    widths = [130 if k != "Space" else 300 for k in keys]
    gap = 28
    x = (W - sum(widths) - gap * (len(keys) - 1)) // 2
    lift = ease((t - BEAT * 4) / 0.5)
    y = int(H / 2 - 65 - 330 * lift)
    t0 = 0.35
    for i, (k, kw) in enumerate(zip(keys, widths)):
        a = spring((t - t0 - i * BEAT) / 0.5)
        if a <= 0.01:
            x += kw + gap; continue
        cap = Image.new("RGBA", (kw, 130), (0, 0, 0, 0))
        d = ImageDraw.Draw(cap)
        d.rounded_rectangle((0, 8, kw - 1, 129), 26, fill=(205, 200, 222, 255))
        d.rounded_rectangle((0, 0, kw - 1, 118), 26, fill=(255, 255, 255, 255))
        tb = d.textbbox((0, 0), k, font=fk)
        d.text(((kw - (tb[2] - tb[0])) // 2 - tb[0], (118 - (tb[3] - tb[1])) // 2 - tb[1]), k, font=fk, fill=(40, 36, 60, 255))
        sc = max(0.05, a) * (1 - 0.35 * lift)
        cap = cap.resize((max(1, int(kw * sc)), max(1, int(130 * sc))), Image.BILINEAR)
        cap, pad = with_shadow(cap, blur=14, offset=8, alpha=50)
        cxs = W / 2 + (x + kw / 2 - W / 2) * (1 - 0.35 * lift)
        f.alpha_composite(cap, (int(cxs - cap.width / 2), int(y + 65 - cap.height / 2)))
        x += kw + gap
    tl = t - BEAT * 4
    if tl > 0:
        k = spring(tl / 0.6)
        lay = Image.new("RGBA", f.size, (0, 0, 0, 0))
        place(lay, LAUNCHER_SRC, launcher_raw.width / 2, launcher_raw.height / 2 - 70, 0.58 * (0.8 + 0.2 * k))
        f.alpha_composite(fade(lay, min(1, k * 1.5)))
    return f


def render(t):
    f = background(t)
    # 片头：Logo 放大、虚化、淡出，窗口同时浮上来
    if t < T_GRID + 0.3:
        k = ease((t - (T_GRID - 0.9)) / 1.1)
        f.alpha_composite(fade(blur(zoom(title_layer(t), 1 + 0.18 * k), 30 * k), 1 - k))
    # 窗口层
    if t >= T_GRID - 0.9:
        wl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cx, cy, s = camera(t)
        ox, oy = place(wl, window_at(t), cx, cy, s)
        for box, start, end in RINGS:
            if start <= t <= end:
                x0, y0, x1, y1 = box
                r = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ring(r, (ox + x0 * s, oy + y0 * s, ox + x1 * s, oy + y1 * s), t - start)
                wl.alpha_composite(fade(r, 1 - ease((t - (end - 0.3)) / 0.3)))
        if t >= T_LAUNCH - 0.1:
            k = ease((t - (T_LAUNCH - 0.1)) / 0.8)
            wl = blur(wl, 22 * k)
            wl = fade(wl, 1 - 0.35 * k)
        a = ease((t - (T_GRID - 0.9)) / 0.8)
        o = ease((t - (T_OUTRO - 0.3)) / 0.8)
        f.alpha_composite(fade(zoom(wl, 1 - 0.06 * o), min(a, 1 - o)))
    # 启动器
    if T_LAUNCH <= t < T_OUTRO + 0.6:
        o = ease((t - (T_OUTRO - 0.3)) / 0.8)
        f.alpha_composite(fade(zoom(launcher_layer(t - T_LAUNCH), 1 - 0.08 * o), 1 - o))
    for start, end, title, sub in CAPTIONS:
        if start <= t < end:
            caption(f, title, sub, t - start, end - start)
    # 片尾
    if t >= T_OUTRO - 0.1:
        f.alpha_composite(title_layer(t - (T_OUTRO - 0.1), outro=True))
    return f


def main():
    import sys
    if len(sys.argv) > 1:  # 预览指定时间点：compose_demo.py 6.0 9.8 …
        for v in sys.argv[1:]:
            render(float(v)).convert("RGB").resize((960, 540)).save(f"/tmp/p-{v}.png")
        return
    out = OUT / "style-demo.mp4"
    ff = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-ss", f"{MUSIC_OFFSET:.3f}", "-i", str(MUSIC),
        "-filter_complex", f"[1:a]afade=t=in:d=0.6,afade=t=out:st={TOTAL - 2:.2f}:d=2,volume=0.9[a]",
        "-map", "0:v", "-map", "[a]", "-shortest",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    n = int(TOTAL * FPS)
    for i in range(n):
        ff.stdin.write(render(i / FPS).convert("RGB").tobytes())
        if i % 90 == 0:
            print(f"  {i / FPS:5.1f}s / {TOTAL:.1f}s", flush=True)
    ff.stdin.close()
    ff.wait()
    print("→", out)


if __name__ == "__main__":
    main()
