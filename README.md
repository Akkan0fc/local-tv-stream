# Local TV Stream

Stream any local video file or folder from your PC (**Windows, macOS, or Linux**) to an **Android TV**, phone, or browser on the same Wi-Fi network — with proper HTTP seeking (`206 Partial Content`), short TV-friendly URLs, optional sidecar `.vtt` subtitles for browsers, an **mpv** hotkey, and **file-manager context menus**.

- **Zero required dependencies** (Python 3.10+ standard library).
- **GUI auto-selection:** uses **PyQt6** (dark theme) if installed, falls back automatically to Python's built-in **Tkinter** UI, or runs headless with `--no-gui`.
- **Smooth seeking:** proper `Range` / `206` / `HEAD` support (unlike `python -m http.server`, scrubbing works in VLC, Nova Video Player, Kodi, and browsers).
- **Short URLs:** `http://<PC-IP>:8765/play` for a single file or `http://<PC-IP>:8765/` for a folder — no giant filenames to type with a TV remote.
- **Safe by design:** serves only the chosen file (or direct video/subtitle files inside the chosen folder) via integer indices; blocks path traversal and escapes HTML.

## Install

Requires **Python 3.10+**.

```bash
git clone https://github.com/Akkan0fc/local-tv-stream.git
cd local-tv-stream
pip install .
```

Optional sleek dark PyQt6 GUI (otherwise uses built-in Tkinter):

```bash
pip install ".[gui]"
```

You can also run it directly without installing:

```bash
python -m local_tv_stream /path/to/video.mp4
```

## Quick Start

```bash
# Open a file/folder picker GUI
local-tv-stream

# Stream a single video
local-tv-stream "/path/to/movie.mp4"

# Stream every video in a folder
local-tv-stream "/path/to/Movies"

# Headless terminal mode (auto-copies the URL when a clipboard tool is available)
local-tv-stream --no-gui "/path/to/movie.mp4"
```

### Playing on Android TV
1. Make sure your PC and Android TV are on the same Wi-Fi/LAN.
2. Open **VLC** (or **Nova Video Player** / **Kodi**) on Android TV.
3. Go to **More / Browse → Stream** and enter the short URL shown in the app (e.g. `http://192.168.1.42:8765/play`).
   - Direct-streaming keeps embedded MP4/MKV subtitles working properly, unlike Chromecast which often drops them.
   - Opening the root URL (`http://192.168.1.42:8765/`) in a phone or TV browser gives you a dark HTML5 player (auto-loading a matching sidecar `.vtt` subtitle file if present) or a clickable folder list.

## File Manager & mpv Integrations

Install the integrations for your OS with a single command:

```bash
local-tv-stream --install-integrations
```

Or individually:

```bash
local-tv-stream --install-mpv
local-tv-stream --install-context-menu
local-tv-stream --uninstall-integrations
```

What gets installed per OS:

- **mpv (Windows, macOS, Linux):** installs `local_stream.lua` and `script-opts/local_stream.conf`. Press **`Alt+s`** while playing any local video to open the stream window (detached, so closing `mpv` won't stop the stream).
- **Linux:**
  - **KDE Dolphin (Plasma 6):** right-click any video or folder → **Stream to Android TV** (`~/.local/share/kio/servicemenus/local-tv-stream.desktop`). Restart Dolphin once after installing.
  - **Open With / App Menu:** `~/.local/share/applications/local-tv-stream.desktop`.
  - **GNOME Nautilus / Cinnamon Nemo:** installs scripts/actions automatically if installed.
- **Windows:**
  - **Explorer Right-Click Menu** (per-user `HKCU`, no admin needed): right-click any video, folder, or folder background → **Stream to Android TV**.
  - **SendTo shortcut:** `%APPDATA%\Microsoft\Windows\SendTo\Local TV Stream.cmd`.
- **macOS:** prints ready-to-paste **Automator Quick Action** steps for Finder (takes ~30 seconds).

## Firewall Notes (if your TV can't connect)

- **Windows (Admin PowerShell/CMD):**
  ```powershell
  netsh advfirewall firewall add rule name="Local TV Stream 8765" dir=in action=allow protocol=TCP localport=8765
  ```
- **Linux (Fedora / Nobara / firewalld):**
  ```bash
  sudo firewall-cmd --add-port=8765/tcp
  ```
- **Linux (Ubuntu / Debian / ufw):**
  ```bash
  sudo ufw allow 8765/tcp
  ```
- **macOS:** allow incoming connections when prompted for Python under **System Settings → Network → Firewall**.

## CLI Options

```
local-tv-stream [path] [-p PORT] [--no-gui] [--gui {auto,qt,tk}]
                [--install-mpv] [--install-context-menu]
                [--install-integrations] [--uninstall-integrations]
                [--version]
```

## Development & Tests

```bash
python -m unittest discover -s tests -v
```

CI runs the test suite on Linux, macOS, and Windows (Python 3.10, 3.12, 3.13).

## License

MIT — see [LICENSE](LICENSE).
