"""Command-line interface for Local TV Stream."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path

from . import __version__
from .integrations import install_all, install_context_menu, install_mpv, uninstall_all
from .server import StreamState, firewall_hint, get_lan_ip, start_server


def copy_clipboard_cli(text: str) -> bool:
    """Best-effort cross-platform clipboard copy for headless CLI mode."""
    system = platform.system()
    if system == "Darwin":
        candidates = [["pbcopy"]]
    elif system == "Windows":
        candidates = [["clip"]]
    else:
        candidates = [
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        ]
    for cmd in candidates:
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=text.encode("utf-8"), check=True, timeout=2)
                return True
            except (OSError, subprocess.SubprocessError):
                continue
    return False


def run_cli(state: StreamState, port: int) -> int:
    httpd, actual_port, _ = start_server(state, port)
    ip = get_lan_ip()
    _, is_folder, items, *_ = state.snapshot()
    main_url = f"http://{ip}:{actual_port}/" if is_folder else f"http://{ip}:{actual_port}/play"
    page_url = f"http://{ip}:{actual_port}/"
    fw_text, _ = firewall_hint(actual_port)

    copied = copy_clipboard_cli(main_url)
    print(f"Serving: {state.target}")
    print(f"Files:   {len(items)}")
    print(f"TV/VLC:  {main_url}" + ("  (copied)" if copied else ""))
    if not is_folder:
        print(f"Browser: {page_url}")
    print(fw_text)
    print("Press Ctrl+C to stop.")

    stop_ev = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop_ev.set())
    try:
        while not stop_ev.is_set():
            stop_ev.wait(0.5)
    finally:
        httpd.shutdown()
        httpd.server_close()
    return 0


def _has_display() -> bool:
    system = platform.system()
    if system in ("Windows", "Darwin"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="local-tv-stream",
        description="Stream a local video or folder to Android TV or any browser on your Wi-Fi.",
    )
    parser.add_argument("path", nargs="?", help="Video file or folder to stream.")
    parser.add_argument("-p", "--port", type=int, default=8765, help="Starting port (default: 8765).")
    parser.add_argument("--no-gui", action="store_true", help="Run headless in the terminal.")
    parser.add_argument(
        "--gui",
        choices=("auto", "qt", "tk"),
        default="auto",
        help="GUI backend (default: auto — PyQt6 if installed, else Tkinter).",
    )
    parser.add_argument("--install-mpv", action="store_true", help="Install the cross-platform mpv script (Alt+s).")
    parser.add_argument(
        "--install-context-menu",
        action="store_true",
        help="Install file-manager context menu integration for this OS.",
    )
    parser.add_argument(
        "--install-integrations",
        action="store_true",
        help="Install both the mpv script and file-manager integration for this OS.",
    )
    parser.add_argument(
        "--uninstall-integrations",
        action="store_true",
        help="Remove installed mpv and file-manager integrations.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    if args.install_integrations:
        for msg in install_all():
            print(msg)
        return 0
    if args.install_mpv:
        for msg in install_mpv():
            print(msg)
        return 0
    if args.install_context_menu:
        for msg in install_context_menu():
            print(msg)
        return 0
    if args.uninstall_integrations:
        for msg in uninstall_all():
            print(msg)
        return 0

    use_cli = args.no_gui or not _has_display()
    if use_cli:
        target_str = args.path or os.getcwd()
        state = StreamState(target=Path(target_str), is_folder=False)
        try:
            state.load_target(Path(target_str))
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        return run_cli(state, args.port)

    from .gui import run_gui

    try:
        return run_gui(args.path, args.port, backend=args.gui)
    except Exception as exc:
        print(f"GUI unavailable ({exc}); falling back to CLI.", file=sys.stderr)
        target_str = args.path or os.getcwd()
        state = StreamState(target=Path(target_str), is_folder=False)
        try:
            state.load_target(Path(target_str))
        except Exception as load_exc:
            print(f"Error: {load_exc}", file=sys.stderr)
            return 1
        return run_cli(state, args.port)
