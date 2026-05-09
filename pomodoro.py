"""
番茄钟桌面应用 - Pomodoro Timer
"""

import tkinter as tk
from tkinter import ttk, messagebox
import time
import threading
import os
import json
from datetime import datetime
import winsound  # Windows only — 也可替换为 playsound / pygame


# ── 配置 ──────────────────────────────────────────────────
SETTINGS_FILE = os.path.join(os.path.dirname(__file__), "pomodoro_settings.json")
DEFAULT = {
    "work": 25,
    "short_break": 5,
    "long_break": 15,
    "long_break_interval": 4,   # 每几个番茄钟进入长休息
    "auto_start_break": False,
    "auto_start_work": False,
    "volume": 1.0,
    "always_on_top": True,
    "theme": "coral",
}

THEMES = {
    "coral": {
        "bg": "#2D2D2D", "fg": "#FFFFFF", "accent": "#FF6B6B",
        "btn_bg": "#FF6B6B", "btn_fg": "#FFFFFF", "card": "#3D3D3D",
        "progress_bg": "#3D3D3D", "progress_fg": "#FF6B6B",
    },
    "ocean": {
        "bg": "#1A1A2E", "fg": "#FFFFFF", "accent": "#00D2FF",
        "btn_bg": "#00D2FF", "btn_fg": "#1A1A2E", "card": "#16213E",
        "progress_bg": "#16213E", "progress_fg": "#00D2FF",
    },
    "forest": {
        "bg": "#1B2F1D", "fg": "#E8F5E9", "accent": "#66BB6A",
        "btn_bg": "#66BB6A", "btn_fg": "#1B2F1D", "card": "#263F28",
        "progress_bg": "#263F28", "progress_fg": "#66BB6A",
    },
    "sunset": {
        "bg": "#2D1B2D", "fg": "#FFF3E0", "accent": "#FF8A65",
        "btn_bg": "#FF8A65", "btn_fg": "#2D1B2D", "card": "#3D2D3D",
        "progress_bg": "#3D2D3D", "progress_fg": "#FF8A65",
    },
}


# ── 工具函数 ───────────────────────────────────────────────
def mmss(seconds: int) -> str:
    m, s = divmod(max(0, seconds), 60)
    return f"{m:02d}:{s:02d}"


def load_settings() -> dict:
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r") as f:
                return {**DEFAULT, **json.load(f)}
        except Exception:
            pass
    return dict(DEFAULT)


def save_settings(s: dict):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(s, f, indent=2)


