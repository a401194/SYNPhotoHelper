"""SYNPhotoHelper: make text inside your photos searchable in Synology Photos.

It logs in to Synology Photos with a normal DSM account, downloads each
photo's thumbnail, reads the text in it with an OCR model that runs inside
this container, and appends that text to the photo's description. Synology
Photos' own search then finds the photo by the words in it.

Everything is configured with environment variables (see .env.example).
"""
from __future__ import annotations

import json
import logging
import os
import re
import signal
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Iterator

import requests

log = logging.getLogger("synphotohelper")

OCR_START = "[OCR]"
OCR_END = "[/OCR]"
_BLOCK_RE = re.compile(r"\s*\[OCR\].*?\[/OCR\]\s*", re.S)

SPACE_APIS = {
    # Personal space ("My photos") and Shared space ("Team" in the API).
    "personal": {"item": "SYNO.Foto.Browse.Item", "thumb": "SYNO.Foto.Thumbnail"},
    "shared": {"item": "SYNO.FotoTeam.Browse.Item", "thumb": "SYNO.FotoTeam.Thumbnail"},
}
SESSION_ERRORS = {106, 107, 119}  # timed out, duplicate login, invalid session id
PAGE = 500


# --------------------------------------------------------------------------- config
def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Config:
    url: str
    user: str
    password: str
    verify_ssl: bool = True
    spaces: list[str] = field(default_factory=lambda: ["personal"])
    interval_minutes: float = 60
    thumb_size: str = "xl"
    min_score: float = 0.5
    max_chars: int = 2000
    max_retries: int = 3
    dry_run: bool = False
    state_path: str = "/data/state.db"

    @classmethod
    def from_env(cls) -> "Config":
        missing = [n for n in ("SYNO_URL", "SYNO_USER", "SYNO_PASSWORD") if not os.environ.get(n)]
        if missing:
            raise SystemExit(f"Missing settings: {', '.join(missing)} (see .env.example)")
        spaces = [s.strip().lower() for s in os.environ.get("SYNO_SPACES", "personal").split(",") if s.strip()]
        unknown = [s for s in spaces if s not in SPACE_APIS]
        if unknown:
            raise SystemExit(f"SYNO_SPACES may only contain personal and shared, got: {unknown}")
        return cls(
            url=os.environ["SYNO_URL"].rstrip("/"),
            user=os.environ["SYNO_USER"],
            password=os.environ["SYNO_PASSWORD"],
            verify_ssl=_env_bool("SYNO_VERIFY_SSL", True),
            spaces=spaces,
            interval_minutes=float(os.environ.get("SCAN_INTERVAL_MINUTES", "60")),
            thumb_size=os.environ.get("THUMB_SIZE", "xl"),
            min_score=float(os.environ.get("OCR_MIN_SCORE", "0.5")),
            max_chars=int(os.environ.get("OCR_MAX_CHARS", "2000")),
            max_retries=int(os.environ.get("MAX_RETRIES", "3")),
            dry_run=_env_bool("DRY_RUN", False),
            state_path=os.environ.get("STATE_PATH", "/data/state.db"),
        )


# --------------------------------------------------------------------------- description
def merge_description(existing: str | None, ocr_text: str) -> str:
    """Put OCR text in a marked block at the end, keeping what the user wrote.

    Running it again replaces the old block instead of adding a second one.
    Empty OCR text removes the block.
    """
    user_text = re.sub(r"\n{3,}", "\n\n", _BLOCK_RE.sub("\n\n", existing or "")).strip()
    ocr_text = ocr_text.strip()
    if not ocr_text:
        return user_text
    block = f"{OCR_START} {ocr_text} {OCR_END}"
    return f"{user_text}\n\n{block}" if user_text else block


def has_ocr_block(description: str | None) -> bool:
    return bool(description) and OCR_START in description and OCR_END in description


def clean_ocr_lines(lines: list[tuple[str, float]], min_score: float, max_chars: int) -> str:
    """Join recognised lines into one searchable line, dropping weak or noisy ones."""
    kept: list[str] = []
    seen: set[str] = set()
    for text, score in lines:
        text = " ".join(text.replace(OCR_START, "").replace(OCR_END, "").split())
        if score < min_score or len(text) < 2 or text in seen:
            continue
        seen.add(text)
        kept.append(text)
    joined = " ".join(kept)
    if len(joined) > max_chars:  # characters, not bytes, so CJK text is cut safely
        joined = joined[:max_chars].rstrip()
    return joined


