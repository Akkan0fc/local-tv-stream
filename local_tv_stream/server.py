"""Zero-dependency HTTP byte-range video streaming server."""

from __future__ import annotations

import html
import mimetypes
import platform
import re
import shutil
import socket
import socketserver
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

VIDEO_EXTS = {
    ".mp4", ".mkv", ".webm", ".m4v", ".mov", ".avi",
    ".wmv", ".flv", ".ts", ".m2ts", ".mpg", ".mpeg", ".ogv", ".3gp",
}

MIME_MAP = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
    ".wmv": "video/x-ms-wmv",
    ".flv": "video/x-flv",
    ".ts": "video/mp2t",
    ".m2ts": "video/mp2t",
    ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg",
    ".ogv": "video/ogg",
    ".3gp": "video/3gpp",
    ".vtt": "text/vtt; charset=utf-8",
    ".srt": "text/plain; charset=utf-8",
}

CHUNK_SIZE = 256 * 1024  # 256 KiB


def natural_key(text: str) -> list[int | str]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def fmt_size(num: int) -> str:
    val = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num} B"


def get_lan_ip() -> str:
    """Return the primary local LAN IPv4 address without sending network traffic."""
    for target in (("10.255.255.255", 1), ("192.168.1.1", 80), ("1.1.1.1", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            pass
        finally:
            sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def firewall_hint(port: int) -> tuple[str, str | None]:
    """Return (human-readable hint, optional copyable command) for the current OS."""
    system = platform.system()
    if system == "Windows":
        cmd = (
            f'netsh advfirewall firewall add rule name="Local TV Stream {port}" '
            f"dir=in action=allow protocol=TCP localport={port}"
        )
        return (f"If your TV can't connect, run in Admin PowerShell/CMD: {cmd}", cmd)
    if system == "Darwin":
        return (
            "If your TV can't connect, allow incoming connections for Python in "
            "System Settings → Network → Firewall.",
            None,
        )
    if shutil.which("firewall-cmd"):
        cmd = f"sudo firewall-cmd --add-port={port}/tcp"
        return (f"If your TV can't connect, allow port {port}: {cmd}", cmd)
    if shutil.which("ufw"):
        cmd = f"sudo ufw allow {port}/tcp"
        return (f"If your TV can't connect, allow port {port}: {cmd}", cmd)
    return (f"If your TV can't connect, allow inbound TCP port {port} in your firewall.", None)


def find_sidecar_vtt(video_path: Path) -> Path | None:
    """Find a matching .vtt subtitle file in the same directory as video_path."""
    parent = video_path.parent
    stem = video_path.stem
    exact = parent / f"{stem}.vtt"
    if exact.is_file():
        return exact.resolve()

    base = re.sub(
        r"\s*\((?:subtitled|aligned|embedded|fixed)\)\s*$", "", stem, flags=re.I
    ).strip()
    try:
        candidates = [p for p in parent.iterdir() if p.is_file() and p.suffix.lower() == ".vtt"]
    except OSError:
        return None
    if not candidates:
        return None

    for preferred in (f"{base} (aligned).vtt", f"{base}.vtt"):
        for cand in candidates:
            if cand.name.lower() == preferred.lower():
                return cand.resolve()

    matching = [c for c in candidates if c.stem.lower().startswith(base.lower())]
    if matching:
        matching.sort(key=lambda p: (0 if "aligned" in p.stem.lower() else 1, natural_key(p.name)))
        return matching[0].resolve()
    return None


@dataclass
class MediaItem:
    path: Path
    size: int
    sub_path: Path | None = None


@dataclass
class StreamState:
    target: Path
    is_folder: bool
    items: list[MediaItem] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    bytes_sent: int = 0
    active_requests: int = 0
    last_client: str = ""
    last_item: str = ""

    def load_target(self, target: Path) -> None:
        resolved = target.expanduser().resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Path not found: {resolved}")

        items: list[MediaItem] = []
        if resolved.is_dir():
            is_folder = True
            for entry in sorted(resolved.iterdir(), key=lambda x: natural_key(x.name)):
                if entry.is_file() and entry.suffix.lower() in VIDEO_EXTS:
                    rp = entry.resolve()
                    if rp.is_relative_to(resolved):
                        items.append(MediaItem(rp, rp.stat().st_size, find_sidecar_vtt(rp)))
        elif resolved.is_file():
            is_folder = False
            items.append(MediaItem(resolved, resolved.stat().st_size, find_sidecar_vtt(resolved)))
        else:
            raise ValueError(f"Unsupported path: {resolved}")

        with self.lock:
            self.target = resolved
            self.is_folder = is_folder
            self.items = items
            self.bytes_sent = 0
            self.last_client = ""
            self.last_item = ""

    def snapshot(self) -> tuple[Path, bool, list[MediaItem], int, int, str, str]:
        with self.lock:
            return (
                self.target,
                self.is_folder,
                list(self.items),
                self.bytes_sent,
                self.active_requests,
                self.last_client,
                self.last_item,
            )


def render_page_html(title: str, body: str) -> bytes:
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 24px; background: #0f1115; color: #eceff4;
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    line-height: 1.45;
  }}
  .wrap {{ max-width: 980px; margin: 0 auto; }}
  h1 {{ font-size: 1.35rem; margin: 0 0 6px; word-break: break-word; }}
  .meta {{ color: #9aa4b2; font-size: 0.92rem; margin-bottom: 18px; }}
  .card {{
    background: #171b22; border: 1px solid #262c36; border-radius: 14px;
    padding: 16px 18px; margin-bottom: 12px;
  }}
  .row {{
    display: flex; flex-wrap: wrap; align-items: center;
    justify-content: space-between; gap: 12px;
  }}
  .name {{ font-weight: 600; word-break: break-word; flex: 1 1 280px; }}
  .size {{ color: #9aa4b2; font-size: 0.9rem; white-space: nowrap; }}
  .btns {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  a.btn {{
    display: inline-block; padding: 9px 14px; border-radius: 9px;
    text-decoration: none; font-weight: 600; font-size: 0.92rem;
    background: #2563eb; color: #fff;
  }}
  a.btn.alt {{ background: #262c36; color: #e5e7eb; }}
  a.btn:focus, a.btn:hover {{ filter: brightness(1.12); outline: 2px solid #60a5fa; }}
  video {{
    width: 100%; max-height: 72vh; background: #000;
    border-radius: 12px; display: block; margin-bottom: 14px;
  }}
  .empty {{ color: #9aa4b2; padding: 28px; text-align: center; }}
  .back {{ margin-bottom: 14px; display: inline-block; color: #93c5fd; text-decoration: none; }}
</style>
</head>
<body><div class="wrap">{body}</div></body>
</html>"""
    return doc.encode("utf-8")


def parse_range_header(header: str, file_size: int) -> tuple[int, int] | None:
    """Parse HTTP Range header for bytes. Returns (start, end) inclusive, or None if invalid."""
    m = re.match(r"^\s*bytes=(\d*)-(\d*)\s*$", header)
    if not m or file_size <= 0:
        return None
    start_s, end_s = m.group(1), m.group(2)
    if not start_s and not end_s:
        return None
    if start_s and not end_s:
        start = int(start_s)
        end = file_size - 1
    elif not start_s and end_s:
        length = int(end_s)
        if length <= 0:
            return None
        start = max(0, file_size - length)
        end = file_size - 1
    else:
        start = int(start_s)
        end = min(int(end_s), file_size - 1)
    if start >= file_size or start > end:
        return None
    return start, end


def guess_content_type(path: Path) -> str:
    return (
        MIME_MAP.get(path.suffix.lower())
        or mimetypes.guess_type(path.name)[0]
        or "application/octet-stream"
    )


class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], handler_cls, state: StreamState):
        self.state = state
        super().__init__(server_address, handler_cls)


class StreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        return

    def _send_bytes(self, code: int, data: bytes, content_type: str, head_only: bool = False) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

    def _serve_file(self, path: Path, content_type: str, head_only: bool, track_stats: bool) -> None:
        if not path.is_file():
            self._send_bytes(404, b"Not found\n", "text/plain; charset=utf-8", head_only)
            return

        file_size = path.stat().st_size
        range_hdr = self.headers.get("Range")
        if range_hdr:
            parsed = parse_range_header(range_hdr, file_size)
            if parsed is None:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
                return
            start, end = parsed
            status = 206
        else:
            start, end = 0, max(0, file_size - 1)
            status = 200

        length = (end - start + 1) if file_size > 0 else 0
        encoded_name = urllib.parse.quote(path.name)
        ascii_name = path.name.encode("ascii", "replace").decode("ascii").replace('"', "_")

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header(
            "Content-Disposition",
            f'inline; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded_name}',
        )
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Connection", "close")
        self.end_headers()

        if head_only or length == 0:
            return

        state: StreamState = self.server.state  # type: ignore[attr-defined]
        client_ip = self.client_address[0]
        if track_stats:
            with state.lock:
                state.active_requests += 1
                state.last_client = client_ip
                state.last_item = path.name

        try:
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    data = fh.read(min(CHUNK_SIZE, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    n = len(data)
                    remaining -= n
                    if track_stats:
                        with state.lock:
                            state.bytes_sent += n
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass
        finally:
            if track_stats:
                with state.lock:
                    state.active_requests = max(0, state.active_requests - 1)

    def _render_player(self, idx: int, item: MediaItem, show_back: bool) -> bytes:
        back_html = '<a class="back" href="/">← Back to folder</a>' if show_back else ""
        track_html = ""
        sub_btn = ""
        if item.sub_path is not None:
            track_html = f'<track kind="subtitles" srclang="en" label="English" src="/sub/{idx}" default>'
            sub_btn = f'<a class="btn alt" href="/sub/{idx}">Subtitles (.vtt)</a>'
        body = (
            f"{back_html}"
            f"<h1>{html.escape(item.path.name)}</h1>"
            f'<div class="meta">{fmt_size(item.size)} &bull; Direct HTTP stream with seeking</div>'
            f'<video controls playsinline preload="metadata" src="/play/{idx}">{track_html}</video>'
            f'<div class="btns">'
            f'<a class="btn" href="/play/{idx}">Direct Stream (VLC / Download)</a>'
            f"{sub_btn}"
            f"</div>"
        )
        return render_page_html(item.path.name, body)

    def _handle(self, head_only: bool) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        state: StreamState = self.server.state  # type: ignore[attr-defined]
        target, is_folder, items, *_ = state.snapshot()

        if route in ("/", "/index.html"):
            if not items:
                body = (
                    f"<h1>{html.escape(target.name)}</h1>"
                    '<div class="card empty">No video files found in this folder.</div>'
                )
                self._send_bytes(200, render_page_html(target.name, body), "text/html; charset=utf-8", head_only)
                return
            if not is_folder and len(items) == 1:
                self._send_bytes(200, self._render_player(0, items[0], show_back=False), "text/html; charset=utf-8", head_only)
                return

            cards = []
            for idx, item in enumerate(items):
                sub_badge = " &bull; .vtt detected" if item.sub_path else ""
                cards.append(
                    f'<div class="card"><div class="row">'
                    f'<div class="name">{html.escape(item.path.name)}'
                    f'<div class="size">{fmt_size(item.size)}{sub_badge}</div></div>'
                    f'<div class="btns">'
                    f'<a class="btn" href="/play/{idx}">Stream / VLC</a>'
                    f'<a class="btn alt" href="/watch/{idx}">Browser Player</a>'
                    f"</div></div></div>"
                )
            plural = "s" if len(items) != 1 else ""
            body = (
                f"<h1>{html.escape(target.name)}</h1>"
                f'<div class="meta">{len(items)} video file{plural} ready to stream</div>'
                + "".join(cards)
            )
            self._send_bytes(200, render_page_html(target.name, body), "text/html; charset=utf-8", head_only)
            return

        if route == "/play":
            if not items:
                self._send_bytes(404, b"No video loaded\n", "text/plain; charset=utf-8", head_only)
                return
            item = items[0]
            self._serve_file(item.path, guess_content_type(item.path), head_only, track_stats=True)
            return

        m_play = re.match(r"^/play/(\d+)$", route)
        if m_play:
            idx = int(m_play.group(1))
            if 0 <= idx < len(items):
                item = items[idx]
                self._serve_file(item.path, guess_content_type(item.path), head_only, track_stats=True)
                return

        m_watch = re.match(r"^/watch/(\d+)$", route)
        if m_watch:
            idx = int(m_watch.group(1))
            if 0 <= idx < len(items):
                self._send_bytes(200, self._render_player(idx, items[idx], show_back=is_folder), "text/html; charset=utf-8", head_only)
                return

        m_sub = re.match(r"^/sub/(\d+)$", route)
        if m_sub:
            idx = int(m_sub.group(1))
            if 0 <= idx < len(items) and items[idx].sub_path is not None:
                self._serve_file(items[idx].sub_path, "text/vtt; charset=utf-8", head_only, track_stats=False)
                return

        self._send_bytes(404, b"Not found\n", "text/plain; charset=utf-8", head_only)

    def do_GET(self) -> None:
        self._handle(head_only=False)

    def do_HEAD(self) -> None:
        self._handle(head_only=True)


def start_server(state: StreamState, preferred_port: int = 8765) -> tuple[ThreadedHTTPServer, int, threading.Thread]:
    last_err: Exception | None = None
    ports = list(range(preferred_port, preferred_port + 35)) + [0]
    for port in ports:
        try:
            httpd = ThreadedHTTPServer(("0.0.0.0", port), StreamHandler, state)
            actual_port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            return httpd, actual_port, thread
        except OSError as exc:
            last_err = exc
    raise RuntimeError(f"Could not bind HTTP server: {last_err}")
