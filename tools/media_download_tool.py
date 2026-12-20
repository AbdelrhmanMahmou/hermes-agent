"""``media_download``: show him the choices, then fetch the one he picked.

yt-dlp does the work (Unlicense - public domain - and it tracks the sites, which change far
faster than we do). This module is the part that belongs to Hermes: probe first, offer the
distinct options as a short numbered list with the sizes the source actually reports, and only
then download. "Best quality" or a named resolution skips the question, and a source with one
option is downloaded rather than turned into a question with one answer.

Two rules carried over from the video work: never invent a number (a size the probe does not
report is "unknown", not an estimate), and never invent a substitute - if a site refuses, the
refusal is the answer.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

from gateway.pending_menu import set_pending
from gateway.session_context import get_session_env
from gateway.user_scope import ScopeRefusal, scope_from_env
from hermes_constants import get_hermes_home
from tools.registry import registry, tool_error

logger = logging.getLogger(__name__)

MEDIA_DOWNLOAD_SCHEMA: dict[str, Any] = {
    "name": "media_download",
    "description": (
        "Download a video or track from a link, after he picks. "
        "Call it with just the URL first: it probes the source and returns a numbered menu "
        "(audio only, then each distinct resolution with its real size). He answers with a "
        "number, and you call again with `choice` set to it. If he already said 'best quality' "
        "or named a resolution, pass `best` or `quality` and it downloads straight away. "
        "A source with a single option downloads without asking. Returns the file path, size, "
        "duration and title; a site needing a sign-in is reported with the cookies_file option "
        "instead of retried."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The link to download from."},
            "request": {
                "type": "string",
                "description": "What he asked for in his own words, when it adds anything.",
            },
            "choice": {
                "type": "integer",
                "description": "The number he picked from the menu this tool returned.",
            },
            "best": {
                "type": "boolean",
                "description": "Download the best quality without asking (he said so).",
            },
            "quality": {
                "type": "integer",
                "description": "A resolution he named, e.g. 1080. Downloads that one without asking.",
            },
            "audio_only": {
                "type": "boolean",
                "description": "Audio track only, as mp3.",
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
            "history": {
                "type": "boolean",
                "description": (
                    "List what has been downloaded before, newest first - so 'get that again' "
                    "does not need the link to be found a second time."
                ),
            },
        },
        "required": [],
    },
}

MENU_FILE = ".media_download_menu.json"
HISTORY_FILE = ".media_download_history.json"
HISTORY_LIMIT = 100
_BEST_WORDS = ("best", "أحسن", "احسن", "أعلى", "اعلى", "أفضل", "افضل", "highest")
# "نزّل الصوت" is a request for the audio, not for the video - his own example of a change
_AUDIO_WORDS = ("صوت", "أوديو", "اوديو", "audio", "mp3", "أغنية", "اغنية", "song", "music")


def ytdlp_version() -> str:
    """The installed version, or '' when it is missing. A stale one explains most failures."""
    try:
        out = subprocess.run(["yt-dlp", "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return (out.stdout or "").strip().splitlines()[0] if out.returncode == 0 else ""


def check_media_download_requirements() -> bool:
    return bool(ytdlp_version())


def _default_dir() -> Path:
    """Where downloads land: the speaker's own folder when the runtime named one.

    His installation's downloads folder is for a run with no identity at all (the CLI on his own
    machine). A guest's files go in the guest's own folder, so neither of them lists the other's
    downloads.
    """
    shared = Path(get_hermes_home()) / "downloads"
    try:
        return scope_from_env().workspace("downloads", shared=shared)
    except ScopeRefusal:  # a blocked speaker gets no space at all; the caller refuses
        raise
    except Exception:  # no runtime identity (the CLI on his own machine): the shared folder
        logger.warning("downloads: no speaker scope, using the shared folder", exc_info=True)
        return shared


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


def _size_of(fmt: dict[str, Any]) -> Optional[int]:
    """The size the source reports for one format, or None. Never an estimate."""
    for key in ("filesize", "filesize_approx"):
        value = fmt.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    return None


def _human_size(size: Optional[int]) -> str:
    if not size:
        return "الحجم مش معروف"
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.0f} ميجا"
    return f"{size / 1024:.0f} كيلو"


def build_menu(info: dict[str, Any]) -> list[dict[str, Any]]:
    """The distinct, downloadable options: audio first, then one entry per resolution.

    A source often reports dozens of formats that differ only by codec or bitrate. What he can
    act on is the resolution, so they collapse to one entry each - highest reported size wins
    within a resolution, and the size stays whatever the source said.
    """
    # "none" means audio-only; a missing vcodec is unknown, not absent (archive.org omits it),
    # and dropping those left a video-only item with an audio-only menu.
    formats = [fmt for fmt in (info.get("formats") or []) if fmt.get("vcodec") != "none"]
    by_height: dict[int, dict[str, Any]] = {}
    for fmt in formats:
        height = fmt.get("height")
        if not isinstance(height, int) or height <= 0:
            continue
        current = by_height.get(height)
        if current is None or (_size_of(fmt) or 0) > (_size_of(current) or 0):
            by_height[height] = fmt
    menu: list[dict[str, Any]] = [{
        "n": 1, "kind": "audio", "label": "صوت بس (mp3)",
        "ext": "mp3", "size": None, "size_text": "الحجم بيتحدد وقت التحميل",
        "selector": None, "audio_only": True,
    }]
    if not by_height and formats:
        # a source that reports no height at all (archive.org does this) still has a video;
        # one honest entry beats an empty menu or an invented resolution
        best = max(formats, key=lambda fmt: _size_of(fmt) or 0)
        size = _size_of(best)
        menu.append({
            "n": len(menu) + 1, "kind": "video", "height": None,
            "label": f"فيديو {best.get('ext') or 'mp4'} (أفضل جودة متاحة)",
            "ext": best.get("ext") or "mp4", "size": size, "size_text": _human_size(size),
            "selector": None, "audio_only": False,
        })
    for height in sorted(by_height, reverse=True):
        fmt = by_height[height]
        size = _size_of(fmt)
        menu.append({
            "n": len(menu) + 1, "kind": "video", "height": height,
            "label": f"{height}p {fmt.get('ext') or 'mp4'}",
            "ext": fmt.get("ext") or "mp4", "size": size, "size_text": _human_size(size),
            "selector": f"bv*[height<={height}]+ba/b[height<={height}]", "audio_only": False,
        })
    return menu


def probe(url: str, *, cookies_file: str = "", max_seconds: int = 120) -> dict[str, Any]:
    """Ask the source what it has, without downloading anything."""
    command = ["yt-dlp", "-J", "--no-playlist", "--no-warnings"]
    if cookies_file:
        command += ["--cookies", cookies_file]
    command.append(url)
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=max(30, max_seconds), check=False)
    if done.returncode != 0:
        raise RuntimeError(_refusal_reason(done.stderr or done.stdout))
    return json.loads(done.stdout or "{}")


def _history_path(target: Path) -> Path:
    """Where this speaker's download history lives: their own space, else the target folder.

    A history is personal, so it is keyed to the identity the runtime exported for this turn. The
    target folder's own file is used only by a run with no identity at all (the CLI on his own
    machine); a speaker who may not have a downloads space gets a private one, never the file that
    would list somebody else's downloads.
    """
    try:
        return scope_from_env().workspace("downloads", shared=target) / HISTORY_FILE
    except ScopeRefusal:
        raise
    except Exception:  # no identity: the folder's own file, never somebody else's history
        logger.warning("downloads: no speaker scope for the history file", exc_info=True)
        return target / HISTORY_FILE


def record_download(target: Path, url: str, result: dict[str, Any]) -> None:
    """Remember what was downloaded, so the next request can be "the same one as before"."""
    path = _history_path(target)
    try:
        history = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(history, list):
            history = []
    except (OSError, ValueError):
        history = []
    history.append({
        "url": url, "path": result.get("path"), "title": result.get("title"),
        "chosen": result.get("chosen"), "audio_only": result.get("audio_only"),
        "size_mb": result.get("size_mb"), "duration_seconds": result.get("duration_seconds"),
        "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    path.write_text(json.dumps(history[-HISTORY_LIMIT:], ensure_ascii=False, indent=1),
                    encoding="utf-8")


def read_history(target: Path) -> list[dict[str, Any]]:
    try:
        history = json.loads(_history_path(target).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return list(reversed(history)) if isinstance(history, list) else []


def _menu_path(target: Path) -> Path:
    return target / MENU_FILE


def _remember_menu(target: Path, url: str, menu: list[dict[str, Any]]) -> None:
    _menu_path(target).write_text(
        json.dumps({"url": url, "menu": menu}, ensure_ascii=False), encoding="utf-8")


def _recall_menu(target: Path, url: str) -> list[dict[str, Any]]:
    try:
        saved = json.loads(_menu_path(target).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return saved.get("menu") or [] if saved.get("url") == url else []


def _download(link: str, *, selector: Optional[str], audio_only: bool, target: Path,
              cookies_file: str, max_seconds: int) -> dict[str, Any]:
    command = ["yt-dlp", "--newline", "--no-playlist", "--no-progress",
               "-o", str(target / "%(title).120B [%(id)s].%(ext)s")]
    if audio_only:
        command += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        command += ["-f", selector or "bv*+ba/b", "--merge-output-format", "mp4"]
    if cookies_file:
        command += ["--cookies", cookies_file]
    command.append(link)
    started = time.monotonic()
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=max(30, max_seconds), check=False)
    elapsed = round(time.monotonic() - started, 1)
    if done.returncode != 0:
        raise RuntimeError(_refusal_reason(done.stderr or done.stdout))
    written = [line.split("Destination:", 1)[1].strip()
               for line in (done.stdout or "").splitlines() if "Destination:" in line]
    path = Path(written[-1]) if written else None
    if path is None or not path.is_file():
        candidates = sorted(target.glob("*"), key=lambda item: item.stat().st_mtime, reverse=True)
        path = candidates[0] if candidates else None
    if path is None or not path.is_file():
        raise RuntimeError("التحميل قال إنه نجح لكن مفيش ملف في المجلد. محتاج مراجعة.")
    info: dict[str, Any] = {
        "success": True, "path": str(path), "filename": path.name,
        "size_bytes": path.stat().st_size,
        "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        "seconds_taken": elapsed, "ytdlp_version": ytdlp_version(),
        "audio_only": audio_only,
    }
    title = re.match(r"^(.*?)(?: \[[^\]]+\])?\.\w+$", path.name)
    if title:
        info["title"] = title.group(1)
    if shutil.which("ffprobe"):
        probe_out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30, check=False)
        try:
            info["duration_seconds"] = round(float((probe_out.stdout or "").strip()), 3)
        except ValueError:
            pass
    return info


def _wants_best(request: str, best: bool) -> bool:
    if best:
        return True
    text = (request or "").casefold()
    return any(word in text for word in _BEST_WORDS)


def _wants_audio(request: str, audio_only: bool) -> bool:
    if audio_only:
        return True
    text = (request or "").casefold()
    return any(word in text for word in _AUDIO_WORDS)


def _named_quality(request: str) -> Optional[int]:
    match = re.search(r"\b(2160|1440|1080|720|480|360|240)\b", request or "")
    return int(match.group(1)) if match else None


def media_download_tool(url: str = "", request: str = "", choice: Optional[int] = None,
                        best: bool = False, quality: Optional[int] = None,
                        audio_only: bool = False, output_dir: str = "",
                        cookies_file: str = "", max_seconds: int = 900,
                        history: bool = False) -> str:
    """Probe, offer, then download the pick. Returns JSON: a menu, or the finished file."""
    target_dir = Path(output_dir) if output_dir else _default_dir()
    if history:
        return json.dumps({"success": True, "history": read_history(target_dir)},
                          ensure_ascii=False)
    link = (url or "").strip()
    if not link and request:
        found = re.search(r"https?://\S+", request)
        link = found.group(0) if found else ""
    if not link:
        return tool_error("محتاج رابط أنزّله.")
    if not ytdlp_version():
        return tool_error("yt-dlp مش متنصّب على الجهاز: نصّبه (pip install yt-dlp) وبعدين جرّب تاني.")

    target = Path(output_dir) if output_dir else _default_dir()
    target.mkdir(parents=True, exist_ok=True)
    if cookies_file and not Path(cookies_file).is_file():
        return tool_error(f"ملف الكوكيز مش موجود: {cookies_file}")

    audio_only = _wants_audio(request, audio_only)
    wanted_quality = quality or _named_quality(request)
    # he already said what he wants: no menu
    if audio_only or _wants_best(request, best) or wanted_quality:
        selector = None
        if wanted_quality:
            selector = f"bv*[height<={wanted_quality}]+ba/b[height<={wanted_quality}]"
        try:
            finished = _download(link, selector=selector, audio_only=bool(audio_only),
                                 target=target, cookies_file=cookies_file,
                                 max_seconds=max_seconds)
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            return tool_error(str(exc))
        record_download(target, link, finished)
        return json.dumps(finished, ensure_ascii=False)

    # he picked from a menu we gave him
    if choice is not None:
        menu = _recall_menu(target, link)
        if not menu:
            try:
                info = probe(link, cookies_file=cookies_file)
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                return tool_error(str(exc))
            menu = build_menu(info)
            _remember_menu(target, link, menu)
        picked = next((item for item in menu if item["n"] == int(choice)), None)
        if picked is None:
            options = "، ".join(str(item["n"]) for item in menu)
            return tool_error(f"مفيش اختيار رقم {choice}. المتاح: {options}.")
        try:
            result = _download(link, selector=picked.get("selector"),
                               audio_only=bool(picked.get("audio_only")), target=target,
                               cookies_file=cookies_file, max_seconds=max_seconds)
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            return tool_error(str(exc))
        result["chosen"] = picked["label"]
        record_download(target, link, result)
        return json.dumps(result, ensure_ascii=False)

    # a fresh request: probe and offer
    try:
        info = probe(link, cookies_file=cookies_file)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        return tool_error(str(exc))
    menu = build_menu(info)
    if len(menu) <= 2:
        # audio plus one video option is not a choice worth asking about
        picked = next((item for item in menu if item["kind"] == "video"), menu[-1])
        try:
            result = _download(link, selector=picked.get("selector"),
                               audio_only=bool(picked.get("audio_only")), target=target,
                               cookies_file=cookies_file, max_seconds=max_seconds)
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            return tool_error(str(exc))
        result["chosen"] = picked["label"]
        result["note"] = "المصدر عنده اختيار واحد للفيديو، فنزّلته على طول."
        record_download(target, link, result)
        return json.dumps(result, ensure_ascii=False)
    _remember_menu(target, link, menu)
    # Leave the menu where the reply path can turn it into a poll. A failure here costs the poll,
    # never the download: the menu is also in the answer.
    try:
        set_pending(get_session_env("HERMES_SESSION_KEY", "") or
                    get_session_env("HERMES_SESSION_CHAT_ID", ""), menu)
    except Exception:
        logger.warning("downloads: the menu could not be left for the poll", exc_info=True)
    return json.dumps({
        "success": True, "needs_choice": True, "url": link,
        "title": info.get("title") or "", "duration_seconds": info.get("duration"),
        "menu": menu,
        "ask": "قول له الأرقام دي وخلّيه يختار، وبعدها نادِ الأداة تاني بنفس الرابط و choice.",
    }, ensure_ascii=False)


registry.register(
    name="media_download",
    toolset="media_download",
    schema=MEDIA_DOWNLOAD_SCHEMA,
    handler=lambda args, **kw: media_download_tool(
        url=args.get("url", ""), request=args.get("request", ""),
        choice=args.get("choice"), best=bool(args.get("best", False)),
        quality=args.get("quality"), audio_only=bool(args.get("audio_only", False)),
        output_dir=args.get("output_dir", ""), cookies_file=args.get("cookies_file", ""),
        max_seconds=int(args.get("max_seconds") or 900),
        history=bool(args.get("history", False))),
    check_fn=check_media_download_requirements,
    emoji="⬇️",
    execution_timeout=1800.0,
    max_result_size_chars=4000,
)


def poll_options(menu: list[dict[str, Any]]) -> list[str]:
    """The menu as poll answers: one line each, inside Telegram's own limits.

    Telegram allows 2-10 answers and 100 characters each, so a very long list is trimmed here
    rather than rejected by the API. The number stays in front of the label: the answer comes
    back as text, and the number is what maps it to the option.
    """
    options = []
    for item in menu[:10]:
        label = f"{item['n']}. {item['label']} — {item.get('size_text', '')}".strip(" —")
        options.append(label[:100])
    return options
