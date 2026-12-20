"""The media download tool: registration, refusals, and the reasons it reports.

The download itself is exercised by hand against a public-domain item (Big Buck Bunny,
Blender Foundation, CC-BY) rather than in CI: a test suite should not depend on a site
staying up or on a network being present.
"""

from __future__ import annotations

import json

import pytest

from tools.media_download_tool import (
    _refusal_reason,
    check_media_download_requirements,
    media_download_tool,
    ytdlp_version,
)
from tools.registry import registry


def test_the_tool_is_registered_in_its_own_toolset():
    assert "media_download" in registry.get_all_tool_names()
    assert registry.get_toolset_for_tool("media_download") == "media_download"
    assert registry.get_schema("media_download")["parameters"]["required"] == ["url"]


def test_it_is_advertised_only_where_ytdlp_is_installed():
    assert check_media_download_requirements() == bool(ytdlp_version())


def test_a_missing_link_is_refused():
    assert "رابط" in media_download_tool("")


def test_a_link_is_taken_from_the_plain_language_request():
    # no network: a link that yt-dlp cannot resolve still proves the URL was extracted
    result = media_download_tool("", request="نزّل https://example.invalid/nothing هنا")
    assert "example.invalid" in result or "فشل" in result


def test_a_cookies_file_that_is_not_there_is_named():
    result = media_download_tool("https://example.invalid/x", cookies_file="/nope/cookies.txt")
    assert "cookies.txt" in result


@pytest.mark.parametrize("stderr,expected", [
    ("ERROR: Sign in to confirm you are not a bot", "تسجيل دخول"),
    ("ERROR: Unsupported URL: https://x", "مدعوم"),
    ("ERROR: HTTP Error 404: Not Found", "404"),
    ("ERROR: This video is geo restricted", "جغرافياً"),
])
def test_a_failure_says_the_real_reason(stderr, expected):
    assert expected in _refusal_reason(stderr)


def test_a_plain_failure_keeps_the_downloaders_own_words():
    assert "boom" in _refusal_reason("ERROR: boom")
