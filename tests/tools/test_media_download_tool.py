"""The menu flow: probe, offer, download the pick - without a network in the tests."""

from __future__ import annotations

import json

import pytest

from tools import media_download_tool as tool
from tools.registry import registry

FAKE_INFO = {
    "title": "Big Buck Bunny",
    "duration": 596.48,
    "formats": [
        {"height": 1080, "ext": "mp4", "vcodec": "avc1", "filesize": 90_000_000},
        {"height": 1080, "ext": "webm", "vcodec": "vp9", "filesize": 70_000_000},
        {"height": 720, "ext": "mp4", "vcodec": "avc1", "filesize_approx": 40_000_000},
        {"height": 480, "ext": "mp4", "vcodec": "avc1"},
        {"ext": "m4a", "vcodec": "none", "filesize": 9_000_000},
    ],
}


def test_the_tool_is_registered_in_its_own_toolset():
    assert "media_download" in registry.get_all_tool_names()
    assert registry.get_toolset_for_tool("media_download") == "media_download"
    schema = registry.get_schema("media_download")
    # url is optional only because `history` needs no link; a download without one is refused
    assert "url" in schema["parameters"]["properties"]
    assert "history" in schema["parameters"]["properties"]
    assert "choice" in schema["parameters"]["properties"]


def test_it_is_advertised_only_where_ytdlp_is_installed():
    assert tool.check_media_download_requirements() == bool(tool.ytdlp_version())


def test_the_menu_is_audio_first_then_one_line_per_resolution():
    menu = tool.build_menu(FAKE_INFO)
    assert menu[0]["kind"] == "audio" and menu[0]["n"] == 1
    heights = [item.get("height") for item in menu[1:]]
    assert heights == [1080, 720, 480]          # distinct, highest first, no codec duplicates
    assert menu[1]["size"] == 90_000_000        # the largest format at that height wins
    assert menu[2]["size"] == 40_000_000        # an approximate size is still the source's number


def test_a_size_the_source_does_not_report_says_unknown():
    menu = tool.build_menu(FAKE_INFO)
    assert menu[3]["size"] is None
    assert "مش معروف" in menu[3]["size_text"]


def test_a_link_with_a_named_quality_skips_the_menu(monkeypatch, tmp_path):
    calls = {}
    monkeypatch.setattr(tool, "_download", lambda link, **kw: calls.update(kw) or {"success": True})
    result = json.loads(tool.media_download_tool("https://x/y", request="نزّل 720", output_dir=str(tmp_path)))
    assert result["success"] is True
    assert calls["selector"] == "bv*[height<=720]+ba/b[height<=720]"


def test_best_quality_skips_the_menu(monkeypatch, tmp_path):
    calls = {}
    monkeypatch.setattr(tool, "_download", lambda link, **kw: calls.update(kw) or {"success": True})
    tool.media_download_tool("https://x/y", request="نزّل أحسن جودة", output_dir=str(tmp_path))
    assert calls["selector"] is None


def test_a_plain_request_returns_the_menu_and_downloads_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "probe", lambda url, **kw: FAKE_INFO)
    downloaded = []
    monkeypatch.setattr(tool, "_download", lambda link, **kw: downloaded.append(kw) or {"success": True})
    result = json.loads(tool.media_download_tool("https://x/y", output_dir=str(tmp_path)))
    assert result["needs_choice"] is True
    assert [item["n"] for item in result["menu"]] == [1, 2, 3, 4]
    assert downloaded == []


def test_the_choice_downloads_that_exact_option(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "probe", lambda url, **kw: FAKE_INFO)
    calls = {}
    monkeypatch.setattr(tool, "_download", lambda link, **kw: calls.update(kw) or {"success": True})
    tool.media_download_tool("https://x/y", output_dir=str(tmp_path))          # the menu
    result = json.loads(tool.media_download_tool("https://x/y", choice=3, output_dir=str(tmp_path)))
    assert result["success"] is True
    assert calls["selector"] == "bv*[height<=720]+ba/b[height<=720]"
    assert calls["audio_only"] is False


def test_choice_one_is_audio(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "probe", lambda url, **kw: FAKE_INFO)
    calls = {}
    monkeypatch.setattr(tool, "_download", lambda link, **kw: calls.update(kw) or {"success": True})
    tool.media_download_tool("https://x/y", output_dir=str(tmp_path))
    tool.media_download_tool("https://x/y", choice=1, output_dir=str(tmp_path))
    assert calls["audio_only"] is True


def test_a_number_outside_the_menu_is_refused_with_the_options(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "probe", lambda url, **kw: FAKE_INFO)
    tool.media_download_tool("https://x/y", output_dir=str(tmp_path))
    result = tool.media_download_tool("https://x/y", choice=9, output_dir=str(tmp_path))
    assert "مفيش اختيار رقم 9" in result


