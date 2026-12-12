"""A small stand-in for the Synology Photos web API, for tests.

It answers only the calls SYNPhotoHelper makes (sign in/out, list photos, get a
thumbnail, set a description), in the shape those calls take on a real NAS as
far as public projects and notes show. It is not a full emulator.

Run it on its own to point the container at it:
    python tests/mock_synology.py --port 5000
"""
from __future__ import annotations

import argparse
import json
import threading
import uuid
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

PHOTOS_DIR = Path(__file__).parent / "photos"


@dataclass
class MockPhoto:
    id: int
    filename: str
    image: str | None  # file in tests/photos, None for a video
    description: str = ""
    type: str = "photo"
    thumb_ready: bool = True
    fail_set: bool = False


class MockSynology:
    def __init__(self, user: str = "photohelper", password: str = "secret"):
        self.user, self.password = user, password
        self.sessions: set[str] = set()
        self.spaces: dict[str, dict[int, MockPhoto]] = {"personal": {}, "shared": {}}
        self.calls: list[tuple[str, str]] = []
        self.expire_next = False  # answer the next call as if the session timed out
        self.lock = threading.Lock()

    def add(self, space: str, photo: MockPhoto) -> MockPhoto:
        self.spaces[space][photo.id] = photo
        return photo

    # ------------------------------------------------------------------ request handling
    def handle(self, form: dict[str, str]) -> tuple[int, str, bytes]:
        api, method = form.get("api", ""), form.get("method", "")
        with self.lock:
            self.calls.append((api, method))
            if api == "SYNO.API.Auth":
                return self._auth(method, form)
            sid = form.get("_sid")
            if sid not in self.sessions:
                return self._error(119)
            if self.expire_next:
                self.expire_next = False
                self.sessions.discard(sid)
                return self._error(119)
            space = "shared" if api.startswith("SYNO.FotoTeam") else "personal"
            if api.endswith("Browse.Item") and method == "list":
                return self._list(space, form)
            if api.endswith("Browse.Item") and method == "set":
                return self._set(space, form)
            if api.endswith(".Thumbnail") and method == "get":
                return self._thumbnail(space, form)
            return self._error(103)  # method does not exist

    def _auth(self, method: str, form: dict[str, str]) -> tuple[int, str, bytes]:
        if method == "login":
            if form.get("account") != self.user or form.get("passwd") != self.password:
                return self._error(400)
            sid = uuid.uuid4().hex
            self.sessions.add(sid)
            return self._ok({"sid": sid})
        if method == "logout":
            self.sessions.discard(form.get("_sid", ""))
            return self._ok({})
        return self._error(103)

    def _list(self, space: str, form: dict[str, str]) -> tuple[int, str, bytes]:
        offset, limit = int(form.get("offset", 0)), int(form.get("limit", 100))
        additional = json.loads(form.get("additional", "[]"))
        rows = []
        for p in sorted(self.spaces[space].values(), key=lambda p: p.id)[offset:offset + limit]:
            extra: dict = {}
            if "description" in additional:
                extra["description"] = p.description
            if "thumbnail" in additional:
                state = "ready" if p.thumb_ready else "broken"
                extra["thumbnail"] = {"cache_key": f"{p.id}_1700000000", "unit_id": p.id,
                                      "sm": state, "m": state, "xl": state, "preview": "broken"}
            rows.append({"id": p.id, "filename": p.filename, "type": p.type, "additional": extra})
        return self._ok({"list": rows})

    def _set(self, space: str, form: dict[str, str]) -> tuple[int, str, bytes]:
        ids = json.loads(form["id"])
        for photo_id in ids:
            photo = self.spaces[space].get(int(photo_id))
            if photo is None or photo.fail_set:
                return self._error(620)
            photo.description = form.get("description", "")
        return self._ok({})

    def _thumbnail(self, space: str, form: dict[str, str]) -> tuple[int, str, bytes]:
        photo = self.spaces[space].get(int(form.get("id", -1)))
        if photo is None or not photo.thumb_ready or photo.image is None:
            return self._error(803)
        if form.get("cache_key") != f"{photo.id}_1700000000" or form.get("type") != "unit":
            return self._error(120)
        return 200, "image/jpeg", (PHOTOS_DIR / photo.image).read_bytes()

    @staticmethod
    def _ok(data: dict) -> tuple[int, str, bytes]:
        return 200, "application/json", json.dumps({"success": True, "data": data}).encode()

    @staticmethod
    def _error(code: int) -> tuple[int, str, bytes]:
        return 200, "application/json", json.dumps({"success": False, "error": {"code": code}}).encode()

    # ------------------------------------------------------------------ server
    def serve(self, port: int = 0, host: str = "127.0.0.1") -> ThreadingHTTPServer:
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - name required by http.server
                if self.path.split("?")[0] != "/webapi/entry.cgi":
                    self.send_error(404)
                    return
                length = int(self.headers.get("Content-Length", 0))
                raw = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True)
                status, ctype, body = mock.handle({k: v[0] for k, v in raw.items()})
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):  # noqa: N802 - lets a person or a script see what was written
                if self.path != "/_mock/photos":
                    self.send_error(404)
                    return
                body = json.dumps({space: {pid: p.description for pid, p in photos.items()}
                                   for space, photos in mock.spaces.items()}, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):  # keep test output quiet
                pass

        server = ThreadingHTTPServer((host, port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server


def demo_library(mock: MockSynology) -> MockSynology:
    """The photo set used by the tests and the container check."""
    mock.add("personal", MockPhoto(1, "shop_sign.jpg", "ch_en_num.jpg"))
    mock.add("personal", MockPhoto(2, "news_jp.jpg", "japan.jpg", description="Trip to Osaka"))
    mock.add("personal", MockPhoto(3, "english.jpg", "en.jpg"))
    mock.add("personal", MockPhoto(4, "dark.jpg", "empty_black.jpg", description="Night sky"))
    mock.add("personal", MockPhoto(5, "clip.mp4", None, type="video"))
    mock.add("shared", MockPhoto(10, "shared_sign.jpg", "ch_en_num.jpg"))
    return mock


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()
    m = demo_library(MockSynology())
    srv = m.serve(args.port, args.host)
    print(f"Mock Synology Photos on http://{args.host}:{args.port} (user photohelper / secret)", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
