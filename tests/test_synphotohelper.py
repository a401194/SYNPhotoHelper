"""Tests. Run inside the image:  docker build -t synphotohelper . && \
    docker run --rm -v "$PWD:/src" -w /src synphotohelper sh -c "pip install -q pytest && pytest -q tests"
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import synphotohelper as sph  # noqa: E402
from mock_synology import MockPhoto, MockSynology, demo_library  # noqa: E402


# --------------------------------------------------------------------------- description handling
def test_merge_keeps_user_text_and_adds_block():
    out = sph.merge_description("Trip to Osaka", "大阪 万博")
    assert out == "Trip to Osaka\n\n[OCR] 大阪 万博 [/OCR]"


def test_merge_on_empty_description():
    assert sph.merge_description(None, "hello") == "[OCR] hello [/OCR]"
    assert sph.merge_description("", "hello") == "[OCR] hello [/OCR]"


def test_merge_replaces_old_block_instead_of_adding_another():
    first = sph.merge_description("Mine", "old text")
    second = sph.merge_description(first, "new text")
    assert second == "Mine\n\n[OCR] new text [/OCR]"
    assert second.count("[OCR]") == 1


def test_merge_keeps_text_the_user_wrote_after_the_block():
    existing = "Before\n\n[OCR] old [/OCR]\n\nAfter"
    assert sph.merge_description(existing, "new") == "Before\n\nAfter\n\n[OCR] new [/OCR]"


def test_merge_with_no_text_removes_block():
    assert sph.merge_description("Mine\n\n[OCR] old [/OCR]", "") == "Mine"


def test_clean_lines_drops_weak_short_and_repeated_lines():
    lines = [("正品促销", 0.99), ("x", 0.99), ("noise", 0.2), ("正品促销", 0.98), ("  大桶装   更划算 ", 0.9)]
    assert sph.clean_ocr_lines(lines, 0.5, 2000) == "正品促销 大桶装 更划算"


def test_clean_lines_cuts_by_characters_not_bytes():
    text = sph.clean_ocr_lines([("中文" * 50, 0.99)], 0.5, 15)
    assert text == "中文" * 7 + "中"


def test_clean_lines_removes_marker_words_from_ocr_text():
    assert sph.clean_ocr_lines([("[OCR] sign [/OCR]", 0.9)], 0.5, 100) == "sign"


# --------------------------------------------------------------------------- state
def test_state_retries_errors_up_to_the_limit(tmp_path):
    state = sph.State(str(tmp_path / "s.db"))
    assert state.should_process("personal", 1, 2)
    state.mark("personal", 1, "error", error="boom")
    assert state.should_process("personal", 1, 2)
    state.mark("personal", 1, "error", error="boom")
    assert not state.should_process("personal", 1, 2)


def test_state_done_and_no_text_are_not_redone(tmp_path):
    state = sph.State(str(tmp_path / "s.db"))
    state.mark("personal", 1, "done", chars=5)
    state.mark("personal", 2, "no_text")
    state.mark("personal", 3, "waiting")
    assert not state.should_process("personal", 1, 3)
    assert not state.should_process("personal", 2, 3)
    assert state.should_process("personal", 3, 3)
    assert state.should_process("shared", 1, 3)  # spaces are kept apart


# --------------------------------------------------------------------------- against the mock NAS
@pytest.fixture(scope="session")
def ocr():
    return sph.Ocr()


@pytest.fixture()
def nas():
    mock = demo_library(MockSynology())
    server = mock.serve()
    yield mock, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def make(url, tmp_path, **kw):
    cfg = sph.Config(url=url, user="photohelper", password="secret",
                     state_path=str(tmp_path / "state.db"), **kw)
    api = sph.SynologyPhotos(cfg)
    api.login()
    return cfg, api, sph.State(cfg.state_path)


def test_ocr_reads_chinese_and_english(ocr):
    photos = Path(__file__).parent / "photos"
    zh = sph.clean_ocr_lines(ocr.read((photos / "ch_en_num.jpg").read_bytes()), 0.5, 2000)
    assert "正品促销" in zh and "5.8" in zh
    en = sph.clean_ocr_lines(ocr.read((photos / "en.jpg").read_bytes()), 0.5, 2000)
    assert len(en) > 20
    dark = sph.clean_ocr_lines(ocr.read((photos / "empty_black.jpg").read_bytes()), 0.5, 2000)
    assert dark == ""


def test_full_scan_writes_text_and_keeps_user_descriptions(nas, ocr, tmp_path):
    mock, url = nas
    cfg, api, state = make(url, tmp_path, spaces=["personal", "shared"])
    summary = sph.run_once(api, ocr, state, cfg)

    personal, shared = mock.spaces["personal"], mock.spaces["shared"]
    assert "正品促销" in personal[1].description and personal[1].description.startswith("[OCR]")
    assert personal[2].description.startswith("Trip to Osaka\n\n[OCR] ")  # user text kept
    assert personal[3].description.startswith("[OCR] ")
    assert personal[4].description == "Night sky"  # no text found: left alone
    assert personal[5].description == ""  # video skipped
    assert "正品促销" in shared[10].description  # Shared Space uses the FotoTeam API
    assert ("SYNO.FotoTeam.Browse.Item", "set") in mock.calls
    assert summary == {"done": 4, "no_text": 1, "waiting": 0, "error": 0, "skipped": 0}


def test_second_scan_does_no_work(nas, ocr, tmp_path):
    mock, url = nas
    cfg, api, state = make(url, tmp_path)
    sph.run_once(api, ocr, state, cfg)
    before = dict((k, p.description) for k, p in mock.spaces["personal"].items())
    mock.calls.clear()
    summary = sph.run_once(api, ocr, state, cfg)
    assert summary["skipped"] == 4 and summary["done"] == 0
    assert not [c for c in mock.calls if c[1] in {"set", "get"}]
    assert before == {k: p.description for k, p in mock.spaces["personal"].items()}


def test_lost_state_file_does_not_duplicate_text(nas, ocr, tmp_path):
    mock, url = nas
    cfg, api, state = make(url, tmp_path)
    sph.run_once(api, ocr, state, cfg)
    first = mock.spaces["personal"][2].description
    cfg2, api2, state2 = make(url, tmp_path / "fresh")
    sph.run_once(api2, ocr, state2, cfg2)
    assert mock.spaces["personal"][2].description == first


def test_one_failing_photo_does_not_stop_the_rest(nas, ocr, tmp_path):
    mock, url = nas
    mock.spaces["personal"][1].fail_set = True
    cfg, api, state = make(url, tmp_path, max_retries=2)
    summary = sph.run_once(api, ocr, state, cfg)
    assert summary["error"] == 1 and summary["done"] == 2
    assert mock.spaces["personal"][3].description.startswith("[OCR]")
    # It is tried again on the next scan, and works once the NAS accepts it.
    mock.spaces["personal"][1].fail_set = False
    summary = sph.run_once(api, ocr, state, cfg)
    assert summary["done"] == 1 and "正品促销" in mock.spaces["personal"][1].description


def test_photo_without_thumbnail_waits_for_it(nas, ocr, tmp_path):
    mock, url = nas
    mock.spaces["personal"][1].thumb_ready = False
    cfg, api, state = make(url, tmp_path, max_retries=1)
    assert sph.run_once(api, ocr, state, cfg)["waiting"] == 1
    assert sph.run_once(api, ocr, state, cfg)["waiting"] == 1  # still waiting, not given up
    mock.spaces["personal"][1].thumb_ready = True
    assert sph.run_once(api, ocr, state, cfg)["done"] == 1


def test_expired_session_signs_in_again(nas, ocr, tmp_path):
    mock, url = nas
    cfg, api, state = make(url, tmp_path)
    mock.expire_next = True
    summary = sph.run_once(api, ocr, state, cfg)
    assert summary["done"] == 3
    assert mock.calls.count(("SYNO.API.Auth", "login")) == 2


def test_dry_run_changes_nothing(nas, ocr, tmp_path):
    mock, url = nas
    cfg, api, state = make(url, tmp_path, dry_run=True)
    sph.run_once(api, ocr, state, cfg)
    assert not [c for c in mock.calls if c[1] == "set"]
    assert mock.spaces["personal"][1].description == ""


def test_wrong_password_is_reported(nas, tmp_path):
    _mock, url = nas
    api = sph.SynologyPhotos(sph.Config(url=url, user="photohelper", password="wrong",
                                        state_path=str(tmp_path / "s.db")))
    with pytest.raises(sph.SynologyError):
        api.login()


def test_settings_come_from_environment(monkeypatch):
    monkeypatch.setenv("SYNO_URL", "http://nas:5000/")
    monkeypatch.setenv("SYNO_USER", "u")
    monkeypatch.setenv("SYNO_PASSWORD", "p")
    monkeypatch.setenv("SYNO_SPACES", "personal, shared")
    monkeypatch.setenv("SYNO_VERIFY_SSL", "false")
    cfg = sph.Config.from_env()
    assert cfg.url == "http://nas:5000" and cfg.spaces == ["personal", "shared"] and not cfg.verify_ssl
    monkeypatch.setenv("SYNO_SPACES", "everything")
    with pytest.raises(SystemExit):
        sph.Config.from_env()
    monkeypatch.delenv("SYNO_PASSWORD")
    with pytest.raises(SystemExit):
        sph.Config.from_env()