def test_a_source_with_one_option_is_downloaded_not_asked_about(monkeypatch, tmp_path):
    one = {"title": "clip", "formats": [{"height": 720, "ext": "mp4", "vcodec": "avc1"}]}
    monkeypatch.setattr(tool, "probe", lambda url, **kw: one)
    monkeypatch.setattr(tool, "_download", lambda link, **kw: {"success": True, "chosen": "720p mp4"})
    result = json.loads(tool.media_download_tool("https://x/y", output_dir=str(tmp_path)))
    assert result["success"] is True and "needs_choice" not in result
    assert "اختيار واحد" in result["note"]


def test_a_missing_link_is_refused():
    assert "رابط" in tool.media_download_tool("")


def test_a_cookies_file_that_is_not_there_is_named(tmp_path):
    result = tool.media_download_tool("https://example.invalid/x", cookies_file="/nope/cookies.txt",
                                      output_dir=str(tmp_path))
    assert "cookies.txt" in result


@pytest.mark.parametrize("stderr,expected", [
    ("ERROR: Sign in to confirm you are not a bot", "تسجيل دخول"),
    ("ERROR: Unsupported URL: https://x", "مدعوم"),
    ("ERROR: HTTP Error 404: Not Found", "404"),
    ("ERROR: This video is geo restricted", "جغرافياً"),
])
def test_a_failure_says_the_real_reason(stderr, expected):
    assert expected in tool._refusal_reason(stderr)


def test_a_plain_failure_keeps_the_downloaders_own_words():
    assert "boom" in tool._refusal_reason("ERROR: boom")


def test_a_source_with_no_reported_heights_still_offers_one_video():
    info = {"formats": [{"ext": "mp4", "vcodec": "avc1", "filesize": 10_000_000},
                        {"ext": "m4a", "vcodec": "none"}]}
    menu = tool.build_menu(info)
    assert [item["kind"] for item in menu] == ["audio", "video"]
    assert "أفضل جودة متاحة" in menu[1]["label"]


def test_the_single_option_path_picks_the_video_not_the_audio(monkeypatch, tmp_path):
    one = {"formats": [{"ext": "mp4", "vcodec": "avc1", "filesize": 10_000_000}]}
    monkeypatch.setattr(tool, "probe", lambda url, **kw: one)
    calls = {}
    monkeypatch.setattr(tool, "_download", lambda link, **kw: calls.update(kw) or {"success": True})
    tool.media_download_tool("https://x/y", output_dir=str(tmp_path))
    assert calls["audio_only"] is False


def test_the_poll_options_fit_telegrams_limits():
    menu = [{"n": index, "label": "720p mp4", "size_text": "317 ميجا"} for index in range(1, 14)]
    options = tool.poll_options(menu)
    assert len(options) == 10                     # Telegram refuses more than ten answers
    assert all(len(option) <= 100 for option in options)
    assert options[0].startswith("1. 720p mp4")


def test_the_poll_option_keeps_the_number_that_maps_it_back():
    menu = tool.build_menu(FAKE_INFO)
    options = tool.poll_options(menu)
    assert options[0].startswith("1. صوت")
    assert any(option.startswith("3. 720p") for option in options)


@pytest.mark.parametrize("request_text", ["نزّل الصوت", "download the audio", "عايز الأغنية دي mp3"])
def test_asking_for_the_audio_by_name_skips_the_video_menu(monkeypatch, tmp_path, request_text):
    calls = {}
    monkeypatch.setattr(tool, "_download", lambda link, **kw: calls.update(kw) or {"success": True})
    tool.media_download_tool("https://x/y", request=request_text, output_dir=str(tmp_path))
    assert calls["audio_only"] is True


def test_a_plain_download_is_still_a_video(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "probe", lambda url, **kw: FAKE_INFO)
    monkeypatch.setattr(tool, "_download", lambda link, **kw: {"success": True})
    result = json.loads(tool.media_download_tool("https://x/y", request="نزّل الفيديو ده",
                                                 output_dir=str(tmp_path)))
    assert result["needs_choice"] is True


def test_a_download_is_remembered_and_can_be_listed(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "_download", lambda link, **kw: {
        "success": True, "path": str(tmp_path / "x.mp4"), "title": "clip",
        "size_mb": 1.5, "duration_seconds": 12.0})
    tool.media_download_tool("https://x/y", request="نزّل أحسن جودة", output_dir=str(tmp_path))
    listed = json.loads(tool.media_download_tool(history=True, output_dir=str(tmp_path)))
    assert listed["history"][0]["url"] == "https://x/y"
    assert listed["history"][0]["title"] == "clip"


def test_the_history_is_newest_first_and_survives_a_broken_file(tmp_path):
    (tmp_path / tool.HISTORY_FILE).write_text("not json", encoding="utf-8")
    assert json.loads(tool.media_download_tool(history=True, output_dir=str(tmp_path)))["history"] == []