# --------------------------------------------------------------------------- OCR
class Ocr:
    """RapidOCR (PaddleOCR models on ONNX Runtime). Chinese and English built in.

    OCR_REC_MODEL and OCR_REC_KEYS can point at another PaddleOCR recognition
    model and its character list (for example a Japanese one placed in ./data).
    """

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR  # imported late so unit tests stay light

        extra = {}
        if os.environ.get("OCR_REC_MODEL"):
            extra["rec_model_path"] = os.environ["OCR_REC_MODEL"]
        if os.environ.get("OCR_REC_KEYS"):
            extra["rec_keys_path"] = os.environ["OCR_REC_KEYS"]
        self._engine = RapidOCR(**extra)

    def read(self, image: bytes) -> list[tuple[str, float]]:
        result, _ = self._engine(image)
        return [(str(text), float(score)) for _box, text, score in (result or [])]


# --------------------------------------------------------------------------- Synology API
class SynologyError(RuntimeError):
    def __init__(self, code: Any, api: str, method: str):
        super().__init__(f"Synology API error {code} in {api}.{method}")
        self.code = code


@dataclass
class Photo:
    id: int
    filename: str
    description: str | None
    thumbnail: dict[str, Any] | None


class SynologyPhotos:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.endpoint = f"{cfg.url}/webapi/entry.cgi"
        self.http = requests.Session()
        self.http.verify = cfg.verify_ssl
        self.sid: str | None = None

    def login(self) -> None:
        data = self._call(
            {"api": "SYNO.API.Auth", "version": "3", "method": "login",
             "account": self.cfg.user, "passwd": self.cfg.password, "session": "Foto"},
            retry_login=False,
        )
        self.sid = data["sid"]
        log.info("Signed in to Synology Photos as %s", self.cfg.user)

    def logout(self) -> None:
        if self.sid:
            try:
                self._call({"api": "SYNO.API.Auth", "version": "3", "method": "logout"}, retry_login=False)
            except Exception:  # noqa: BLE001 - logging out is best effort
                pass
            self.sid = None

    def _call(self, params: dict[str, Any], retry_login: bool = True) -> dict[str, Any]:
        body = dict(params)
        if self.sid:
            body["_sid"] = self.sid
        resp = self.http.post(self.endpoint, data=body, timeout=120)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("success"):
            return payload.get("data") or {}
        code = (payload.get("error") or {}).get("code")
        if retry_login and code in SESSION_ERRORS:
            log.info("Session expired, signing in again")
            self.login()
            return self._call(params, retry_login=False)
        if params.get("method") == "login" and code == 403:
            raise SystemExit("This DSM account uses 2-step verification. Use a separate account without it.")
        raise SynologyError(code, params.get("api", ""), params.get("method", ""))

    def photos(self, space: str) -> Iterator[Photo]:
        api = SPACE_APIS[space]["item"]
        offset = 0
        while True:
            data = self._call({
                "api": api, "version": "1", "method": "list", "offset": offset, "limit": PAGE,
                "additional": json.dumps(["thumbnail", "description"]),
            })
            rows = data.get("list") or []
            for raw in rows:
                if raw.get("type", "photo") not in {"photo", "live"}:
                    continue
                extra = raw.get("additional") or {}
                yield Photo(int(raw["id"]), raw.get("filename", ""), extra.get("description"),
                            extra.get("thumbnail"))
            if len(rows) < PAGE:
                return
            offset += PAGE

    def thumbnail(self, space: str, photo: Photo) -> bytes | None:
        thumb = photo.thumbnail or {}
        if not thumb.get("cache_key"):
            return None
        for size in dict.fromkeys([self.cfg.thumb_size, "xl", "m", "sm"]):
            if str(thumb.get(size, "")).lower() != "ready":
                continue
            resp = self.http.post(self.endpoint, timeout=120, data={
                "api": SPACE_APIS[space]["thumb"], "version": "1", "method": "get", "_sid": self.sid,
                "id": thumb.get("unit_id", photo.id), "type": "unit", "size": size,
                "cache_key": thumb["cache_key"],
            })
            resp.raise_for_status()
            if resp.headers.get("content-type", "").startswith("image/"):
                return resp.content
        return None

    def set_description(self, space: str, photo_id: int, description: str) -> None:
        self._call({"api": SPACE_APIS[space]["item"], "version": "1", "method": "set",
                    "id": json.dumps([photo_id]), "description": description})


