#!/usr/bin/env python3
"""Clickable five-button mode bar, pinned above the taskbar (tkinter, standard library only).

  python tools/workbench_dock.py                  start the bar
  python tools/workbench_dock.py --autostart on   start it at login (off to remove)
  python tools/workbench_dock.py --smoke          build the window once and exit

기본: back to the baseline (mode_backup.py reset-exec, reversible with /mode-undo).
A work mode: writes the mode, leaves workbench-state/pending-picker.json, copies the command and brings the
Claude window to the front. It never presses Enter or types for you.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "setup" / "hooks"))
from workbench_statusline import PILLS, config_dir, read_mode  # noqa: E402

MB = ROOT / "templates" / "basic" / ".claude" / "skills" / "mode-undo" / "mode_backup.py"
POLL_MS = 400


def command_for(mode):
    return "/%s" % mode  # becomes /mode-pick <mode> when that skill exists


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def reset_to_default(folder):
    """(ok, message). The mode file is only set to default after the reset succeeded."""
    run = subprocess.run([sys.executable, str(MB), "--claude-dir", str(folder), "reset-exec"], capture_output=True,
                         env=dict(os.environ, PYTHONUTF8="1"), timeout=180,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if run.returncode != 0:
        return False, "기본 모드 전환 실패 · mode_backup.py reset-exec 확인"
    write(Path(folder) / "mode", "default\n")
    for name in ("pending-picker.json", "active-task.json"):
        (Path(folder) / "workbench-state" / name).unlink(missing_ok=True)
    return True, "기본 모드 전환 완료 · 로컬 기본 스킬 활성"


def select(folder, mode):
    """Record a work-mode click; returns the command to run in Claude."""
    folder = Path(folder)
    state = folder / "workbench-state"
    previous = read_mode(str(folder))
    try:  # a second click before the command ran keeps the mode from before the first
        old = json.loads((state / "pending-picker.json").read_text(encoding="utf-8"))
        if not old["consumed"] and old["mode"] == previous:
            previous = old["previous"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    write(state / "pending-picker.json",
          json.dumps({"mode": mode, "previous": previous, "ts": int(time.time()), "consumed": False}))
    write(folder / "mode", mode + "\n")
    return command_for(mode)


def focus_claude():
    """Bring the Claude desktop window forward; False when none is found. Sends no keys."""
    try:
        if sys.platform == "darwin":
            return subprocess.run(["osascript", "-e", 'if application "Claude" is running then tell application '
                                   '"Claude" to activate'], timeout=5).returncode == 0
        if os.name != "nt":
            return False
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            title = ctypes.create_unicode_buffer(64)
            user32.GetWindowTextW(hwnd, title, 64)
            if title.value == "Claude" and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True

        user32.EnumWindows(each, 0)
        if found:
            user32.ShowWindow(found[0], 9)  # restore if minimized
            return bool(user32.SetForegroundWindow(found[0]))
    except (OSError, subprocess.TimeoutExpired):
        pass
    return False


def startup_file():
    if os.name == "nt":
        return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/workbench-dock.vbs"
    if sys.platform == "darwin":
        return Path.home() / "Library/LaunchAgents/com.workbench.dock.plist"
    raise SystemExit("autostart is supported on Windows and macOS only")


def autostart(on, target=None):
    target = Path(target) if target else startup_file()
    if not on:
        target.unlink(missing_ok=True)
        return target
    script = str(Path(__file__).resolve())
    if target.suffix == ".vbs":
        python = str(Path(sys.executable).with_name("pythonw.exe"))
        text = 'CreateObject("WScript.Shell").Run """%s"" ""%s""", 0, False\r\n' % (python, script)
        encoding = "utf-16"  # wscript reads non-ASCII paths only as UTF-16
    else:
        from xml.sax.saxutils import escape
        text = ('<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>Label</key>'
                '<string>com.workbench.dock</string><key>RunAtLoad</key><true/><key>ProgramArguments</key><array>'
                '<string>%s</string><string>%s</string></array></dict></plist>\n' % (escape(sys.executable), escape(script)))
        encoding = "utf-8"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding=encoding)
    return target


def dark_theme():
    if os.name != "nt":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return True


def build(folder):
    """The window; returns (root, refresh, buttons, click)."""
    import threading
    import tkinter as tk

    bg, fg, dim = ("#1e1f22", "#f2f3f5", "#80848e") if dark_theme() else ("#f2f3f5", "#1e1f22", "#6d6f78")
    colors = {name: "#%02x%02x%02x" % tuple(map(int, rgb.split(";"))) for name, _, _, rgb in PILLS}
    labels = {name: ko for name, ko, _, _ in PILLS}
    root = tk.Tk()
    root.title("workbench dock")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg=bg)
    bar = tk.Frame(root, bg=bg)
    bar.pack(padx=4, pady=3)
    buttons, shown, note = {}, {"mtime": None, "busy": False}, tk.Label(root, bg=bg, fg=fg, font=("", 9))

    def place():
        root.update_idletasks()
        x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
        root.geometry("+%d+%d" % (x, root.winfo_screenheight() - root.winfo_reqheight() - 56))

    def toast(text):
        note.config(text=text)
        note.pack(pady=(0, 3))
        root.after(1500, note.pack_forget)

    def refresh():
        mode = read_mode(str(folder))
        for name, button in buttons.items():
            on = name == mode
            button.config(text=("● " if on else "") + labels[name], bg=colors[name] if on else bg,
                          fg="#ffffff" if on else dim)
        return mode

    def click(mode):
        if shown["busy"]:
            return
        if mode != "default":
            command = select(folder, mode)
            root.clipboard_clear()
            root.clipboard_append(command)
            root.update()
            refresh()
            toast("%s 복사됨 · Claude에 붙여넣고 Enter%s" % (command, "" if focus_claude() else " (창을 직접 여세요)"))
            return
        shown["busy"] = True
        result = []

        def work():
            try:
                result.append(reset_to_default(folder))
            except (OSError, subprocess.TimeoutExpired) as error:
                result.append((False, "기본 모드 전환 실패 · %s" % type(error).__name__))

        def done():
            if not result:
                root.after(100, done)
                return
            shown["busy"] = False
            refresh()
            toast(result[0][1])

        threading.Thread(target=work, daemon=True).start()
        toast("기본 모드로 되돌리는 중…")
        done()

    grip = tk.Label(bar, text="⋮⋮", bg=bg, fg=dim, cursor="fleur")
    grip.pack(side="left", padx=(2, 6))
    drag = {}
    grip.bind("<ButtonPress-1>", lambda e: drag.update(x=e.x_root - root.winfo_x(), y=e.y_root - root.winfo_y()))
    grip.bind("<B1-Motion>", lambda e: root.geometry("+%d+%d" % (e.x_root - drag["x"], e.y_root - drag["y"])))

    def flat(text, command):
        return tk.Button(bar, text=text, command=command, relief="flat", bd=0, padx=10, pady=2, bg=bg, fg=dim,
                         cursor="hand2", takefocus=False)

    for name, *_ in PILLS:
        buttons[name] = flat(labels[name], lambda n=name: click(n))
        buttons[name].pack(side="left", padx=1)

    def collapse():
        folded = buttons["default"].winfo_manager() == ""
        current = read_mode(str(folder))
        for button in buttons.values():
            button.pack_forget()
        for name, button in buttons.items():
            if folded or name == current:
                button.pack(side="left", padx=1, before=fold)
        fold.config(text="‹" if folded else "›")

    fold = flat("‹", collapse)
    fold.pack(side="left")
    flat("✕", root.destroy).pack(side="left")

    def poll():
        try:
            mtime = os.stat(os.path.join(str(folder), "mode")).st_mtime_ns
        except OSError:
            mtime = 0
        if mtime != shown["mtime"]:
            shown["mtime"] = mtime
            refresh()
        root.after(POLL_MS, poll)

    poll()
    place()
    return root, refresh, buttons, click


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--claude-dir", default=config_dir())
    ap.add_argument("--autostart", choices=["on", "off"])
    ap.add_argument("--smoke", action="store_true", help="build the window, print its state and exit")
    args = ap.parse_args(argv)
    if args.autostart:
        print("autostart %s: %s" % (args.autostart, autostart(args.autostart == "on")))
        return 0
    folder = Path(args.claude_dir).expanduser().resolve()
    root, refresh, buttons, _ = build(folder)
    if args.smoke:
        refresh()
        root.update()
        print("%dx%d+%d+%d %s" % (root.winfo_width(), root.winfo_height(), root.winfo_x(), root.winfo_y(),
                                  " | ".join(b.cget("text") for b in buttons.values())))
        root.destroy()
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
