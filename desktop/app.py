#!/usr/bin/env python3
"""PDF → EPUB local desktop wrapper for Windows.

This file is both the Tkinter GUI entry point and the hidden ``--engine``
dispatcher used by subprocess stages when packaged with PyInstaller.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from pathlib import Path

APP_VERSION = "0.1.0"
REPO_URL = "https://github.com/william1hall/pdf-to-epub"
APP_TITLE = "PDF → EPUB 本地转换器"

HERE = Path(__file__).resolve().parent
if (HERE.parent / "scripts").is_dir():
    sys.path.insert(0, str(HERE.parent / "scripts"))

from _common import engine_command, parse_page_spec  # noqa: E402

# Colours mirror the paper/ink/vermilion palette used in the skill docs.
BG = "#f5efe3"
CARD = "#fffdf8"
INK = "#18251f"
INK_SOFT = "#34473e"
MUTED = "#68756d"
BORDER = "#ded5c5"
ACCENT = "#b4552e"
ACCENT_DARK = "#8f3f20"
ACCENT_SOFT = "#f6e5d7"
SAGE = "#356151"
SAGE_SOFT = "#e2ece4"
DANGER = "#9e3c28"
MONO_BG = "#1b2922"
FONT = "Microsoft YaHei UI"

STAGE_NAMES = ("检查 PDF", "准备页面", "OCR 识别", "重建版面", "确认图表页", "生成 EPUB", "校验 EPUB")
STAGE_STATE_NAMES = {
    "pending": "等待",
    "running": "进行中",
    "done": "完成",
    "skipped": "已跳过",
    "waiting": "等待确认",
    "failed": "失败",
    "cancelled": "已停止",
}


def _make_text_io(encoding="utf-8"):
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.reconfigure(encoding=encoding, errors="replace")
        except Exception:
            pass


def run_engine_script(script: str, args: list[str]) -> int:
    """Executed in a child process via ``PDF-to-EPUB.exe --engine script.py``."""
    _make_text_io()
    import importlib

    name = script[:-3] if script.endswith(".py") else script
    try:
        mod = importlib.import_module(name)
    except Exception:
        traceback.print_exc()
        return 3
    old_argv = sys.argv[:]
    sys.argv = [script] + list(args)
    try:
        result = mod.main()
        return int(result or 0)
    except SystemExit as e:
        return int(e.code) if isinstance(e.code, int) else (0 if e.code is None else 1)
    except Exception:
        traceback.print_exc()
        return 1
    finally:
        sys.argv = old_argv


class Cancelled(Exception):
    pass


class DesktopApp:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.ttk = ttk
        self.root = root
        self.root.title(APP_TITLE)
        self.root.configure(bg=BG)
        self.root.minsize(820, 680)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.events: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.proc: subprocess.Popen | None = None
        self.proc_lock = threading.Lock()
        self.workdir: Path | None = None
        self.result_path: Path | None = None
        self.running = False
        self.stage_counter = 0
        self.current_stage = 0
        self.worker_stage = 0
        self.progress_value = 0.0
        self.stage_records = self._blank_stage_records()

        self.pdf_var = tk.StringVar()
        self.out_var = tk.StringVar()
        self.range_var = tk.StringVar()
        self.plates_var = tk.BooleanVar(value=True)
        self.keep_var = tk.BooleanVar(value=False)

        self._setup_style()
        self._build_ui()
        self._place_window()
        try:
            # Do not start with a text entry focused: that can pop up the
            # Windows IME candidate window as soon as the app opens.
            self.root.focus_set()
        except Exception:
            pass
        self.root.after(100, self._drain_events)
        self._set_icon()

    def _place_window(self):
        self.root.update_idletasks()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w = min(950, sw - 60)
        h = min(840, sh - 70)
        self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}")

    # ------------------------------------------------------------------ UI
    def _setup_style(self):
        tk, ttk = self.tk, self.ttk
        from tkinter import font as tkfont
        try:
            tkfont.nametofont("TkDefaultFont").configure(family=FONT, size=10)
        except Exception:
            pass
        for name in ("TkHeadingFont", "TkTextFont", "TkMenuFont", "TkCaptionFont", "TkSmallCaptionFont"):
            try:
                tkfont.nametofont(name).configure(family=FONT)
            except Exception:
                pass
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TEntry", fieldbackground="#ffffff", foreground=INK, insertcolor=INK,
                        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                        padding=(7, 6), fieldrelief="flat")
        style.map("TEntry",
                  fieldbackground=[("disabled", "#f1ece2")],
                  foreground=[("disabled", MUTED)])
        style.configure("TProgressbar", troughcolor="#e9e0d1", background=ACCENT,
                        bordercolor="#e9e0d1", lightcolor=ACCENT, darkcolor=ACCENT,
                        thickness=9)
        style.configure("Card.TCheckbutton", background=CARD, foreground=INK_SOFT,
                        font=(FONT, 9))
        style.map("Card.TCheckbutton", background=[("active", CARD)])

    def _button(self, parent, text, command, primary=False, compact=False, danger=False):
        tk = self.tk
        bg = ACCENT if primary else ("#f3e2db" if danger else "#efe7d8")
        fg = "#fffdf8" if primary else (DANGER if danger else INK)
        active = ACCENT_DARK if primary else ("#e6d1c8" if danger else "#e4dbc9")
        padx, pady = ((15, 8) if compact else (20, 10))
        b = tk.Button(parent, text=text, command=command, font=(FONT, 10, "bold" if primary else "normal"),
                      bg=bg, fg=fg, activebackground=active, activeforeground=fg,
                      relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                      padx=padx, pady=pady)
        b._bg = bg
        b._active = active
        return b

    def _section_label(self, parent, text):
        return self.tk.Label(parent, text=text, bg=CARD, fg=ACCENT,
                             font=(FONT, 8, "bold"), anchor="w")

    def _build_ui(self):
        tk, ttk = self.tk, self.ttk
        outer = tk.Frame(self.root, bg=BG)
        outer.pack(fill="both", expand=True, padx=32, pady=16)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(3, weight=1)

        # header
        header = tk.Frame(outer, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.columnconfigure(0, weight=1)
        tk.Label(header, text="LOCAL CONVERTER", bg=BG, fg=ACCENT,
                 font=(FONT, 8, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(header, text="PDF → EPUB", bg=BG, fg=INK,
                 font=("Georgia", 27, "bold")).grid(row=1, column=0, sticky="w", pady=(2, 0))
        tk.Label(header, text="把 PDF 重排成可搜索、可调字体的 EPUB。文件不会离开这台电脑。",
                 bg=BG, fg=INK_SOFT, font=(FONT, 10)).grid(row=2, column=0, sticky="w", pady=(3, 0))
        tk.Label(header, text="本地运行 · 不上传", bg=SAGE_SOFT, fg=SAGE,
                 font=(FONT, 8, "bold"), padx=12, pady=5).grid(row=0, column=1, rowspan=2, sticky="ne")

        # main card
        card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        card.grid(row=1, column=0, sticky="ew")
        card.columnconfigure(1, weight=1)
        tk.Label(card, text="选择 PDF 和输出位置", bg=CARD, fg=INK,
                 font=("Georgia", 15, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", padx=22, pady=(14, 6))

        tk.Label(card, text="PDF 文件", bg=CARD, fg=INK_SOFT,
                 font=(FONT, 9, "bold")).grid(row=1, column=0, sticky="w", padx=(22, 10), pady=5)
        self.pdf_entry = ttk.Entry(card, textvariable=self.pdf_var, font=(FONT, 10))
        self.pdf_entry.grid(row=1, column=1, sticky="ew", padx=(0, 10), pady=5)
        self.btn_pdf = self._button(card, "选择 PDF…", self._choose_pdf, compact=True)
        self.btn_pdf.grid(row=1, column=2, sticky="e", padx=(0, 16), pady=5)

        tk.Label(card, text="输出 EPUB", bg=CARD, fg=INK_SOFT,
                 font=(FONT, 9, "bold")).grid(row=2, column=0, sticky="w", padx=(22, 10), pady=5)
        self.out_entry = ttk.Entry(card, textvariable=self.out_var, font=(FONT, 10))
        self.out_entry.grid(row=2, column=1, sticky="ew", padx=(0, 10), pady=5)
        self.btn_out = self._button(card, "选择位置…", self._choose_output, compact=True)
        self.btn_out.grid(row=2, column=2, sticky="e", padx=(0, 16), pady=5)

        self.file_info = tk.Label(card, text="请选择一个 PDF 文件。", bg=CARD, fg=MUTED,
                                  font=(FONT, 8), anchor="w")
        self.file_info.grid(row=3, column=1, columnspan=2, sticky="w", pady=(1, 0))

        opts = tk.Frame(card, bg=CARD)
        opts.grid(row=4, column=0, columnspan=3, sticky="ew", padx=22, pady=(9, 5))
        tk.Label(opts, text="页码范围（可留空）", bg=CARD, fg=INK_SOFT,
                 font=(FONT, 9, "bold")).pack(side="left")
        self.range_entry = ttk.Entry(opts, textvariable=self.range_var, width=16, font=(FONT, 10))
        self.range_entry.pack(side="left", padx=(8, 8))
        tk.Label(opts, text="如 1-30 或 23,24；留空 = 整本", bg=CARD, fg=MUTED,
                 font=(FONT, 8)).pack(side="left")
        self.speed_label = tk.Label(opts, text="", bg=CARD, fg=MUTED, font=(FONT, 8))
        self.speed_label.pack(side="right")

        opts2 = tk.Frame(card, bg=CARD)
        opts2.grid(row=5, column=0, columnspan=3, sticky="w", padx=22, pady=(0, 9))
        self.plates_check = ttk.Checkbutton(opts2, text="将疑似图表 / 表格页保留为原图（转换中会询问）",
                                             variable=self.plates_var, style="Card.TCheckbutton")
        self.plates_check.pack(side="left")
        self.keep_check = ttk.Checkbutton(opts2, text="保留中间文件（排查用）",
                                           variable=self.keep_var, style="Card.TCheckbutton")
        self.keep_check.pack(side="left", padx=(24, 0))

        actions = tk.Frame(card, bg=CARD)
        actions.grid(row=6, column=0, columnspan=3, sticky="ew", padx=22, pady=(0, 13))
        actions.columnconfigure(0, weight=1)
        self.btn_start = self._button(actions, "开始转换", self._start, primary=True)
        self.btn_start.grid(row=0, column=0, sticky="ew")
        self.btn_cancel = self._button(actions, "停止", self._cancel, compact=True, danger=True)
        self.btn_cancel.grid(row=0, column=1, padx=(10, 0))
        self.btn_open = self._button(actions, "打开 EPUB", self._open_result, compact=True)
        self.btn_open.grid(row=0, column=2, padx=(10, 0))
        self.btn_cancel.configure(state="disabled")
        self.btn_open.configure(state="disabled")

        # progress card
        progress_card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        progress_card.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        progress_card.columnconfigure(0, weight=1)
        top_line = tk.Frame(progress_card, bg=CARD)
        top_line.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 6))
        top_line.columnconfigure(0, weight=1)
        self.status_label = tk.Label(top_line, text="等待选择 PDF", bg=CARD, fg=INK,
                                      font=(FONT, 10, "bold"), anchor="w")
        self.status_label.grid(row=0, column=0, sticky="w")
        self.pct_label = tk.Label(top_line, text="0%", bg=CARD, fg=ACCENT_DARK,
                                  font=(FONT, 10, "bold"))
        self.pct_label.grid(row=0, column=1, sticky="e")
        self.progress = ttk.Progressbar(progress_card, maximum=100, mode="determinate")
        self.progress.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 15))
        self.detail_label = tk.Label(progress_card, text="", bg=CARD, fg=MUTED,
                                     font=(FONT, 8), anchor="w", justify="left")
        self.detail_label.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 12))

        # log
        log_frame = tk.Frame(outer, bg=BG)
        log_frame.grid(row=3, column=0, sticky="nsew", pady=(14, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log = tk.Text(log_frame, bg=MONO_BG, fg="#e7ede6", font=("Consolas", 9),
                           relief="flat", bd=0, padx=12, pady=10, height=6,
                           insertbackground="#e7ede6", wrap="word")
        self.log.grid(row=0, column=0, sticky="nsew")
        self.log.insert("1.0", "处理日志会显示在这里。\n")
        self.log.configure(state="disabled")
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=scroll.set)

        # footer
        footer = tk.Frame(outer, bg=BG)
        footer.grid(row=4, column=0, sticky="ew", pady=(12, 0))
        footer.columnconfigure(0, weight=1)
        link = tk.Label(footer, text="GitHub 项目与完整说明", bg=BG, fg=SAGE,
                        cursor="hand2", font=(FONT, 8, "underline"))
        link.grid(row=0, column=0, sticky="w")
        link.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))
        tip = tk.Label(footer, text="OCR 可能出错，请在下载后抽查；完整复核报告会保存在 EPUB 同目录。",
                       bg=BG, fg=MUTED, font=(FONT, 8))
        tip.grid(row=1, column=0, sticky="w", pady=(3, 0))
        tk.Label(footer, text=f"v{APP_VERSION}", bg=BG, fg=MUTED,
                 font=(FONT, 8)).grid(row=0, column=1, rowspan=2, sticky="e")

        self._all_controls = [self.pdf_entry, self.out_entry, self.range_entry,
                              self.btn_pdf, self.btn_out,
                              self.plates_check, self.keep_check, self.speed_label]
        self._update_speed_label()

    def _set_icon(self):
        roots = [HERE, Path(getattr(sys, "_MEIPASS", HERE)), Path(getattr(sys, "_MEIPASS", HERE)) / "desktop"]
        icon = next((r / "app_icon.ico" for r in roots if (r / "app_icon.ico").exists()), None)
        if icon:
            try:
                self.root.iconbitmap(default=str(icon))
            except Exception:
                pass
        png = next((r / "app_icon.png" for r in roots if (r / "app_icon.png").exists()), None)
        if png:
            try:
                self._icon_img = self.tk.PhotoImage(file=str(png))
                self.root.iconphoto(True, self._icon_img)
            except Exception:
                pass

    def _update_speed_label(self):
        self.speed_label.configure(text=f"OCR 并行进程：{_worker_count()}")

    def _append_log(self, text: str):
        stamp = time.strftime("%H:%M:%S")
        msg = f"[{stamp}] {text.rstrip()}\n"
        self.log.configure(state="normal")
        self.log.insert("end", msg)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_progress(self, value: float, status: str | None = None, detail: str | None = None):
        value = max(0, min(100, float(value)))
        self.progress_value = value
        self.progress["value"] = value
        self.pct_label.configure(text=f"{round(value)}%")
        if status is not None:
            self.status_label.configure(text=status)
        if detail is not None:
            self.detail_label.configure(text=detail)

    def _blank_stage_records(self):
        return [{"number": i + 1, "name": name, "state": "pending", "detail": ""}
                for i, name in enumerate(STAGE_NAMES)]

    def _format_stage_summary(self):
        lines = []
        for rec in self.stage_records:
            state = STAGE_STATE_NAMES.get(rec["state"], rec["state"])
            detail = rec["detail"].strip()
            suffix = f" — {detail}" if detail else ""
            lines.append(f"{rec['number']}. {rec['name']}：{state}{suffix}")
        return "\n".join(lines)

    def _handle_stage(self, data):
        number = int(data["n"])
        state = data["state"]
        detail = data.get("detail") or ""
        if not (1 <= number <= len(self.stage_records)):
            return
        rec = self.stage_records[number - 1]
        previous = rec["state"]
        rec["state"] = state
        rec["detail"] = detail
        self.current_stage = number
        name = rec["name"]
        if "value" in data and data["value"] is not None:
            self._set_progress(data["value"])

        if state == "running":
            label = f"第 {number} / {len(STAGE_NAMES)} 步 · {name}"
        elif state == "waiting":
            label = f"第 {number} / {len(STAGE_NAMES)} 步 · {name}（等待确认）"
        elif state == "failed":
            label = f"第 {number} / {len(STAGE_NAMES)} 步 · {name}（失败）"
        elif state == "cancelled":
            label = f"第 {number} / {len(STAGE_NAMES)} 步 · {name}（已停止）"
        else:
            label = f"第 {number} / {len(STAGE_NAMES)} 步 · {name}（{STAGE_STATE_NAMES.get(state, state)}）"
        self.status_label.configure(text=label)
        self.detail_label.configure(text=detail or self.detail_label.cget("text"))

        # One concise line at transitions; frequent sub-progress updates stay visual only.
        if state != previous:
            if state == "running":
                self._append_log(f"阶段 {number}/{len(STAGE_NAMES)} 开始：{name}")
            elif state == "waiting":
                self._append_log(f"阶段 {number}/{len(STAGE_NAMES)} 等待确认：{detail}")
            elif state == "done":
                self._append_log(f"阶段 {number}/{len(STAGE_NAMES)} 完成：{name}" + (f" — {detail}" if detail else ""))
            elif state == "skipped":
                self._append_log(f"阶段 {number}/{len(STAGE_NAMES)} 跳过：{name}" + (f" — {detail}" if detail else ""))
            elif state == "failed":
                self._append_log(f"阶段 {number}/{len(STAGE_NAMES)} 失败：{name}")
            elif state == "cancelled":
                self._append_log(f"阶段 {number}/{len(STAGE_NAMES)} 已停止：{name}")

    def _set_running(self, running: bool):
        self.running = running
        state = "disabled" if running else "normal"
        for w in self._all_controls:
            try:
                w.configure(state=state)
            except Exception:
                pass
        self.btn_start.configure(state=state)
        self.btn_cancel.configure(state="normal" if running else "disabled")

    # ------------------------------------------------------------ file pickers
    def _on_path_changed(self, event=None):
        self._update_file_info()

    def _choose_pdf(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self.root, title="选择 PDF", filetypes=[("PDF 文件", "*.pdf"), ("所有文件", "*.*")])
        if path:
            self.pdf_var.set(path)
            self._set_default_output(path)
            self._update_file_info()

    def _set_default_output(self, pdf_path: str):
        p = Path(pdf_path)
        stem = p.stem.strip() or "book"
        self.out_var.set(str(p.with_name(stem + ".epub")))

    def _choose_output(self, initial_dir: str | None = None):
        from tkinter import filedialog
        initial = self.out_var.get() or ""
        if initial_dir is None:
            current_dir = Path(initial).parent if initial else None
            if current_dir and current_dir.exists():
                initial_dir = str(current_dir)
            else:
                initial_dir = str(Path.home() / "Desktop")
        path = filedialog.asksaveasfilename(parent=self.root, title="保存 EPUB", defaultextension=".epub",
                                            initialdir=initial_dir,
                                            initialfile=Path(initial).name if initial else "book.epub",
                                            filetypes=[("EPUB 电子书", "*.epub")])
        if path:
            if not path.lower().endswith(".epub"):
                path += ".epub"
            self.out_var.set(path)
            self._update_file_info()

    def _update_file_info(self):
        raw = self.pdf_var.get().strip()
        if not raw:
            self.file_info.configure(text="请选择一个 PDF 文件。")
            return
        p = Path(raw)
        if not p.exists():
            self.file_info.configure(text="这个路径不存在，请检查。", fg=DANGER)
            return
        mb = p.stat().st_size / (1024 * 1024)
        self.file_info.configure(text=f"{p.name}  ·  {mb:.1f} MB", fg=MUTED)

    # ------------------------------------------------------------- event pump
    def _post(self, kind: str, **data):
        self.events.put((kind, data))

    def _drain_events(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "log":
                    self._append_log(data["text"])
                elif kind == "stage":
                    self._handle_stage(data)
                elif kind == "progress":
                    self._set_progress(data["value"], data.get("status"), data.get("detail"))
                elif kind == "confirm":
                    self._handle_confirm(data)
                elif kind == "done":
                    self._handle_done(data["summary"])
                elif kind == "error":
                    self._handle_error(data.get("message", "未知错误"), data.get("workdir"))
                elif kind == "cancelled":
                    self._handle_cancelled(data.get("workdir"))
        except queue.Empty:
            pass
        self.root.after(100, self._drain_events)

    def _handle_confirm(self, data):
        from tkinter import messagebox
        answer = messagebox.askyesno(data.get("title", "确认"), data["message"], parent=self.root)
        data["result"]["value"] = bool(answer)
        data["event"].set()

    def _handle_done(self, summary):
        self._set_running(False)
        self.result_path = Path(summary["out"])
        self.btn_open.configure(state="normal")
        self._set_progress(100)
        self.status_label.configure(text="全部完成 · 7 / 7 步")
        self.detail_label.configure(text=summary.get("detail", "EPUB 已生成。"))
        self._append_log("完成：" + str(self.result_path))
        stage_summary = self._format_stage_summary()
        summary["stage_summary"] = stage_summary
        self._append_log("本次转换阶段记录：\n" + stage_summary)
        self._show_finished_dialog(summary)

    def _handle_error(self, message, workdir):
        self._set_running(False)
        if not self.current_stage:
            self.status_label.configure(text="转换失败")
        self.detail_label.configure(text="请查看下方日志和错误提示。")
        self._append_log("错误：" + message.replace("\n", " "))
        stage_summary = self._format_stage_summary()
        self._append_log("本次转换阶段记录：\n" + stage_summary)
        if workdir:
            self._append_log(f"中间文件保留在：{workdir}")
        from tkinter import messagebox
        messagebox.showerror("转换失败", message[:1400] + "\n\n本次阶段记录：\n" + stage_summary,
                             parent=self.root)

    def _handle_cancelled(self, workdir):
        self._set_running(False)
        if not self.current_stage:
            self.status_label.configure(text="已停止")
        self.detail_label.configure(text=f"已停止。中间文件：{workdir}" if workdir else "已停止。")
        self._append_log("转换已停止。")
        self._append_log("本次转换阶段记录：\n" + self._format_stage_summary())
        self._set_progress(self.progress_value)

    def _show_finished_dialog(self, summary):
        from tkinter import messagebox
        msg = summary.get("detail", "")
        if summary.get("stage_summary"):
            msg += "\n\n本次阶段记录：\n" + summary["stage_summary"]
        if summary.get("review_path"):
            msg += "\n\n复核报告：" + str(summary["review_path"])
        answer = messagebox.askyesno("转换完成", msg + "\n\n现在打开 EPUB 吗？", parent=self.root)
        if answer:
            self._open_result()

    # ------------------------------------------------------------- job control
    def _output_path_problem(self, outp: Path) -> str | None:
        """Return a human-readable reason if the EPUB path cannot be written."""
        if outp.exists() and outp.is_dir():
            return f"这个路径是一个文件夹，不是 EPUB 文件：\n{outp}"
        try:
            outp.parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            return f"无法创建输出目录：\n{outp.parent}\n\n{type(e).__name__}: {e}"
        probe = outp.parent / f".pdf-to-epub-write-test-{os.getpid()}-{time.time_ns()}.tmp"
        try:
            with open(probe, "xb") as f:
                f.write(b"pdf-to-epub write check")
        except Exception as e:
            return (f"当前用户无法写入这个目录：\n{outp.parent}\n\n"
                    f"{type(e).__name__}: {e}")
        finally:
            try:
                probe.unlink()
            except Exception:
                pass
        if outp.exists():
            try:
                # Opening r+b verifies an existing file is not read-only or locked.
                with open(outp, "r+b"):
                    pass
            except Exception as e:
                return (f"目标文件已存在，但当前无法覆盖（可能被阅读器占用或为只读）：\n{outp}\n\n"
                        f"{type(e).__name__}: {e}")
        return None

    def _start(self, _allow_reselect: bool = True):
        if self.running:
            return
        from tkinter import messagebox
        pdf = self.pdf_var.get().strip().strip('"')
        out = self.out_var.get().strip().strip('"')
        if not pdf:
            messagebox.showwarning("缺少 PDF", "请先选择要转换的 PDF 文件。", parent=self.root)
            return
        p = Path(pdf)
        if not p.is_file() or p.suffix.lower() != ".pdf":
            messagebox.showwarning("PDF 文件无效", "请选择一个存在的 .pdf 文件。", parent=self.root)
            return
        if not out:
            out = str(p.with_name(p.stem + ".epub"))
            self.out_var.set(out)
        outp = Path(out)
        if outp.suffix.lower() != ".epub":
            outp = outp.with_suffix(".epub")
            self.out_var.set(str(outp))
        if outp.resolve() == p.resolve():
            messagebox.showwarning("输出路径无效", "输出 EPUB 不能与 PDF 相同。", parent=self.root)
            return
        rng = self.range_var.get().strip()
        if rng and not re.fullmatch(r"\s*\d+(?:\s*-\s*\d+)?(?:\s*,\s*\d+(?:\s*-\s*\d+)?)*\s*", rng):
            messagebox.showwarning("页码范围格式不对", "请填写类似 1-30 或 23,24 的范围；留空表示整本。", parent=self.root)
            return
        problem = self._output_path_problem(outp)
        if problem:
            if not _allow_reselect:
                messagebox.showerror("仍然无法保存", problem, parent=self.root)
                return
            messagebox.showwarning(
                "输出位置不可写",
                problem + "\n\n请选择一个新的 EPUB 保存位置；选好后程序会自动开始转换。",
                parent=self.root)
            old_out = self.out_var.get().strip()
            preferred = Path.home() / "Desktop"
            self._choose_output(initial_dir=str(preferred if preferred.exists() else Path.home()))
            new_out = self.out_var.get().strip()
            if not new_out or new_out == old_out:
                return
            self._start(_allow_reselect=False)
            return
        if outp.exists():
            if not messagebox.askyesno("覆盖文件", f"输出文件已存在，要覆盖吗？\n{outp}", parent=self.root):
                return
        self.result_path = None
        self.btn_open.configure(state="disabled")
        self.cancel_event.clear()
        keep_plates = bool(self.plates_var.get())
        keep_temp = bool(self.keep_var.get())
        self._set_running(True)
        self.status_label.configure(text="准备开始…")
        self.detail_label.configure(text="")
        self.stage_records = self._blank_stage_records()
        self.current_stage = 0
        self.worker_stage = 0
        self._set_progress(0)
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._append_log(f"开始处理：{p.name}")
        self._append_log(f"输出：{outp}")
        self.worker = threading.Thread(target=self._worker,
                                       args=(str(p.resolve()), str(outp.resolve()), rng, keep_plates, keep_temp),
                                       daemon=True)
        self.worker.start()

    def _cancel(self):
        if not self.running:
            return
        self.cancel_event.set()
        self.status_label.configure(text="正在停止…")
        self._append_log("已请求停止，正在终止当前步骤…")
        with self.proc_lock:
            proc = self.proc
        if proc is not None:
            self._kill_process_tree(proc)

    def _on_close(self):
        if self.running:
            from tkinter import messagebox
            if not messagebox.askyesno("正在转换", "转换尚未完成，确定退出吗？", parent=self.root):
                return
            self.cancel_event.set()
            with self.proc_lock:
                proc = self.proc
            if proc is not None:
                self._kill_process_tree(proc)
        try:
            self.root.destroy()
        except Exception:
            pass

    def _open_result(self):
        if self.result_path and self.result_path.exists():
            try:
                os.startfile(str(self.result_path))  # type: ignore[attr-defined]
            except Exception:
                webbrowser.open(self.result_path.as_uri())

    # -------------------------------------------------------------- worker side
    def _make_workdir(self, out_dir: Path) -> Path:
        roots = []
        if os.environ.get("PDF2EPUB_WORK_ROOT"):
            roots.append(Path(os.environ["PDF2EPUB_WORK_ROOT"]))
        roots.append(out_dir / ".pdf-to-epub-work")
        roots.append(Path(tempfile.gettempdir()) / "pdf-to-epub" / "jobs")
        last = None
        for root in roots:
            try:
                root.mkdir(parents=True, exist_ok=True)
                # Use an ordinary directory, not tempfile.mkdtemp: on this
                # Windows setup mkdtemp produced a directory the child
                # processes could not open.
                job = root / f"job-{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(3).hex()}"
                job.mkdir(parents=False, exist_ok=False)
                return job
            except Exception as e:
                last = e
        raise RuntimeError(f"无法创建临时工作目录：{last}")

    def _set_stage(self, number: int, state: str, detail: str = "", value: float | None = None):
        data = {"n": number, "state": state, "detail": detail}
        if value is not None:
            data["value"] = float(value)
        self.worker_stage = number
        self._post("stage", **data)

    def _worker(self, pdf: str, out: str, page_spec: str, keep_plates: bool, keep_temp: bool):
        work = None
        self.stage_counter = 0
        self.worker_stage = 0
        try:
            work = self._make_workdir(Path(out).parent)
            self.workdir = work
            self._set_stage(1, "running", "判断 PDF 类型：文字层还是扫描页", 2)
            self._run_step("probe.py", [pdf, "--work", str(work)], "检查 PDF")
            m = self._read_json(work / "manifest.json")
            route = m.get("route", "scan")
            pages_total = int(m.get("pages", 0))
            pages_label = "扫描件 · 本地 OCR" if route == "scan" else "有文字层 · 直接抽取"
            self._set_stage(1, "done", f"{pages_total} 页 · {pages_label}", 5)
            self._post("log", text=f"路线：{route}（{pages_label}），共 {pages_total} 页。")
            if route == "scan":
                self._post("log", text="OCR 将使用本机 CPU，整本扫描书可能需要数分钟到数十分钟；期间可点击「停止」。")

            prep_args = ["--work", str(work)]
            if page_spec:
                prep_args += ["--pages", page_spec.replace(" ", "")]
            expected_pages = len(parse_page_spec(page_spec, pages_total))
            self._set_stage(2, "running", f"正在准备页面：0 / {expected_pages} 页", 5)
            last_prep = [-1]

            def poll_prepare():
                done = len(list((work / "pages").glob("page_*.jpg")))
                capped = min(done, expected_pages)
                if done == last_prep[0]:
                    return None
                last_prep[0] = done
                pct = 5 + (22 - 5) * capped / max(1, expected_pages)
                return f"正在渲染页面并提取文字坐标：{capped} / {expected_pages} 页", pct

            self._run_step("prepare.py", prep_args, "准备页面", progress_hook=poll_prepare)
            m = self._read_json(work / "manifest.json")
            prepared = m.get("prepared_pages")
            if prepared is None:
                prepared = list(range(1, pages_total + 1))
            if not prepared:
                raise RuntimeError("没有可转换的页面，请检查页码范围。")
            self._set_stage(2, "done", f"已准备 {len(prepared)} 页（第 {prepared[0]}–{prepared[-1]} 页）", 22)
            self._post("log", text=f"已准备 {len(prepared)} 页：第 {prepared[0]}–{prepared[-1]} 页。")

            if route == "scan":
                total = len(prepared)
                workers = _worker_count()
                self._set_stage(3, "running", "启动 OCR 引擎并加载模型…", 22)
                last_ocr = [-1]

                def poll_ocr():
                    done = len(list((work / "ocr").glob("page_*.json")))
                    if done == last_ocr[0]:
                        return None
                    last_ocr[0] = done
                    pct = 22 + (78 - 22) * min(done, total) / max(1, total)
                    if done == 0:
                        detail = "正在启动 OCR 引擎并识别第 1 页…"
                    else:
                        detail = f"OCR 已识别 {min(done, total)} / {total} 页 · 并行进程 {workers}"
                    return detail, pct

                self._run_step("ocr_pages.py",
                               ["--work", str(work), "--workers", str(workers), "--threads", "2"],
                               "OCR 识别", progress_hook=poll_ocr)
                self._set_stage(3, "done", f"OCR 完成：{total} 页 · 并行进程 {workers}", 78)
            else:
                self._set_stage(3, "skipped", "检测到可用文字层，直接使用 PDF 文本，不运行 OCR", 78)

            self._set_stage(4, "running", "恢复段落、标题、脚注线索与页码", 78)
            self._run_step("rebuild.py", ["--work", str(work), "--plate-policy", "none"], "重建版面")
            self._set_stage(4, "done", "初步版面重建完成", 85)
            review = self._read_json(work / "review.json")
            cands = [int(x) for x in review.get("plate_candidates", [])]
            accepted = False
            self._set_stage(5, "running", f"检查图表页候选：{len(cands)} 个", 85)
            if keep_plates and cands:
                head = "、".join(str(x) for x in cands[:30]) + ("…" if len(cands) > 30 else "")
                msg = (f"发现 {len(cands)} 个疑似图表 / 表格页：\n{head}\n\n"
                       "是否将这些页保留为原书整页扫描图？\n"
                       "选「否」会让这些页继续按 OCR 文字重排（可能较乱）。")
                self._set_stage(5, "waiting", f"等待你的确认：{len(cands)} 个疑似图表 / 表格页", 85)
                accepted = self._ask_main("确认图表页", msg)
                if self.cancel_event.is_set():
                    raise Cancelled()
                if accepted:
                    self._set_stage(5, "running", "正在应用图表页选择…", 85)
                    self._run_step("rebuild.py", ["--work", str(work), "--plates", ",".join(map(str, cands))],
                                   "应用图表页选择")
                    self._set_stage(5, "done", f"已将 {len(cands)} 个候选页保留为原书图像", 87)
                else:
                    self._set_stage(5, "done", "未保留候选页，继续按文字版生成", 87)
            elif not keep_plates:
                self._set_stage(5, "skipped", "已关闭“疑似图表页保留原图”选项", 87)
            else:
                self._set_stage(5, "done", "没有需要确认的图表页候选", 87)
            if cands:
                self._post("log", text=f"疑似图表 / 表格页：{len(cands)} 个；{'已按确认保留为图像' if accepted else '保留为文字重排'}。")

            self._set_stage(6, "running", "打包封面、目录、正文与图片，写入 EPUB", 88)
            self._run_step("build_epub.py", ["--work", str(work), "--out", out], "生成 EPUB")
            self._set_stage(6, "done", f"已生成 {Path(out).name}", 96)
            self._set_stage(7, "running", "检查 EPUB 的 ZIP、XML、链接与资源", 96)
            self._run_step("validate_epub.py", [out], "校验 EPUB")
            self._set_stage(7, "done", "结构校验通过", 100)

            blocks = self._read_json(work / "blocks.json")
            report = self._read_json(work / "build_report.json") if (work / "build_report.json").exists() else {}
            low = review.get("low_confidence_lines", [])
            toc = blocks.get("toc", [])
            out_n = len(blocks.get("docs", []))
            kept_plates = report.get("plates", [])

            # Save a human-readable review report beside the EPUB before deleting temp data.
            review_text = None
            try:
                if (work / "review.md").exists():
                    rp = Path(out).with_name(Path(out).stem + ".review.md")
                    shutil.copyfile(work / "review.md", rp)
                    review_text = str(rp)
            except Exception:
                pass

            detail = (f"已生成：{out}\n"
                      f"处理页面：{len(prepared)} 页（{pages_label}）\n"
                      f"标题 / 节：{len(toc)} 个；图表 / 表格页保留：{len(kept_plates)} 页\n"
                      f"低置信度行：{len(low)} 条；文档单元：{out_n} 个")
            summary = {"out": out, "detail": detail, "review_path": review_text, "workdir": str(work),
                       "low": len(low), "pages": len(prepared), "route": route}
            success = True
            if not keep_temp:
                shutil.rmtree(work, ignore_errors=True)
            self._post("log", text="EPUB 结构校验通过。")
            if review_text:
                self._post("log", text=f"复核报告：{review_text}")
            self._post("done", summary=summary)
        except Cancelled:
            if self.worker_stage:
                self._set_stage(self.worker_stage, "cancelled", "已停止")
            self._post("cancelled", workdir=str(work))
        except Exception as e:
            msg = str(e).strip() or e.__class__.__name__
            if self.worker_stage:
                self._set_stage(self.worker_stage, "failed", "该阶段出错")
            self._post("log", text="发生错误，详见下方消息。")
            self._post("error", message=msg, workdir=str(work) if work else None)
        finally:
            with self.proc_lock:
                self.proc = None

    def _read_json(self, p: Path):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def _ask_main(self, title: str, message: str) -> bool:
        import threading as th
        event = th.Event()
        result = {"value": False}
        self._post("confirm", title=title, message=message, event=event, result=result)
        while not event.wait(0.15):
            if self.cancel_event.is_set():
                return False
        return bool(result["value"])

    def _run_step(self, script: str, args: list[str], label: str, progress_hook=None):
        cmd = engine_command(script, args)
        log_path = self.workdir / f"{self.stage_counter:02d}_{script}.log"
        self.stage_counter += 1
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        with open(log_path, "ab") as log:
            log.write(("\n$ " + " ".join(cmd) + "\n\n").encode("utf-8", "replace"))
            log.flush()
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, creationflags=flags)
            with self.proc_lock:
                self.proc = p
            while True:
                if progress_hook is not None:
                    update = progress_hook()
                    if update:
                        detail, pct = update
                        if self.worker_stage:
                            self._set_stage(self.worker_stage, "running", detail, pct)
                rc = p.poll()
                if rc is not None:
                    break
                if self.cancel_event.is_set():
                    self._kill_process_tree(p)
                    raise Cancelled()
                time.sleep(0.15)
            with self.proc_lock:
                self.proc = None
        if self.cancel_event.is_set():
            raise Cancelled()
        if rc != 0:
            tail = self._read_tail(log_path, 1600)
            raise RuntimeError(f"{label}失败（退出码 {rc}）。\n\n{tail.strip()}\n\n完整日志：{log_path}")

    @staticmethod
    def _read_tail(path: Path, limit: int = 1200):
        try:
            data = path.read_text(encoding="utf-8", errors="replace")
            return data[-limit:]
        except Exception:
            return ""

    @staticmethod
    def _kill_process_tree(proc: subprocess.Popen):
        if proc.poll() is not None:
            return
        if os.name == "nt":
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=10)
                return
            except Exception:
                pass
        try:
            proc.kill()
        except Exception:
            pass


def _worker_count() -> int:
    logical = os.cpu_count() or 2
    return max(1, min(4, logical // 2 if logical >= 4 else 1))


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--engine":
        return run_engine_script(sys.argv[2], sys.argv[3:])
    if len(sys.argv) >= 2 and sys.argv[1] == "--version":
        print(APP_VERSION)
        return 0

    # Windows aware DPI so the window is sharp on high-DPI screens.
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                import ctypes
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

    import tkinter as tk
    root = tk.Tk()
    DesktopApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
