#!/usr/bin/env python3
"""逐场景录制真实界面：启动演示 App，用 driver 模拟操作，ffmpeg 录外接屏。

依赖：build/driver（driver.swift 编译产物）、build/demo-video/audio/*.json（tts.py 产出，用来按旁白卡点）。
用法：python3 -I record.py [scene_id…]    不带参数则录全部
产出：build/demo-video/rec/<id>.mp4 与 <id>.events.json（录制起点、各动作时间）
"""
import json, os, shutil, signal, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / "build"
DRIVER = str(BUILD / "driver")
APP = BUILD / "DerivedData/Build/Products/Debug/codedog.app/Contents/MacOS/codedog"
REC = BUILD / "demo-video/rec"
DEMO = Path.home() / "codedog-demo"
DEV = Path.home() / "Developer"
SCREEN_DEVICE = os.environ.get("DEMO_SCREEN", "2")       # ffmpeg avfoundation 屏幕序号（外接 4K）
# 外接屏在全局坐标中的位置（左上原点）
SX, SY, SW, SH = -184, -1080, 1920, 1080
WIN = (SX + (SW - 1280) // 2, SY + (SH - 800) // 2 + 10, 1280, 800)

app_proc = None
fake_claude = None


def drv(*args, check=True, pid=None):
    env = dict(os.environ, DRIVER_PID=str(pid)) if pid else None
    r = subprocess.run([DRIVER, *map(str, args)], capture_output=True, text=True, env=env)
    if check and r.returncode != 0:
        print("  driver failed:", args, r.stdout.strip(), r.stderr.strip())
    return r.stdout.strip()


def osa(script):
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True).stdout.strip()