# ── 主程序 ──────────────────────────────────────────────────
class PomodoroApp:
    def __init__(self):
        self.settings = load_settings()
        self.running = False
        self.paused = False
        self.remaining = self.settings["work"] * 60
        self.mode = "work"          # work / short_break / long_break
        self.pomodoro_count = 0
        self.session_count = 0      # 每日记录
        self._timer_id = None
        self._beep_after_id = None

        # 窗口
        self.root = tk.Tk()
        self.root.title("🍅 番茄钟")
        self.root.geometry("340x520")
        self.root.minsize(300, 460)
        self._apply_ontop()

        # 当前主题
        self.theme_name = self.settings.get("theme", "coral")
        if self.theme_name not in THEMES:
            self.theme_name = "coral"
        self.theme = dict(THEMES[self.theme_name])

        self._build_ui()
        self._apply_theme()
        self._update_display()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── UI 构建 ────────────────────────────────────────────
    def _build_ui(self):
        root = self.root

        # ------ 顶部：计数 & 设置按钮 ------
        top = tk.Frame(root, bg=self.theme["bg"])
        top.pack(fill="x", padx=16, pady=(12, 0))

        self.count_label = tk.Label(top, text="🍅 0", font=("Segoe UI", 11),
                                    bg=self.theme["bg"], fg=self.theme["fg"])
        self.count_label.pack(side="left")

        # 设置按钮
        self.setting_btn = tk.Label(top, text="⚙", font=("Segoe UI", 16),
                                    bg=self.theme["bg"], fg=self.theme["accent"],
                                    cursor="hand2")
        self.setting_btn.pack(side="right")
        self.setting_btn.bind("<Button-1>", lambda e: self._open_settings())

        # 主题切换按钮
        self.theme_btn = tk.Label(top, text="🎨", font=("Segoe UI", 14),
                                  bg=self.theme["bg"], fg=self.theme["accent"],
                                  cursor="hand2")
        self.theme_btn.pack(side="right", padx=(0, 8))
        self.theme_btn.bind("<Button-1>", lambda e: self._cycle_theme())

        # ------ 进度环 (Canvas) ------
        self.canvas_size = 220
        self.canvas = tk.Canvas(root, width=self.canvas_size, height=self.canvas_size,
                                bg=self.theme["bg"], highlightthickness=0)
        self.canvas.pack(pady=(16, 0))

        # 环参数
        cx = cy = self.canvas_size // 2
        r = 90
        self.arc_extent = 360
        self.progress_bg = self.canvas.create_arc(
            cx - r, cy - r, cx + r, cy + r,
            start=90, extent=360, outline="",
            fill=self.theme["progress_bg"], width=0, style="pieslice",
        )
        self.progress_fg = self.canvas.create_arc(
            cx - r, cy - r, cx + r, cy + r,
            start=90, extent=0, outline="",
            fill=self.theme["progress_fg"], width=0, style="pieslice",
        )
        # 中心圆（挖洞做环）
        inner_r = 72
        self.inner_circle = self.canvas.create_oval(
            cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r,
            fill=self.theme["bg"], outline="",
        )

        # 时间文本
        self.time_text = self.canvas.create_text(
            cx, cy - 10, text="25:00",
            font=("Segoe UI", 42, "bold"),
            fill=self.theme["fg"], anchor="center",
        )
        self.mode_text = self.canvas.create_text(
            cx, cy + 30, text="专注时间",
            font=("Segoe UI", 13),
            fill=self.theme["accent"], anchor="center",
        )

        # ------ 按钮区 ------
        btn_frame = tk.Frame(root, bg=self.theme["bg"])
        btn_frame.pack(pady=(20, 0))

        self.start_btn = self._btn(btn_frame, "▶ 开始", self._toggle_start)
        self.start_btn.pack(side="left", padx=6)

        self.reset_btn = self._btn(btn_frame, "⟳ 重置", self._reset)
        self.reset_btn.pack(side="left", padx=6)

        self.skip_btn = self._btn(btn_frame, "⏭ 跳过", self._skip_phase)
        self.skip_btn.pack(side="left", padx=6)

        # ------ 模式指示 ------
        self.indicator_frame = tk.Frame(root, bg=self.theme["bg"])
        self.indicator_frame.pack(pady=(18, 0))
        self._build_indicator()

        # 快捷键
        root.bind("<space>", lambda e: self._toggle_start())
        root.bind("<r>", lambda e: self._reset())
        root.bind("<s>", lambda e: self._skip_phase())

    def _build_indicator(self):
        for w in self.indicator_frame.winfo_children():
            w.destroy()
        colors = []
        for i in range(self.settings["long_break_interval"]):
            done = i < (self.pomodoro_count % self.settings["long_break_interval"])
            colors.append(self.theme["accent"] if done else self.theme["progress_bg"])
        for c in colors:
            dot = tk.Canvas(self.indicator_frame, width=12, height=12,
                            bg=self.theme["bg"], highlightthickness=0)
            dot.create_oval(2, 2, 10, 10, fill=c, outline="")
            dot.pack(side="left", padx=3)

    def _btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd,
                         font=("Segoe UI", 11),
                         bg=self.theme["btn_bg"], fg=self.theme["btn_fg"],
                         activebackground=self.theme["accent"],
                         activeforeground=self.theme["btn_fg"],
                         relief="flat", bd=0, padx=14, pady=6,
                         cursor="hand2")

    # ── 主题 ──────────────────────────────────────────────
    def _apply_theme(self):
        root = self.root
        root.configure(bg=self.theme["bg"])
        for child in root.winfo_children():
            self._apply_theme_to(child)

        # 更新 Canvas
        self.canvas.configure(bg=self.theme["bg"])
        self.canvas.itemconfig(self.progress_bg, fill=self.theme["progress_bg"])
        self.canvas.itemconfig(self.progress_fg, fill=self.theme["progress_fg"])
        self.canvas.itemconfig(self.inner_circle, fill=self.theme["bg"])
        self.canvas.itemconfig(self.time_text, fill=self.theme["fg"])
        self.canvas.itemconfig(self.mode_text, fill=self.theme["accent"])

        self.count_label.configure(bg=self.theme["bg"], fg=self.theme["fg"])
        self.setting_btn.configure(bg=self.theme["bg"], fg=self.theme["accent"])
        self.theme_btn.configure(bg=self.theme["bg"], fg=self.theme["accent"])

        self.start_btn.configure(bg=self.theme["btn_bg"], fg=self.theme["btn_fg"],
                                 activebackground=self.theme["accent"])
        self.reset_btn.configure(bg=self.theme["btn_bg"], fg=self.theme["btn_fg"],
                                 activebackground=self.theme["accent"])
        self.skip_btn.configure(bg=self.theme["btn_bg"], fg=self.theme["btn_fg"],
                                activebackground=self.theme["accent"])

        self.indicator_frame.configure(bg=self.theme["bg"])
        self._build_indicator()

    def _apply_theme_to(self, widget):
        try:
            if isinstance(widget, (tk.Frame, tk.Label)):
                widget.configure(bg=self.theme["bg"])
            if isinstance(widget, tk.Label):
                widget.configure(fg=self.theme["fg"])
        except Exception:
            pass
        try:
            for child in widget.winfo_children():
                self._apply_theme_to(child)
        except Exception:
            pass

    def _cycle_theme(self):
        names = list(THEMES.keys())
        idx = names.index(self.theme_name)
        self.theme_name = names[(idx + 1) % len(names)]
        self.theme = dict(THEMES[self.theme_name])
        self.settings["theme"] = self.theme_name
        save_settings(self.settings)
        self._apply_theme()

    # ── 窗口管理 ──────────────────────────────────────────
    def _apply_ontop(self):
        self.root.attributes("-topmost",
                             self.settings.get("always_on_top", True))

    def _on_close(self):
        if self.running:
            self.root.iconify()
            self.root.withdraw()
            self._create_tray_icon()
        else:
            self.root.destroy()

    def _create_tray_icon(self):
        """用 Tk 模拟系统托盘 — 实际用 pystray 更好，这里做个简化：弹出确认框"""
        pass

    # ── 计时器逻辑 ────────────────────────────────────────
    def _toggle_start(self):
        if not self.running:
            self.running = True
            self.paused = False
            self.start_btn.configure(text="⏸ 暂停")
            self._tick()
        elif self.paused:
            self.paused = False
            self.start_btn.configure(text="⏸ 暂停")
            self._tick()
        else:
            self.paused = True
            self.start_btn.configure(text="▶ 继续")
            if self._timer_id:
                self.root.after_cancel(self._timer_id)
                self._timer_id = None

    def _tick(self):
        if not self.running or self.paused:
            return

        self.remaining -= 1
        self._update_display()

        if self.remaining <= 0:
            self._phase_complete()
        else:
            self._timer_id = self.root.after(1000, self._tick)

    def _reset(self):
        self.running = False
        self.paused = False
        if self._timer_id:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None
        self.remaining = self._get_duration() * 60
        self._update_display()
        self.start_btn.configure(text="▶ 开始")

    def _skip_phase(self):
        self.remaining = 1
        self._tick()  # 立即触发完成

    def _phase_complete(self):
        self.running = False
        self.start_btn.configure(text="▶ 开始")

        # 声音提醒
        self._beep()

        # 记录 & 切换
        if self.mode == "work":
            self.pomodoro_count += 1
            self.session_count += 1
            if self.pomodoro_count % self.settings["long_break_interval"] == 0:
                self.mode = "long_break"
            else:
                self.mode = "short_break"
        else:
            self.mode = "work"

        self.remaining = self._get_duration() * 60
        self._update_display()
        self._build_indicator()

        # 弹窗通知
        self._notify()

        # 自动开始
        if self.mode == "work" and self.settings["auto_start_work"]:
            self._toggle_start()
        elif self.mode != "work" and self.settings["auto_start_break"]:
            self._toggle_start()

    def _get_duration(self) -> int:
        return {
            "work": self.settings["work"],
            "short_break": self.settings["short_break"],
            "long_break": self.settings["long_break"],
        }.get(self.mode, 25)

    def _get_mode_label(self) -> str:
        return {
            "work": "专注时间",
            "short_break": "短休息",
            "long_break": "长休息",
        }.get(self.mode, "专注时间")

    def _update_display(self):
        total = self._get_duration() * 60
        pct = (total - self.remaining) / total if total > 0 else 0
        extent = int(360 * pct)

        self.canvas.itemconfig(self.progress_fg, extent=extent)
        self.canvas.itemconfig(self.time_text, text=mmss(self.remaining))
        self.canvas.itemconfig(self.mode_text, text=self._get_mode_label())

        # 标题栏
        if self.running and not self.paused:
            self.root.title(f"🍅 {mmss(self.remaining)} - 番茄钟")
        else:
            self.root.title("🍅 番茄钟")

        self.count_label.configure(text=f"🍅 {self.pomodoro_count}")

    # ── 通知 ──────────────────────────────────────────────
    def _beep(self):
        try:
            freq = 800 if self.mode == "work" else 600
            dur = 300
            winsound.Beep(freq, dur)
        except Exception:
            pass

    def _notify(self):
        title = "🍅 番茄钟"
        msg = {
            "work": "休息时间到！",
            "short_break": "该开始专注了！",
            "long_break": "该开始专注了！",
        }.get(self.mode, "")

        # 弹窗提醒
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(500, lambda: self.root.attributes("-topmost",
                              self.settings.get("always_on_top", True)))
            messagebox.showinfo(title, msg, parent=self.root)
        except Exception:
            pass

    # ── 设置窗口 ──────────────────────────────────────────
    def _open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("设置")
        win.geometry("360x420")
        win.configure(bg=self.theme["bg"])
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)

        pad = 16
        row = 0

        def _row():
            nonlocal row
            r = row
            row += 1
            return r

        tk.Label(win, text="⏱ 番茄钟设置", font=("Segoe UI", 14, "bold"),
                 bg=self.theme["bg"], fg=self.theme["accent"]).pack(
                     fill="x", padx=pad, pady=(pad, 4))

        # 专注时长
        def _slider_frame(parent, label, key, minv, maxv):
            f = tk.Frame(parent, bg=self.theme["bg"])
            f.pack(fill="x", padx=pad, pady=4)
            row_f = tk.Frame(f, bg=self.theme["bg"])
            row_f.pack(fill="x")
            tk.Label(row_f, text=label, font=("Segoe UI", 10),
                     bg=self.theme["bg"], fg=self.theme["fg"]).pack(side="left")
            val_label = tk.Label(row_f, text=f"{self.settings[key]} 分钟",
                                 font=("Segoe UI", 10, "bold"),
                                 bg=self.theme["bg"], fg=self.theme["accent"])
            val_label.pack(side="right")

            var = tk.IntVar(value=self.settings[key])

            def _on_change(v):
                try:
                    val = int(float(v))
                    self.settings[key] = val
                    val_label.configure(text=f"{val} 分钟")
                    if self.mode == key.replace("_", "") or \
                       (key == "work" and self.mode == "work") or \
                       (key == "short_break" and self.mode == "short_break") or \
                       (key == "long_break" and self.mode == "long_break"):
                        if not self.running:
                            self.remaining = self._get_duration() * 60
                            self._update_display()
                except Exception:
                    pass

            scale = tk.Scale(f, from_=minv, to=maxv, orient="horizontal",
                             variable=var, command=_on_change,
                             bg=self.theme["bg"], fg=self.theme["fg"],
                             troughcolor=self.theme["progress_bg"],
                             activebackground=self.theme["accent"],
                             highlightthickness=0, length=300)
            scale.pack(fill="x")
            return scale

        _slider_frame(win, "专注时长", "work", 1, 120)
        _slider_frame(win, "短休息", "short_break", 1, 30)
        _slider_frame(win, "长休息", "long_break", 1, 60)

        # 长休息间隔
        f = tk.Frame(win, bg=self.theme["bg"])
        f.pack(fill="x", padx=pad, pady=4)
        tk.Label(f, text="每几个番茄钟长休息", font=("Segoe UI", 10),
                 bg=self.theme["bg"], fg=self.theme["fg"]).pack(side="left")
        iv = tk.Spinbox(f, from_=2, to=8, width=4,
                        font=("Segoe UI", 10),
                        bg=self.theme["card"], fg=self.theme["fg"],
                        buttonbackground=self.theme["accent"],
                        relief="flat", bd=0)
        iv.delete(0, "end")
        iv.insert(0, str(self.settings["long_break_interval"]))

        def _save_interval():
            try:
                self.settings["long_break_interval"] = int(iv.get())
            except Exception:
                pass

        iv.pack(side="right")
        iv.bind("<FocusOut>", lambda e: _save_interval())

        # 自动开始选项
        auto_f = tk.Frame(win, bg=self.theme["bg"])
        auto_f.pack(fill="x", padx=pad, pady=8)

        self.auto_work_var = tk.BooleanVar(value=self.settings["auto_start_work"])
        tk.Checkbutton(auto_f, text="自动开始专注", variable=self.auto_work_var,
                       font=("Segoe UI", 10),
                       bg=self.theme["bg"], fg=self.theme["fg"],
                       selectcolor=self.theme["card"],
                       activebackground=self.theme["bg"],
                       activeforeground=self.theme["fg"],
                       command=lambda: setattr(
                           self.settings, "auto_start_work", self.auto_work_var.get())
                       ).pack(anchor="w")

        self.auto_break_var = tk.BooleanVar(value=self.settings["auto_start_break"])
        tk.Checkbutton(auto_f, text="自动开始休息", variable=self.auto_break_var,
                       font=("Segoe UI", 10),
                       bg=self.theme["bg"], fg=self.theme["fg"],
                       selectcolor=self.theme["card"],
                       activebackground=self.theme["bg"],
                       activeforeground=self.theme["fg"],
                       command=lambda: setattr(
                           self.settings, "auto_start_break", self.auto_break_var.get())
                       ).pack(anchor="w")

        # 置顶选项
        ontop_var = tk.BooleanVar(value=self.settings["always_on_top"])
        tk.Checkbutton(auto_f, text="窗口置顶", variable=ontop_var,
                       font=("Segoe UI", 10),
                       bg=self.theme["bg"], fg=self.theme["fg"],
                       selectcolor=self.theme["card"],
                       activebackground=self.theme["bg"],
                       activeforeground=self.theme["fg"],
                       command=lambda: [
                           setattr(self.settings, "always_on_top", ontop_var.get()),
                           self._apply_ontop(),
                       ]).pack(anchor="w")

        # 底部按钮
        btn_f = tk.Frame(win, bg=self.theme["bg"])
        btn_f.pack(fill="x", padx=pad, pady=(8, pad))

        def _save_close():
            _save_interval()
            save_settings(self.settings)
            self._build_indicator()
            win.destroy()

        tk.Button(btn_f, text="保存", command=_save_close,
                  font=("Segoe UI", 11),
                  bg=self.theme["btn_bg"], fg=self.theme["btn_fg"],
                  activebackground=self.theme["accent"],
                  activeforeground=self.theme["btn_fg"],
                  relief="flat", bd=0, padx=20, pady=4,
                  cursor="hand2").pack(side="right")

        tk.Button(btn_f, text="取消", command=win.destroy,
                  font=("Segoe UI", 11),
                  bg=self.theme["card"], fg=self.theme["fg"],
                  activebackground=self.theme["accent"],
                  activeforeground=self.theme["btn_fg"],
                  relief="flat", bd=0, padx=20, pady=4,
                  cursor="hand2").pack(side="right", padx=(0, 8))

    # ── 启动 ──────────────────────────────────────────────
    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = PomodoroApp()
    app.run()
