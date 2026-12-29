"""Replays 2026-12-29: Instagram refused the reel bytes once with HTTP 400, then took the same file on a new container."""
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import requests
import tools.weekly_reel as w


class R:
    def __init__(self, code, body):
        self.status_code, self.body, self.ok, self.text = code, body, code < 400, str(body)

    def json(self):
        return self.body


def go(tmp_path, *uploads):
    """Returns (container or error text, urls posted to)."""
    f = tmp_path / "r.mp4"
    f.write_bytes(b"x")
    left, urls = list(uploads), []

    def post(url, **_):
        urls.append(url)
        return R(200, {"id": f"c{len(urls)}", "uri": "up"})

    def pieces(uri, _token, _video):  # the bytes go up in pieces since 2026-12-29
        urls.append(uri)
        return left.pop(0)
    with mock.patch.object(requests, "post", post), mock.patch.object(w, "send_in_pieces", pieces), \
            mock.patch.object(w, "shrink", lambda v: v), mock.patch.object(w.time, "sleep"), \
            mock.patch.object(requests, "get", lambda *a, **k: R(200, {"status_code": "FINISHED"})):
        try:
            return w.upload(f, "t")[1], urls
        except RuntimeError as e:
            return str(e), urls


BAD, GOOD = R(400, {"debug_info": "why"}), R(200, {"success": True})


def test_one_refusal_retries_on_a_new_container(tmp_path):
    got, urls = go(tmp_path, BAD, GOOD)
    assert got == "c3" and urls.count("up") == 2


def test_two_refusals_fail_and_say_why(tmp_path):
    got, _ = go(tmp_path, BAD, BAD)
    assert "HTTP 400" in got and "why" in got


def test_good_upload_goes_once_and_never_publishes(tmp_path):
    got, urls = go(tmp_path, GOOD)
    assert got == "c1" and len(urls) == 2 and not any("publish" in u for u in urls)