def launch_app(data_dir: Path):
    global app_proc
    quit_app()
    env = dict(os.environ, CODEDOG_DATA_DIR=str(data_dir), CODEX_HOME=str(DEMO / "codex"))
    app_proc = subprocess.Popen([str(APP)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        time.sleep(0.25)
        if drv("window", app_proc.pid, check=False):
            break
    place_window()


def place_window():
    drv("setwindow", app_proc.pid, *WIN)


def quit_app():
    global app_proc
    if app_proc and app_proc.poll() is None:
        app_proc.terminate()
        try:
            app_proc.wait(5)
        except subprocess.TimeoutExpired:
            app_proc.kill()
    app_proc = None


def activate_app():
    # 用 pid 激活，避免误激活用户自己的 codedog
    osa(f'tell application "System Events" to set frontmost of (first process whose unix id is {app_proc.pid}) to true')


def start_fake_claude():
    """一个名为 claude 的常驻进程，cwd 在 order-service，让卡片显示"运行中"。"""
    global fake_claude
    bin_dir = DEMO / "bin"
    bin_dir.mkdir(exist_ok=True)
    exe = bin_dir / "claude"
    if not exe.exists():
        # 复制系统 sleep 会因签名被杀，现编一个最小常驻程序
        src = bin_dir / "claude.c"
        src.write_text("#include <unistd.h>\nint main(void) { for (;;) sleep(3600); }\n")
        subprocess.run(["cc", "-O2", str(src), "-o", str(exe)], check=True)
    subprocess.run(["pkill", "-f", str(exe)])
    # 双重 fork 脱离父进程（交给 launchd），否则 codedog 会顺着父进程把它记成"跑在 Warp 里"
    subprocess.run(["sh", "-c", f"cd {DEV / 'order-service'} && ({exe} >/dev/null 2>&1 &)"])
    (DEMO / "data/agent-terminals.json").unlink(missing_ok=True)


def stop_fake_claude():
    subprocess.run(["pkill", "-f", str(DEMO / "bin/claude")])


def kill_demo_claude_sessions():
    """结束录制时由 codedog 在终端里拉起的 claude --resume（只杀 cwd 在 ~/Developer 下的）。"""
    out = subprocess.run(["pgrep", "-x", "claude"], capture_output=True, text=True).stdout.split()
    for pid in out:
        cwd = subprocess.run(["lsof", "-a", "-p", pid, "-d", "cwd", "-Fn"], capture_output=True, text=True).stdout
        exe = subprocess.run(["ps", "-o", "comm=", "-p", pid], capture_output=True, text=True).stdout.strip()
        if f"n{DEV}/" in cwd and "codedog-demo" not in exe:
            os.kill(int(pid), signal.SIGTERM)


def close_terminal():
    kill_demo_claude_sessions()
    time.sleep(0.8)
    osa('if application "Terminal" is running then tell application "Terminal" to quit')
    time.sleep(1.0)


def hide_others():
    osa('tell application "System Events" to set visible of (every process whose background only is false and unix id is not '
        f'{app_proc.pid if app_proc else 0}) to false')


class Clock:
    """场景时钟：t=0 为场景正式开始（录制起点之后 lead 秒）。"""

    def __init__(self, dur, lead):
        self.duration, self.lead = dur, lead
        self.t0 = None
        self.events = []

    def start(self):
        self.t0 = time.time() + self.lead

    def now(self):
        return time.time() - self.t0

    def at(self, t, label=""):
        d = t - self.now()
        if d > 0:
            time.sleep(d)
        self.events.append((round(self.now(), 2), label))


def record(sid, body, dur, lead=1.0, tail=1.0):
    REC.mkdir(parents=True, exist_ok=True)
    out = REC / f"{sid}.mp4"
    ff = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "avfoundation", "-capture_cursor", "1",
                           "-framerate", "30", "-pixel_format", "nv12", "-i", f"{SCREEN_DEVICE}:none",
                           "-c:v", "h264_videotoolbox", "-b:v", "40M", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    time.sleep(1.5)  # 等 ffmpeg 真正开始出帧
    rec_start = time.time()
    c = Clock(dur, lead)
    c.start()
    body(c)
    c.at(dur + tail, "end")
    ff.stdin.write(b"q"); ff.stdin.flush()
    ff.wait(30)
    (REC / f"{sid}.events.json").write_text(json.dumps(dict(
        start=round(c.t0 - rec_start, 3), duration=dur, events=c.events), ensure_ascii=False, indent=1))
    print("recorded", sid, c.events, flush=True)


# ---------------------------------------------------------------- 场景
P = lambda: app_proc.pid


def card(name):
    return f"~/Developer/{name}"


def s02_scan(c):
    # 全新数据目录：只有 library.json，没有缓存 → 能看到扫描过程
    fresh = DEMO / "data-fresh"
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir()
    shutil.copy(DEMO / "data/library.json", fresh / "library.json")
    drv("warp", SX + SW // 2 + 300, SY + SH - 160)
    c.at(0.2, "launch")
    launch_app(fresh)
    activate_app()
    c.at(5.0)
    drv("goto", P(), card("shop-web"), "AXImage", 0, 1.2, 0, 10)
    c.at(7.0)
    drv("goto", P(), card("weather-cli"), "AXImage", 0, 1.2, 0, 10)


def s03_cards(c):
    c.at(0.2)
    drv("goto", P(), card("shop-web"), "AXImage", 0, 1.0, 0, 20)
    c.at(2.2)
    drv("goto", P(), card("data-pipeline"), "AXImage", 0, 1.0, 50, 36)
    c.at(4.2)
    drv("goto", P(), card("order-service"), "AXImage", 0, 0.9, -45, 36)
    c.at(6.0)
    drv("goto", P(), card("admin-console"), "AXImage", 0, 0.8, -45, 36)


def s04_filter(c):
    c.at(0.5)
    drv("tap", P(), "等你回复", "AXStaticText", 0, 0.9)
    c.at(3.6)
    drv("tap", P(), "小鹿商城", "AXStaticText", 0, 0.8)
    c.at(5.8)
    drv("tap", P(), "粉色", "AXStaticText", 0, 0.8)
    c.at(8.0)
    drv("tap", P(), "全部项目", "AXStaticText", 0, 0.9)


def s05_search(c):
    c.at(0.3)
    drv("tap", P(), "搜索项目", "-", 0, 0.9)
    c.at(1.6)
    drv("type", "polars", 6)
    c.at(4.8)
    for _ in range(6):
        drv("key", "delete"); time.sleep(0.05)
    drv("type", "staging", 7)
    c.at(8.0)
    drv("key", "esc"); time.sleep(0.15); drv("key", "esc")
    c.at(8.8)
    drv("key", "cmd+shift+l")
    c.at(10.8)
    drv("key", "cmd+shift+l")


def s06_detail(c):
    c.at(0.3)
    drv("tap", P(), card("shop-web"), "AXImage", 0, 0.9)
    c.at(2.6)
    drv("goto", P(), "活动", "-", 0, 0.8, 150, 60)
    c.at(4.2)
    drv("goto", P(), "花费", "-", 0, 0.7)
    c.at(6.0)
    drv("goto", P(), "活动", "-", 0, 0.6, 150, 160)
    drv("scroll", -260, 40)
    c.at(7.8)
    drv("scroll", -420, 50)
    c.at(9.4)
    drv("scroll", -300, 40)


def wait_terminal():
    for _ in range(80):
        if drv("window", "com.apple.Terminal", check=False):
            return True
        time.sleep(0.15)
    return False


def s07_resume(c):
    c.at(0.2)
    drv("scroll", 1500, 50)
    c.at(1.4)
    drv("tap", P(), "续上", "AXButton", 0, 0.9)
    wait_terminal()
    drv("setwindow", "com.apple.Terminal", WIN[0] + 60, WIN[1] + 40, 1160, 720)
    c.at(6.0)
    drv("move", WIN[0] + 700, WIN[1] + 690, 0.6)
    drv("type", "好，把结算页的金额明细也展示出来", 7)


def launcher_visible():
    out = subprocess.run([str(BUILD / "winid"), str(app_proc.pid)], capture_output=True, text=True).stdout
    return any(l.split()[1] == "3" for l in out.splitlines() if l.strip())


def wait_launcher(timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if launcher_visible():
            return True
        time.sleep(0.1)
    return False


def s08_launcher(c):
    # 合成按键到不了非激活面板，启动器里的按键直接投递给 App 进程
    c.at(0.6)
    drv("key", "cmd+shift+space")
    wait_launcher()
    c.at(1.8)
    drv("type", "note", 4, pid=P())
    c.at(4.0)
    for k in ("right", "right", "left"):
        drv("key", k, pid=P()); time.sleep(0.6)
    c.at(6.6)
    drv("key", "cmd+return", pid=P())
    wait_terminal()
    drv("setwindow", "com.apple.Terminal", WIN[0] + 60, WIN[1] + 40, 1160, 720)


def s09_cleanup(c):
    c.at(0.3)
    drv("tap", P(), "占空间", "AXStaticText", 0, 0.9)
    c.at(3.0)
    drv("tap", P(), "清理…", "AXButton", 0, 0.8)
    c.at(7.2)
    drv("key", "esc")


SCENES = [
    ("s02_scan", s02_scan, dict(prep="desktop", dur=9.5)),
    ("s03_cards", s03_cards, dict(prep="main", dur=8)),
    ("s04_filter", s04_filter, dict(prep="main", dur=10)),
    ("s05_search", s05_search, dict(prep="main", dur=12)),
    ("s06_detail", s06_detail, dict(prep="main", dur=11)),
    ("s07_resume", s07_resume, dict(prep="detail", dur=11)),
    ("s08_launcher", s08_launcher, dict(prep="launcher", dur=11)),
    ("s09_cleanup", s09_cleanup, dict(prep="main", dur=8.5)),
]


def prep(kind):
    close_terminal()
    if kind == "desktop":
        quit_app()
        hide_others()
        return
    if not app_proc or app_proc.poll() is not None:
        launch_app(DEMO / "data")
        time.sleep(8)  # 首次启动：扫描、Git、AI 索引都完成
    activate_app()
    place_window()
    hide_others()
    drv("key", "esc"); time.sleep(0.2); drv("key", "esc")
    drv("tap", P(), "全部项目", "AXStaticText", 0, 0.3)
    if kind in ("detail", "launcher"):
        # 预先启动 Terminal（不留窗口），续上时新窗口能立刻出来
        subprocess.run(["open", "-g", "-j", "-a", "Terminal"]); time.sleep(2.5)
        osa('tell application "Terminal" to close every window')
        hide_others()
    if kind == "detail":
        drv("tap", P(), card("shop-web"), "AXImage", 0, 0.3)
        time.sleep(1.0)
    if kind == "launcher":
        # 先预热一次启动器（首次弹出较慢），再隐藏主窗口，只留桌面
        drv("key", "cmd+shift+space"); wait_launcher(); time.sleep(0.5); drv("key", "esc", pid=P()); time.sleep(0.2); drv("key", "esc", pid=P())
        time.sleep(0.5)
        osa(f'tell application "System Events" to set visible of (first process whose unix id is {app_proc.pid}) to false')
    # 鼠标停在窗口外（成片只裁窗口，悬停提示也不会出现），动作时再移进来
    drv("move", WIN[0] + WIN[2] + 60, WIN[1] + 420, 0.3)
    time.sleep(1.0)


def input_source(target=None):
    exe = str(BUILD / "inputsrc")
    return subprocess.run([exe] + ([target] if target else []), capture_output=True, text=True).stdout.strip()


def main():
    only = sys.argv[1:]
    # 录制期间切到 ABC，避免中文输入法把字母留在组字状态；结束后切回
    original_ime = input_source()
    input_source("com.apple.keylayout.ABC")
    start_fake_claude()
    if not (DEMO / "data/cache.json").exists():
        print("warming caches…")
        launch_app(DEMO / "data"); time.sleep(25); quit_app()
    try:
        for sid, body, opt in SCENES:
            if only and sid not in only:
                continue
            prep(opt["prep"])
            record(sid, body, opt["dur"])
    finally:
        input_source(original_ime)
        close_terminal()
        quit_app()
        stop_fake_claude()


if __name__ == "__main__":
    main()