# --------------------------------------------------------------------------- state
class State:
    """Remembers which photos were done, so each photo is read only once."""

    def __init__(self, path: str):
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS photos (space TEXT, id INTEGER, status TEXT, tries INTEGER DEFAULT 0,"
            " chars INTEGER DEFAULT 0, error TEXT, updated REAL, PRIMARY KEY (space, id))"
        )
        self.db.commit()

    def should_process(self, space: str, photo_id: int, max_retries: int) -> bool:
        row = self.db.execute("SELECT status, tries FROM photos WHERE space=? AND id=?", (space, photo_id)).fetchone()
        if row is None:
            return True
        status, tries = row
        return status == "waiting" or (status == "error" and tries < max_retries)

    def mark(self, space: str, photo_id: int, status: str, chars: int = 0, error: str | None = None) -> None:
        self.db.execute(
            "INSERT INTO photos (space, id, status, tries, chars, error, updated) VALUES (?,?,?,?,?,?,?)"
            " ON CONFLICT(space, id) DO UPDATE SET status=excluded.status, chars=excluded.chars,"
            " error=excluded.error, updated=excluded.updated,"
            " tries=CASE WHEN excluded.status='error' THEN photos.tries + 1 ELSE photos.tries END",
            (space, photo_id, status, 1 if status == "error" else 0, chars, error, time.time()),
        )
        self.db.commit()

    def counts(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT status, COUNT(*) FROM photos GROUP BY status").fetchall())


# --------------------------------------------------------------------------- main loop
def process_photo(api: SynologyPhotos, ocr: Ocr, state: State, cfg: Config, space: str, photo: Photo) -> str:
    if has_ocr_block(photo.description):
        state.mark(space, photo.id, "done")  # done before, e.g. the state file was lost
        return "done"
    image = api.thumbnail(space, photo)
    if image is None:
        state.mark(space, photo.id, "waiting", error="thumbnail not ready yet")
        return "waiting"
    text = clean_ocr_lines(ocr.read(image), cfg.min_score, cfg.max_chars)
    if not text:
        state.mark(space, photo.id, "no_text")
        return "no_text"
    new_description = merge_description(photo.description, text)
    if cfg.dry_run:
        log.info("[dry run] %s: %s", photo.filename, text[:120])
    else:
        api.set_description(space, photo.id, new_description)
        log.info("%s: %d characters of text added", photo.filename, len(text))
    state.mark(space, photo.id, "done", chars=len(text))
    return "done"


def run_once(api: SynologyPhotos, ocr: Ocr, state: State, cfg: Config) -> dict[str, int]:
    summary = {"done": 0, "no_text": 0, "waiting": 0, "error": 0, "skipped": 0}
    for space in cfg.spaces:
        for photo in api.photos(space):
            if not state.should_process(space, photo.id, cfg.max_retries):
                summary["skipped"] += 1
                continue
            try:
                summary[process_photo(api, ocr, state, cfg, space, photo)] += 1
            except SystemExit:
                raise
            except Exception as exc:  # noqa: BLE001 - one bad photo must not stop the rest
                log.warning("%s: %s", photo.filename, exc)
                state.mark(space, photo.id, "error", error=str(exc)[:500])
                summary["error"] += 1
    log.info("Scan finished: %s new with text, %s without text, %s waiting for thumbnails, %s errors,"
             " %s already done", summary["done"], summary["no_text"], summary["waiting"], summary["error"],
             summary["skipped"])
    return summary


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.from_env()
    if not cfg.verify_ssl:
        import urllib3

        urllib3.disable_warnings()
    once = "--once" in sys.argv
    stop = {"now": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))

    state = State(cfg.state_path)
    ocr = Ocr()
    api = SynologyPhotos(cfg)
    while not stop["now"]:
        try:
            api.login()
            run_once(api, ocr, state, cfg)
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001 - keep the container running and try later
            log.error("Scan failed: %s", exc)
        finally:
            api.logout()
        if once:
            break
        log.info("Next scan in %s minutes", cfg.interval_minutes)
        deadline = time.time() + cfg.interval_minutes * 60
        while not stop["now"] and time.time() < deadline:
            time.sleep(1)


if __name__ == "__main__":
    main()
