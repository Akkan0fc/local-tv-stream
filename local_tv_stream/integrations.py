"""Cross-platform installers for mpv and file-manager context menus."""

from __future__ import annotations

import os
import platform
import shlex
import shutil
import stat
import sys
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
LUA_SOURCE = ASSETS_DIR / "local_stream.lua"


def _launcher_argv() -> list[str]:
    """Return a reliable argv that launches Local TV Stream on this OS."""
    system = platform.system()
    if system == "Windows":
        py_exe = Path(sys.executable)
        pyw = py_exe.with_name("pythonw.exe")
        if pyw.is_file():
            return [str(pyw), "-m", "local_tv_stream"]
    return [sys.executable, "-m", "local_tv_stream"]


def _mpv_config_dir() -> Path:
    system = platform.system()
    if system == "Windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "mpv"
        return Path.home() / "AppData" / "Roaming" / "mpv"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else Path.home() / ".config") / "mpv"


def install_mpv() -> list[str]:
    """Install local_stream.lua and script-opts pointing to this Python environment."""
    msgs: list[str] = []
    if not LUA_SOURCE.is_file():
        raise FileNotFoundError(f"Bundled mpv script missing: {LUA_SOURCE}")

    mpv_dir = _mpv_config_dir()
    scripts_dir = mpv_dir / "scripts"
    opts_dir = mpv_dir / "script-opts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    opts_dir.mkdir(parents=True, exist_ok=True)

    dest_lua = scripts_dir / "local_stream.lua"
    shutil.copy2(LUA_SOURCE, dest_lua)
    msgs.append(f"Installed mpv script: {dest_lua}")

    argv = _launcher_argv()
    conf = opts_dir / "local_stream.conf"
    # Store executable + args cleanly (supports spaces on Windows/macOS/Linux).
    lines = [
        f"command={argv[0]}",
        f"extra_args={' '.join(argv[1:])}",
    ]
    conf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    msgs.append(f"Wrote mpv options: {conf}")
    msgs.append("In mpv, press Alt+s while watching any local video to stream it.")
    return msgs


def _chmod_exec(path: Path) -> None:
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _install_linux_context_menu() -> list[str]:
    msgs: list[str] = []
    data_home = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    argv = _launcher_argv()
    exec_line = " ".join(shlex.quote(a) for a in argv) + " %f"

    # KDE Dolphin ServiceMenu (Plasma 6)
    kde_dir = data_home / "kio" / "servicemenus"
    kde_dir.mkdir(parents=True, exist_ok=True)
    kde_file = kde_dir / "local-tv-stream.desktop"
    kde_file.write_text(
        "[Desktop Entry]\n"
        "Type=Service\n"
        "MimeType=video/*;inode/directory;\n"
        "Actions=streamToTV;\n"
        "X-KDE-Priority=TopLevel\n\n"
        "[Desktop Action streamToTV]\n"
        "Name=Stream to Android TV\n"
        "Icon=video-television\n"
        f"Exec={exec_line}\n",
        encoding="utf-8",
    )
    _chmod_exec(kde_file)
    msgs.append(f"Installed Dolphin context menu: {kde_file}")

    # XDG application launcher ("Open With...")
    apps_dir = data_home / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    app_file = apps_dir / "local-tv-stream.desktop"
    app_file.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Local TV Stream\n"
        "Comment=Stream a local video or folder to Android TV over Wi-Fi\n"
        "Icon=video-television\n"
        f"Exec={exec_line}\n"
        "Terminal=false\n"
        "Categories=AudioVideo;Video;Network;\n"
        "MimeType=video/mp4;video/x-matroska;video/webm;video/quicktime;video/x-msvideo;video/mpeg;video/mp2t;video/ogg;inode/directory;\n",
        encoding="utf-8",
    )
    msgs.append(f"Installed app launcher (Open With): {app_file}")

    # GNOME Nautilus script (if Nautilus data dir exists)
    nautilus_root = data_home / "nautilus"
    if nautilus_root.exists() or shutil.which("nautilus"):
        n_dir = nautilus_root / "scripts"
        n_dir.mkdir(parents=True, exist_ok=True)
        n_file = n_dir / "Stream to Android TV"
        shell_cmd = " ".join(shlex.quote(a) for a in argv)
        n_file.write_text(
            "#!/bin/sh\n"
            'target="${1:-$PWD}"\n'
            f'exec {shell_cmd} "$target"\n',
            encoding="utf-8",
        )
        _chmod_exec(n_file)
        msgs.append(f"Installed Nautilus script: {n_file}")

    # Linux Mint Nemo action (if Nemo is present)
    nemo_root = data_home / "nemo"
    if nemo_root.exists() or shutil.which("nemo"):
        nemo_dir = nemo_root / "actions"
        nemo_dir.mkdir(parents=True, exist_ok=True)
        nemo_file = nemo_dir / "local-tv-stream.nemo_action"
        nemo_file.write_text(
            "[Nemo Action]\n"
            "Name=Stream to Android TV\n"
            "Comment=Stream video or folder over local Wi-Fi\n"
            f"Exec={' '.join(shlex.quote(a) for a in argv)} %F\n"
            "Icon-Name=video-television\n"
            "Selection=s\n"
            "Extensions=any;\n"
            "Mimetypes=video/*;inode/directory;\n",
            encoding="utf-8",
        )
        msgs.append(f"Installed Nemo action: {nemo_file}")

    return msgs


