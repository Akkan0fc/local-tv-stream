"""Cross-platform GUI for Local TV Stream (PyQt6 preferred, Tkinter fallback)."""

from __future__ import annotations

import sys
from pathlib import Path

from .server import (
    VIDEO_EXTS,
    StreamState,
    firewall_hint,
    fmt_size,
    get_lan_ip,
    start_server,
)


def _file_filter_qt() -> str:
    exts = " ".join(f"*{e}" for e in sorted(VIDEO_EXTS))
    return f"Videos ({exts});;All Files (*)"


def _file_filter_tk() -> list[tuple[str, str]]:
    exts = " ".join(f"*{e}" for e in sorted(VIDEO_EXTS))
    return [("Videos", exts), ("All Files", "*.*")]


def run_qt_gui(target_str: str | None, port: int) -> int:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import (
        QApplication,
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Local TV Stream")
    app.setDesktopFileName("local-tv-stream")

    if not target_str:
        chosen, _ = QFileDialog.getOpenFileName(
            None,
            "Select Video to Stream (Cancel to pick folder)",
            str(Path.cwd()),
            _file_filter_qt(),
        )
        if not chosen:
            chosen = QFileDialog.getExistingDirectory(None, "Select Folder to Stream", str(Path.cwd()))
        if not chosen:
            return 0
        target_str = chosen

    state = StreamState(target=Path(target_str), is_folder=False)
    try:
        state.load_target(Path(target_str))
    except Exception as exc:
        QMessageBox.critical(None, "Local TV Stream", str(exc))
        return 1

    httpd, actual_port, _ = start_server(state, port)
    lan_ip = get_lan_ip()
    fw_text, fw_cmd = firewall_hint(actual_port)

    app.setStyleSheet("""
        QWidget { background: #14171d; color: #eef2f7; font-size: 13px; }
        QLabel#title { font-size: 18px; font-weight: 700; color: #ffffff; }
        QLabel#subtitle { color: #9aa4b2; }
        QLabel#section { color: #93c5fd; font-weight: 600; font-size: 12px; }
        QLabel#status {
            background: #1c222b; border: 1px solid #2b3442; border-radius: 8px;
            padding: 8px 10px; color: #d1d5db;
        }
        QLabel#tip { color: #8c96a5; font-size: 11px; }
        QLineEdit {
            background: #0d1014; border: 1px solid #2f3846; border-radius: 8px;
            padding: 9px 10px; font-size: 14px; font-weight: 600; color: #f8fafc;
        }
        QPushButton {
            background: #2563eb; border: none; border-radius: 8px;
            padding: 8px 14px; font-weight: 600; color: #ffffff;
        }
        QPushButton:hover { background: #3b82f6; }
        QPushButton#alt { background: #262e3a; color: #e5e7eb; }
        QPushButton#alt:hover { background: #323c4b; }
        QPushButton#stop { background: #b91c1c; }
        QPushButton#stop:hover { background: #dc2626; }
    """)

    win = QWidget()
    win.setWindowTitle("Local TV Stream")
    win.setMinimumWidth(560)

    layout = QVBoxLayout(win)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(10)

    title_lbl = QLabel("Local TV Stream")
    title_lbl.setObjectName("title")
    layout.addWidget(title_lbl)

    target_lbl = QLabel("")
    target_lbl.setObjectName("subtitle")
    target_lbl.setWordWrap(True)
    layout.addWidget(target_lbl)

    primary_hdr = QLabel("VLC / Android TV Stream URL")
    primary_hdr.setObjectName("section")
    layout.addWidget(primary_hdr)

    p_row = QHBoxLayout()
    primary_edit = QLineEdit()
    primary_edit.setReadOnly(True)
    mono = QFont("monospace")
    mono.setStyleHint(QFont.StyleHint.Monospace)
    primary_edit.setFont(mono)
    p_copy = QPushButton("Copy")
    p_row.addWidget(primary_edit, 1)
    p_row.addWidget(p_copy)
    layout.addLayout(p_row)

    secondary_hdr = QLabel("Browser Player URL (HTML5 player)")
    secondary_hdr.setObjectName("section")
    layout.addWidget(secondary_hdr)

    s_row = QHBoxLayout()
    secondary_edit = QLineEdit()
    secondary_edit.setReadOnly(True)
    secondary_edit.setFont(mono)
    s_copy = QPushButton("Copy")
    s_copy.setObjectName("alt")
    s_row.addWidget(secondary_edit, 1)
    s_row.addWidget(s_copy)
    layout.addLayout(s_row)

    status_lbl = QLabel("Waiting for connection from Android TV...")
    status_lbl.setObjectName("status")
    status_lbl.setWordWrap(True)
    layout.addWidget(status_lbl)

    tip_lbl = QLabel(
        f"Same Wi-Fi required • In Android TV VLC: More → Stream → enter URL above.\n{fw_text}"
    )
    tip_lbl.setObjectName("tip")
    tip_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    tip_lbl.setWordWrap(True)
    layout.addWidget(tip_lbl)

    btn_row = QHBoxLayout()
    btn_file = QPushButton("Change Video")
    btn_file.setObjectName("alt")
    btn_folder = QPushButton("Change Folder")
    btn_folder.setObjectName("alt")
    btn_row.addWidget(btn_file)
    btn_row.addWidget(btn_folder)
    if fw_cmd:
        btn_fw = QPushButton("Copy Firewall Cmd")
        btn_fw.setObjectName("alt")
        btn_fw.clicked.connect(lambda: flash_copy(btn_fw, fw_cmd, "Copy Firewall Cmd"))
        btn_row.addWidget(btn_fw)
    btn_row.addStretch(1)
    btn_stop = QPushButton("Stop & Quit")
    btn_stop.setObjectName("stop")
    btn_row.addWidget(btn_stop)
    layout.addLayout(btn_row)

    def flash_copy(btn: QPushButton, text: str, orig: str) -> None:
        app.clipboard().setText(text)
        btn.setText("Copied!")
        QTimer.singleShot(1200, lambda: btn.setText(orig))

    def refresh_target_ui() -> None:
        tgt, is_dir, items, *_ = state.snapshot()
        base_url = f"http://{lan_ip}:{actual_port}/"
        if is_dir:
            plural = "s" if len(items) != 1 else ""
            target_lbl.setText(f"Folder: {tgt.name}  ({len(items)} video file{plural})")
            primary_hdr.setText("TV / Browser Folder URL (auto-copied)")
            primary_edit.setText(base_url)
            secondary_hdr.setVisible(False)
            secondary_edit.setVisible(False)
            s_copy.setVisible(False)
        else:
            item = items[0]
            sub_note = f"  •  sidecar .vtt: {item.sub_path.name}" if item.sub_path else ""
            target_lbl.setText(f"Video: {item.path.name}  ({fmt_size(item.size)}){sub_note}")
            primary_hdr.setText("VLC / Android TV Stream URL (auto-copied)")
            primary_edit.setText(f"{base_url}play")
            secondary_hdr.setVisible(True)
            secondary_edit.setVisible(True)
            s_copy.setVisible(True)
            secondary_edit.setText(base_url)
        app.clipboard().setText(primary_edit.text())

    def change_path(is_dir: bool) -> None:
        start_dir = str(state.target if state.is_folder else state.target.parent)
        if is_dir:
            chosen = QFileDialog.getExistingDirectory(win, "Choose Video Folder", start_dir)
        else:
            chosen, _ = QFileDialog.getOpenFileName(
                win, "Choose Video File", start_dir, _file_filter_qt()
            )
        if not chosen:
            return
        try:
            state.load_target(Path(chosen))
            refresh_target_ui()
        except Exception as exc:
            QMessageBox.warning(win, "Cannot open target", str(exc))

    def update_status() -> None:
        _, _, _, bsent, active, last_ip, last_name = state.snapshot()
        if not last_ip and bsent == 0:
            status_lbl.setText(f"Listening on {lan_ip}:{actual_port} — waiting for Android TV...")
        else:
            plural = "s" if active != 1 else ""
            act = f"{active} active stream{plural}" if active else "idle"
            status_lbl.setText(f"Last client: {last_ip} • {act} • {fmt_size(bsent)} sent • {last_name}")

    p_copy.clicked.connect(lambda: flash_copy(p_copy, primary_edit.text(), "Copy"))
    s_copy.clicked.connect(lambda: flash_copy(s_copy, secondary_edit.text(), "Copy"))
    btn_file.clicked.connect(lambda: change_path(False))
    btn_folder.clicked.connect(lambda: change_path(True))
    btn_stop.clicked.connect(win.close)

    timer = QTimer(win)
    timer.timeout.connect(update_status)
    timer.start(800)

    refresh_target_ui()
    update_status()
    win.show()

    def shutdown_server() -> None:
        httpd.shutdown()
        httpd.server_close()

    app.aboutToQuit.connect(shutdown_server)
    return app.exec()


def run_tk_gui(target_str: str | None, port: int) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    root = tk.Tk()
    root.title("Local TV Stream")
    root.configure(bg="#14171d")
    root.minsize(560, 290)

    if not target_str:
        root.withdraw()
        chosen = filedialog.askopenfilename(
            title="Select Video to Stream (Cancel to pick folder)",
            initialdir=str(Path.cwd()),
            filetypes=_file_filter_tk(),
        )
        if not chosen:
            chosen = filedialog.askdirectory(
                title="Select Folder to Stream",
                initialdir=str(Path.cwd()),
            )
        if not chosen:
            root.destroy()
            return 0
        target_str = chosen
        root.deiconify()

    state = StreamState(target=Path(target_str), is_folder=False)
    try:
        state.load_target(Path(target_str))
    except Exception as exc:
        messagebox.showerror("Local TV Stream", str(exc))
        root.destroy()
        return 1

    httpd, actual_port, _ = start_server(state, port)
    lan_ip = get_lan_ip()
    fw_text, fw_cmd = firewall_hint(actual_port)

    pad = {"padx": 16, "pady": 4}
    bg, fg, muted, entry_bg = "#14171d", "#eef2f7", "#9aa4b2", "#0d1014"

    tk.Label(root, text="Local TV Stream", bg=bg, fg="#ffffff", font=("", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
    target_var = tk.StringVar()
    tk.Label(root, textvariable=target_var, bg=bg, fg=muted, wraplength=540, justify="left").pack(anchor="w", **pad)

    primary_hdr_var = tk.StringVar()
    tk.Label(root, textvariable=primary_hdr_var, bg=bg, fg="#93c5fd", font=("", 10, "bold")).pack(anchor="w", padx=16, pady=(8, 2))

    p_frame = tk.Frame(root, bg=bg)
    p_frame.pack(fill="x", **pad)
    primary_var = tk.StringVar()
    p_entry = tk.Entry(p_frame, textvariable=primary_var, readonlybackground=entry_bg, fg="#f8fafc",
                       state="readonly", relief="flat", font=("Courier", 11, "bold"))
    p_entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))

    def copy_text(btn: tk.Button, text: str, orig: str) -> None:
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        btn.config(text="Copied!")
        root.after(1200, lambda: btn.config(text=orig))

    p_copy = tk.Button(p_frame, text="Copy", bg="#2563eb", fg="#fff", relief="flat", padx=12, pady=5)
    p_copy.config(command=lambda: copy_text(p_copy, primary_var.get(), "Copy"))
    p_copy.pack(side="right")

    sec_hdr = tk.Label(root, text="Browser Player URL (HTML5 player)", bg=bg, fg="#93c5fd", font=("", 10, "bold"))
    sec_frame = tk.Frame(root, bg=bg)
    secondary_var = tk.StringVar()
    s_entry = tk.Entry(sec_frame, textvariable=secondary_var, readonlybackground=entry_bg, fg="#f8fafc",
                       state="readonly", relief="flat", font=("Courier", 11))
    s_entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
    s_copy = tk.Button(sec_frame, text="Copy", bg="#262e3a", fg=fg, relief="flat", padx=12, pady=5)
    s_copy.config(command=lambda: copy_text(s_copy, secondary_var.get(), "Copy"))
    s_copy.pack(side="right")

    status_var = tk.StringVar()
    status_lbl = tk.Label(root, textvariable=status_var, bg="#1c222b", fg="#d1d5db",
                          wraplength=540, justify="left", padx=10, pady=8)
    status_lbl.pack(fill="x", padx=16, pady=(10, 4))

    tip = tk.Label(
        root,
        text=f"Same Wi-Fi required • In Android TV VLC: More → Stream → enter URL above.\n{fw_text}",
        bg=bg, fg="#8c96a5", font=("", 9), wraplength=540, justify="left",
    )
    tip.pack(anchor="w", padx=16, pady=(2, 8))

    btn_frame = tk.Frame(root, bg=bg)
    btn_frame.pack(fill="x", padx=16, pady=(4, 14))

    def refresh_target_ui() -> None:
        tgt, is_dir, items, *_ = state.snapshot()
        base_url = f"http://{lan_ip}:{actual_port}/"
        if is_dir:
            plural = "s" if len(items) != 1 else ""
            target_var.set(f"Folder: {tgt.name}  ({len(items)} video file{plural})")
            primary_hdr_var.set("TV / Browser Folder URL (auto-copied)")
            primary_var.set(base_url)
            sec_hdr.pack_forget()
            sec_frame.pack_forget()
        else:
            item = items[0]
            sub_note = f"  •  sidecar .vtt: {item.sub_path.name}" if item.sub_path else ""
            target_var.set(f"Video: {item.path.name}  ({fmt_size(item.size)}){sub_note}")
            primary_hdr_var.set("VLC / Android TV Stream URL (auto-copied)")
            primary_var.set(f"{base_url}play")
            secondary_var.set(base_url)
            sec_hdr.pack(anchor="w", padx=16, pady=(6, 2), before=status_lbl)
            sec_frame.pack(fill="x", padx=16, pady=4, before=status_lbl)
        root.clipboard_clear()
        root.clipboard_append(primary_var.get())

    def change_path(is_dir: bool) -> None:
        start_dir = str(state.target if state.is_folder else state.target.parent)
        if is_dir:
            chosen = filedialog.askdirectory(title="Choose Video Folder", initialdir=start_dir)
        else:
            chosen = filedialog.askopenfilename(title="Choose Video File", initialdir=start_dir, filetypes=_file_filter_tk())
        if not chosen:
            return
        try:
            state.load_target(Path(chosen))
            refresh_target_ui()
        except Exception as exc:
            messagebox.showwarning("Cannot open target", str(exc))

    def update_status() -> None:
        _, _, _, bsent, active, last_ip, last_name = state.snapshot()
        if not last_ip and bsent == 0:
            status_var.set(f"Listening on {lan_ip}:{actual_port} — waiting for Android TV...")
        else:
            plural = "s" if active != 1 else ""
            act = f"{active} active stream{plural}" if active else "idle"
            status_var.set(f"Last client: {last_ip} • {act} • {fmt_size(bsent)} sent • {last_name}")
        root.after(800, update_status)

    def on_close() -> None:
        httpd.shutdown()
        httpd.server_close()
        root.destroy()

    tk.Button(btn_frame, text="Change Video", bg="#262e3a", fg=fg, relief="flat",
              padx=10, pady=5, command=lambda: change_path(False)).pack(side="left", padx=(0, 6))
    tk.Button(btn_frame, text="Change Folder", bg="#262e3a", fg=fg, relief="flat",
              padx=10, pady=5, command=lambda: change_path(True)).pack(side="left", padx=(0, 6))
    if fw_cmd:
        fw_btn = tk.Button(btn_frame, text="Copy Firewall Cmd", bg="#262e3a", fg=fg, relief="flat", padx=10, pady=5)
        fw_btn.config(command=lambda: copy_text(fw_btn, fw_cmd, "Copy Firewall Cmd"))
        fw_btn.pack(side="left", padx=(0, 6))
    tk.Button(btn_frame, text="Stop & Quit", bg="#b91c1c", fg="#fff", relief="flat",
              padx=12, pady=5, command=on_close).pack(side="right")

    root.protocol("WM_DELETE_WINDOW", on_close)
    refresh_target_ui()
    update_status()
    root.mainloop()
    return 0


def run_gui(target_str: str | None, port: int, backend: str = "auto") -> int:
    """Launch PyQt6 GUI if available, otherwise Tkinter fallback."""
    if backend in ("auto", "qt"):
        try:
            import PyQt6.QtWidgets  # noqa: F401
            return run_qt_gui(target_str, port)
        except ImportError:
            if backend == "qt":
                raise RuntimeError("PyQt6 is not installed. Run: pip install 'local-tv-stream[gui]'")
    return run_tk_gui(target_str, port)
