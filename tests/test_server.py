"""Cross-platform unit tests for local_tv_stream."""

from __future__ import annotations

import http.client
import pathlib
import tempfile
import time
import unittest

from local_tv_stream.server import (
    StreamState,
    find_sidecar_vtt,
    fmt_size,
    natural_key,
    parse_range_header,
    render_page_html,
    start_server,
)


class HelpersTest(unittest.TestCase):
    def test_parse_range_header(self) -> None:
        self.assertEqual(parse_range_header("bytes=0-15", 100), (0, 15))
        self.assertEqual(parse_range_header("bytes=10-", 100), (10, 99))
        self.assertEqual(parse_range_header("bytes=-16", 100), (84, 99))
        self.assertEqual(parse_range_header("bytes=90-500", 100), (90, 99))
        self.assertIsNone(parse_range_header("bytes=100-", 100))
        self.assertIsNone(parse_range_header("bytes=50-10", 100))
        self.assertIsNone(parse_range_header("bytes=-0", 100))
        self.assertIsNone(parse_range_header("bytes=-", 100))
        self.assertIsNone(parse_range_header("items=0-10", 100))
        self.assertIsNone(parse_range_header("bytes=0-1", 0))

    def test_natural_key_and_size(self) -> None:
        names = ["ep10.mp4", "ep2.mp4", "ep1.mp4"]
        self.assertEqual(sorted(names, key=natural_key), ["ep1.mp4", "ep2.mp4", "ep10.mp4"])
        self.assertEqual(fmt_size(512), "512 B")
        self.assertEqual(fmt_size(2048), "2.0 KB")


class ServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.payload = b"\x00\x00\x00\x18ftypmp42" + b"A" * 2048 + b"END_BYTES_012345"
        self.video = self.dir / "Movie (subtitled).mp4"
        self.other = self.dir / "Clip 2.mkv"
        self.sub_aligned = self.dir / "Movie (aligned).vtt"
        self.sub_other = self.dir / "Movie (1).sub1.vtt"

        self.video.write_bytes(self.payload)
        self.other.write_bytes(b"MKVDATA")
        self.sub_aligned.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHi\n", encoding="utf-8")
        self.sub_other.write_text("WEBVTT\n\n00:00:05.000 --> 00:00:07.000\nOther\n", encoding="utf-8")

        self.state = StreamState(target=self.video, is_folder=False)
        self.state.load_target(self.video)
        self.httpd, self.port, _ = start_server(self.state, 0)

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def _req(self, method: str, path: str, headers: dict[str, str] | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, dict(resp.getheaders()), data
        finally:
            conn.close()

    def test_sidecar_prefers_aligned_vtt(self) -> None:
        self.assertEqual(find_sidecar_vtt(self.video), self.sub_aligned.resolve())

    def test_single_file_endpoints_and_ranges(self) -> None:
        status, _, body = self._req("GET", "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("<video", text)
        self.assertIn("/sub/0", text)

        status, hdrs, body = self._req("HEAD", "/play")
        self.assertEqual(status, 200)
        self.assertEqual(hdrs.get("Accept-Ranges"), "bytes")
        self.assertEqual(int(hdrs["Content-Length"]), len(self.payload))
        self.assertEqual(body, b"")

        status, hdrs, body = self._req("GET", "/play", {"Range": "bytes=0-15"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.payload[:16])
        self.assertEqual(hdrs["Content-Range"], f"bytes 0-15/{len(self.payload)}")

        status, _, body = self._req("GET", "/play", {"Range": "bytes=-16"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.payload[-16:])

        status, _, _ = self._req("GET", "/play", {"Range": "bytes=99999999-"})
        self.assertEqual(status, 416)

        status, hdrs, body = self._req("GET", "/sub/0")
        self.assertEqual(status, 200)
        self.assertIn("text/vtt", hdrs.get("Content-Type", ""))
        self.assertTrue(body.decode("utf-8").startswith("WEBVTT"))

    def test_blocks_path_traversal(self) -> None:
        status, _, _ = self._req("GET", "/play/../../etc/passwd")
        self.assertEqual(status, 404)
        status, _, _ = self._req("GET", "/../pyproject.toml")
        self.assertEqual(status, 404)

    def _wait_for_bytes(self, expected: int, timeout: float = 2.0) -> int:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.state.lock:
                current = self.state.bytes_sent
            if current == expected:
                return current
            time.sleep(0.01)
        with self.state.lock:
            return self.state.bytes_sent

    def test_folder_mode_and_stats(self) -> None:
        self.state.load_target(self.dir)
        status, _, body = self._req("GET", "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("2 video files", text)
        self.assertIn("/play/0", text)
        self.assertIn("/play/1", text)

        status, _, data0 = self._req("GET", "/play/0")
        self.assertEqual(status, 200)
        self.assertEqual(data0, b"MKVDATA")
        self.assertEqual(self._wait_for_bytes(7), 7)

        status, _, data1 = self._req("GET", "/play/1")
        self.assertEqual(status, 200)
        self.assertEqual(data1, self.payload)
        self.assertEqual(self._wait_for_bytes(7 + len(self.payload)), 7 + len(self.payload))

    def test_html_escaping_for_special_filenames(self) -> None:
        special = self.dir / "a & b 'clip'.mp4"
        special.write_bytes(b"DATA")
        self.state.load_target(special)
        status, _, body = self._req("GET", "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("a &amp; b", text)
        self.assertIn("&#x27;clip&#x27;", text)

        escaped_doc = render_page_html("<script>x</script>", "ok").decode("utf-8")
        self.assertNotIn("<script>x</script>", escaped_doc)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", escaped_doc)


if __name__ == "__main__":
    unittest.main()
