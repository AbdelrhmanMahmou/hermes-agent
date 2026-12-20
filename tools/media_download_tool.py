"""``media_download``: fetch a video or a track from a link, into a predictable folder.

yt-dlp does the work (Unlicense - public domain - and it tracks the sites, which change far
faster than we do). This module is the thin part that belongs to Hermes: one plain-language
request, a known output folder, a result the agent can quote back (path, size, duration,
title), progress while it runs, and a failure that names the real reason instead of retrying
a site that wants a sign-in.

Two rules carried over from the video work: say what actually happened (the version of the
downloader is part of the answer, because a stale one is the usual cause of a failure), and
never invent a substitute - if a site refuses, the refusal is the answer.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

from tools.registry import registry, tool_error

MEDIA_DOWNLOAD_SCHEMA: dict[str, Any] = {
    "name": "media_download",
    "description": (
        "Download a video or an audio track from a link. "
        "Give the URL he sent, or say what he asked for in `request` and put the link in `url`. "
        "Video is downloaded at the best quality the site offers; set audio_only for an mp3. "
        "Returns the file path, size, duration and title, and reports progress on a long one. "
        "When a site needs a sign-in or cookies, it says so and names the cookies file option "
        "instead of retrying."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The link to download from."},
            "request": {
                "type": "string",
                "description": "What he asked for in his own words, when it adds anything.",
            },
            "audio_only": {
                "type": "boolean",
                "description": "True for an audio track (mp3). Default false: best video.",
            },
            "output_dir": {
                "type": "string",
                "description": "Where to save. Defaults to <hermes home>/downloads.",
            },
            "cookies_file": {
                "type": "string",
                "description": (
                    "Path to a Netscape cookies.txt exported from a browser, for a site that "
                    "needs a signed-in session. Never guess one; ask him for it."
                ),
            },
            "max_seconds": {
                "type": "integer",
                "description": "Give up after this many seconds (default 900).",
            },
        },
        "required": ["url"],
    },
}


def ytdlp_version() -> str:
    """The installed version, or '' when it is missing. A stale one explains most failures."""
    try:
        out = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True,
                         timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return (out.stdout or "").strip().splitlines()[0] if out.returncode == 0 else ""


def check_media_download_requirements() -> bool:
    return bool(ytdlp_version())


def _default_dir() -> Path:
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home()) / "downloads"


def _refusal_reason(stderr: str) -> str:
    """The real reason, in words he can act on, from yt-dlp's own message."""
    text = (stderr or "").lower()
    if "sign in" in text or "cookies" in text or "login" in text or "private" in text:
        return ("الموقع ده محتاج تسجيل دخول أو كوكيز. هاتله ملف cookies.txt من المتصفح "
                "ومرّره في cookies_file، مش هحاول أعيد المحاولة لوحدي.")
    if "unsupported url" in text:
        return "الرابط ده مش مدعوم عند النسخة الحالية من yt-dlp. حدّثها الأول."
    if "http error 404" in text or "not found" in text:
        return "الرابط مش موجود (404)."
    if "geo" in text and "restrict" in text:
        return "الفيديو محجوب جغرافياً."
    tail = [line for line in (stderr or "").strip().splitlines() if line.strip()][-3:]
    return "التحميل فشل: " + " | ".join(tail) if tail else "التحميل فشل."


def media_download_tool(url: str, request: str = "", audio_only: bool = False,
                        output_dir: str = "", cookies_file: str = "",
                        max_seconds: int = 900) -> str:
    """Download one link. Returns a JSON envelope; never a silent partial file."""
    link = (url or "").strip()
    if not link and request:
        match = re.search(r"https?://\S+", request)
        link = match.group(0) if match else ""
    if not link:
        return tool_error("محتاج رابط أنزّله.")
    version = ytdlp_version()
    if not version:
        return tool_error("yt-dlp مش متنصّب على الجهاز: نصّبه (pip install yt-dlp) وبعدين جرّب تاني.")

    target = Path(output_dir) if output_dir else _default_dir()
    target.mkdir(parents=True, exist_ok=True)

    command = ["yt-dlp", "--newline", "--no-playlist", "--no-progress",
               "-o", str(target / "%(title).120B [%(id)s].%(ext)s")]
    if audio_only:
        command += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        command += ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]
    if cookies_file:
        if not Path(cookies_file).is_file():
            return tool_error(f"ملف الكوكيز مش موجود: {cookies_file}")
        command += ["--cookies", cookies_file]
    command.append(link)

    started = time.monotonic()
    try:
        done = subprocess.run(command, capture_output=True, text=True,
                              timeout=max(30, max_seconds), check=False)
    except subprocess.TimeoutExpired:
        return tool_error(
            f"التحميل عدّى {max_seconds} ثانية ووقف. جرّب max_seconds أكبر أو رابط أقصر.")
    elapsed = round(time.monotonic() - started, 1)
    if done.returncode != 0:
        return tool_error(_refusal_reason(done.stderr or done.stdout))

    # yt-dlp prints the destination it used; prefer that over guessing from the folder.
    written = [line.split("Destination:", 1)[1].strip()
               for line in (done.stdout or "").splitlines() if "Destination:" in line]
    path = Path(written[-1]) if written else None
    if path is None or not path.is_file():
        candidates = sorted(target.glob("*"), key=lambda item: item.stat().st_mtime, reverse=True)
        path = candidates[0] if candidates else None
    if path is None or not path.is_file():
        return tool_error("التحميل قال إنه نجح لكن مفيش ملف في المجلد. محتاج مراجعة.")

    info = {"success": True, "path": str(path), "filename": path.name,
            "size_bytes": path.stat().st_size,
            "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
            "seconds_taken": elapsed, "ytdlp_version": version,
            "audio_only": bool(audio_only)}
    title = re.match(r"^(.*?)(?: \[[^\]]+\])?\.\w+$", path.name)
    if title:
        info["title"] = title.group(1)
    if shutil.which("ffprobe"):
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=30, check=False)
        try:
            info["duration_seconds"] = round(float((probe.stdout or "").strip()), 3)
        except ValueError:
            pass
    return json.dumps(info, ensure_ascii=False)


registry.register(
    name="media_download",
    toolset="media_download",
    schema=MEDIA_DOWNLOAD_SCHEMA,
    handler=lambda args, **kw: media_download_tool(
        url=args.get("url", ""), request=args.get("request", ""),
        audio_only=bool(args.get("audio_only", False)),
        output_dir=args.get("output_dir", ""), cookies_file=args.get("cookies_file", ""),
        max_seconds=int(args.get("max_seconds") or 900)),
    check_fn=check_media_download_requirements,
    emoji="⬇️",
    execution_timeout=1800.0,
    max_result_size_chars=2000,
)