def _install_windows_context_menu() -> list[str]:
    msgs: list[str] = []
    appdata = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    sendto_dir = appdata / "Microsoft" / "Windows" / "SendTo"
    sendto_dir.mkdir(parents=True, exist_ok=True)

    argv = _launcher_argv()
    quoted_cmd = " ".join(f'"{a}"' for a in argv)
    cmd_file = sendto_dir / "Local TV Stream.cmd"
    cmd_file.write_text(f'@echo off\r\nstart "" {quoted_cmd} "%~1"\r\n', encoding="utf-8")
    msgs.append(f"Installed Windows SendTo shortcut: {cmd_file}")

    # Also register per-user right-click context menu entries (no Admin required)
    import winreg  # type: ignore[import-not-found]

    win_exec = f"{quoted_cmd} \"%1\""
    for reg_path in (
        r"Software\Classes\SystemFileAssociations\video\shell\LocalTVStream",
        r"Software\Classes\Directory\shell\LocalTVStream",
        r"Software\Classes\Directory\Background\shell\LocalTVStream",
    ):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "Stream to Android TV")
        cmd_val = win_exec.replace('"%1"', '"%V"') if "Background" in reg_path else win_exec
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_path + r"\command") as cmd_key:
            winreg.SetValueEx(cmd_key, "", 0, winreg.REG_SZ, cmd_val)
    msgs.append("Registered Windows Explorer right-click menu (HKCU, no admin required).")
    return msgs


def _install_macos_context_menu() -> list[str]:
    msgs: list[str] = []
    argv = _launcher_argv()
    shell_cmd = " ".join(shlex.quote(a) for a in argv)
    msgs.append(
        "macOS Finder Quick Action:\n"
        "  1. Open Automator → New Document → Quick Action.\n"
        '  2. Set "Workflow receives current" to "files or folders" in "Finder".\n'
        '  3. Add "Run Shell Script" with "Pass input: as arguments" and paste:\n'
        f'     {shell_cmd} "$1" >/dev/null 2>&1 &\n'
        '  4. Save as "Stream to Android TV".'
    )
    return msgs


def install_context_menu() -> list[str]:
    system = platform.system()
    if system == "Linux":
        return _install_linux_context_menu()
    if system == "Windows":
        return _install_windows_context_menu()
    if system == "Darwin":
        return _install_macos_context_menu()
    return [f"No automatic context-menu installer for OS: {system}"]


def install_all() -> list[str]:
    return install_mpv() + install_context_menu()


def uninstall_all() -> list[str]:
    msgs: list[str] = []
    mpv_dir = _mpv_config_dir()
    for p in (mpv_dir / "scripts" / "local_stream.lua", mpv_dir / "script-opts" / "local_stream.conf"):
        if p.exists():
            p.unlink()
            msgs.append(f"Removed: {p}")

    system = platform.system()
    if system == "Linux":
        data_home = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        for p in (
            data_home / "kio" / "servicemenus" / "local-tv-stream.desktop",
            data_home / "applications" / "local-tv-stream.desktop",
            data_home / "nautilus" / "scripts" / "Stream to Android TV",
            data_home / "nemo" / "actions" / "local-tv-stream.nemo_action",
        ):
            if p.exists():
                p.unlink()
                msgs.append(f"Removed: {p}")
    elif system == "Windows":
        appdata = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        cmd_file = appdata / "Microsoft" / "Windows" / "SendTo" / "Local TV Stream.cmd"
        if cmd_file.exists():
            cmd_file.unlink()
            msgs.append(f"Removed: {cmd_file}")
        import winreg  # type: ignore[import-not-found]

        for reg_path in (
            r"Software\Classes\SystemFileAssociations\video\shell\LocalTVStream",
            r"Software\Classes\Directory\shell\LocalTVStream",
            r"Software\Classes\Directory\Background\shell\LocalTVStream",
        ):
            for sub in (reg_path + r"\command", reg_path):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
                except FileNotFoundError:
                    pass
        msgs.append("Removed Windows Explorer context-menu entries (HKCU).")

    if not msgs:
        msgs.append("Nothing to remove.")
    return msgs
