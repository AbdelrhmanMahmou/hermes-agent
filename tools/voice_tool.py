"""``voice``: list the voices that exist, hear one, set a default, switch for one use.

The voice used to be one string in a config file. That is not something a person can work with:
he cannot hear it, cannot compare, and cannot change it for one video without changing it
everywhere.

Everything here reads the engines that are actually installed. A voice that is not there is
never offered - the worst outcome would be a name that sounds right and produces nothing.

Engine stays swappable: a local model and a cloud one are both just a ``tts.providers`` command,
so nothing in this file needs to know which is running.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

from hermes_cli.config import load_config, save_config
from hermes_constants import get_hermes_home
from tools.registry import registry, tool_error

logger = logging.getLogger(__name__)
from tools.tts_tool import _load_tts_config, _voice_override_path, text_to_speech_tool

VOICE_SCHEMA: dict[str, Any] = {
    "name": "voice",
    "description": (
        "List, audition, set or switch the speaking voice. "
        "`list` shows only voices that really exist on this machine. `audition` speaks one short "
        "line and returns the audio file so he can hear it. `set` changes the default; `use` "
        "speaks one thing in another voice without changing it. `speed` slows or quickens it. "
        "Never name a voice that `list` did not return."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string",
                       "enum": ["list", "search", "audition", "set", "use", "current"]},
            "query": {
                "type": "string",
                "description": "For search: a word like egyptian, مصري, female, or a partial name.",
            },
            "preview": {
                "type": "boolean",
                "description": (
                    "For set: speak a short sample first and do not save yet. The reply carries "
                    "the audio and the pending change; call set again with preview false to keep it."
                ),
            },
            "voice": {"type": "string", "description": "A voice name exactly as `list` returned it."},
            "scope": {
                "type": "string",
                "enum": ["default", "narration", "chat"],
                "description": (
                    "Which use this default is for. 'narration' is what videos are read in, "
                    "'chat' is what replies sound like, 'default' covers everything else."
                ),
            },
            "text": {"type": "string", "description": "For audition/use: the line to speak."},
            "speed": {"type": "number", "description": "0.5 to 2.0. 1.0 is normal."},
        },
        "required": ["action"],
    },
}

_EDGE_ARABIC = ("ar-EG-ShakirNeural", "ar-EG-SalmaNeural", "ar-SA-HamedNeural", "ar-SA-ZariyahNeural")
# The fallback: piper runs offline, needs no key, and the engine itself is MIT. The voice
# MODEL's training-data licence is a separate question and is reported, not assumed.
PIPER_LICENCE = ("المحرّك piper رخصته MIT. ملف الصوت نفسه (ar_JO-kareem) مصدر بياناته في "
                 "MODEL_CARD بيقول «See URL» من غير رخصة صريحة — ده قرارك للاستخدام التجاري.")


def piper_voices() -> dict[str, str]:
    """The local piper voices on this machine: name -> the .onnx file.

    The folder is the profile's own ``voices`` directory, so an install that moves its home keeps
    its voices; ``HERMES_PIPER_VOICES`` only overrides it for a test or a second voice set.
    """
    root = Path(os.environ.get("HERMES_PIPER_VOICES") or (get_hermes_home() / "voices"))  # health: allow HX002 -- a test/second-set override, not a behavioural setting; the real location comes from get_hermes_home()
    if not root.is_dir():
        return {}
    return {path.stem: str(path) for path in sorted(root.glob("*.onnx"))}


def speak_with_piper(model: Path, text: str, out_path: Path, *, speed: float = 1.0) -> Path:
    """Speak offline with piper. Raises rather than returning a file that is not there."""

    binary = shutil.which("piper") or str(Path(sys.executable).with_name("piper"))
    if not Path(binary).is_file() and not shutil.which("piper"):
        raise RuntimeError("piper مش متنصّب")
    length = max(0.5, min(2.0, float(speed or 1.0)))
    done = subprocess.run(
        [binary, "--model", str(model), "--output_file", str(out_path),
         "--length_scale", f"{1.0 / length:.3f}"],
        input=text, capture_output=True, text=True, timeout=180, check=False)
    if done.returncode != 0 or not out_path.is_file():
        tail = (done.stderr or "").strip().splitlines()[-3:]
        raise RuntimeError("piper فشل: " + " | ".join(tail))
    return out_path


def audio_is_audible(path: Path) -> bool:
    """Measured, not assumed: a stream that exists is not audio that plays."""

    done = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, check=False)
    for line in (done.stderr or "").splitlines():
        if "mean_volume:" in line:
            try:
                return float(line.split("mean_volume:")[1].split("dB")[0].strip()) > -50.0
            except (IndexError, ValueError):
                return False
    return False


def _edge_command() -> list[str]:
    """How to reach the Edge engine: on PATH, beside this interpreter, or as a module.

    Running beside the interpreter matters: a venv's bin directory is not on PATH when the
    process was started with the venv's python directly, and the first version then reported
    "no voices installed" on a machine where they were.
    """

    found = shutil.which("edge-tts")
    if found:
        return [found]
    beside = Path(sys.executable).with_name("edge-tts")
    if beside.is_file():
        return [str(beside)]
    return [sys.executable, "-m", "edge_tts"]


def edge_voices(prefix: str = "") -> list[str]:
    """The voices the installed Edge engine actually offers, asked of the engine itself."""
    try:
        done = subprocess.run([*_edge_command(), "--list-voices"], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    if done.returncode != 0:
        return []
    names = []
    for line in (done.stdout or "").splitlines():
        parts = line.split()
        if parts and "Neural" in parts[0]:
            names.append(parts[0])
    return [name for name in names if name.startswith(prefix)] if prefix else names


def command_voices() -> dict[str, str]:
    """The command providers configured as voices: name -> the command that speaks them."""

    providers = (_load_tts_config() or {}).get("providers") or {}
    return {name: str(cfg.get("command", "")) for name, cfg in providers.items()
            if isinstance(cfg, dict) and cfg.get("type") == "command"}


def scenario_voices(config: Optional[dict[str, Any]] = None) -> dict[str, str]:
    """The per-scenario defaults that are set: scenario -> voice."""
    if config is None:
    
        config = _load_tts_config() or {}
    scenarios = (config or {}).get("scenarios") or {}
    return {name: str((value or {}).get("voice") or "") for name, value in scenarios.items()
            if isinstance(value, dict) and (value or {}).get("voice")}


def voice_for(scenario: str) -> Optional[str]:
    """The voice to use for *scenario*, or None when it has no default of its own.

    A scenario without its own voice is not a gap to fill with a guess: the caller falls back
    to the engine's default, which is what he set globally.
    """
    return scenario_voices().get(scenario) or None


_SEARCH_WORDS = {
    "مصري": ("ar-EG", "ar_EG", "egypt"),
    "egyptian": ("ar-EG", "ar_EG", "egypt"),
    "سعودي": ("ar-SA", "ar_SA"),
    "خليجي": ("ar-AE", "ar-SA", "ar-KW", "ar-QA", "ar-BH", "ar-OM"),
    "لبناني": ("ar-LB", "ar-SY"),
    "مغربي": ("ar-MA", "ar-DZ", "ar-TN"),
    "بنت": ("Female", "أنثى"),
    "ست": ("Female",),
    "راجل": ("Male",),
}


def search_voices(query: str) -> dict[str, Any]:
    """Find a voice by what he called it, in the installed set only."""
    text = (query or "").strip().casefold()
    installed = edge_voices()
    patterns = list(_SEARCH_WORDS.get(text, ()))
    if not patterns:
        patterns = [text] if text else []
    matches = [name for name in installed
               if any(pattern.casefold() in name.casefold() for pattern in patterns)]
    local = sorted(piper_voices())
    local_matches = [name for name in local if not text or text in name.casefold()]
    return {"query": query, "installed_matches": matches[:20],
            "local_matches": local_matches, "total_installed": len(installed)}


def _save_voice_choice(chosen: str, voice: str) -> None:
    """Store the choice where it belongs: the speaker's own file, or the install config.

    A voice is personal, so when the runtime told us who is speaking the choice goes into their
    own tts.json (the same file the reader layers over the defaults). Only a turn with no identity
    writes the install-wide config, which is the owner's own single-user setup.
    """

    path = _voice_override_path()
    if path is not None:
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = {}
        if not isinstance(current, dict):
            current = {}
        if chosen == "default":
            current.setdefault("edge", {})["voice"] = voice
        else:
            current.setdefault("scenarios", {}).setdefault(chosen, {})["voice"] = voice
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, ensure_ascii=False, indent=1), encoding="utf-8")
        return

    config = load_config()
    tts = config.setdefault("tts", {})
    if chosen == "default":
        tts.setdefault("edge", {})["voice"] = voice
    else:
        tts.setdefault("scenarios", {}).setdefault(chosen, {})["voice"] = voice
    # merge_existing: a partial config here must not drop every other section
    save_config(config, merge_existing=True)


def voice_tool(action: str, voice: str = "", text: str = "", speed: Optional[float] = None,
               scope: str = "default", query: str = "", preview: bool = False) -> str:
    """List, audition, set or use a voice. Returns JSON; never a voice that is not installed."""
    chosen = (action or "list").strip().lower()
    handler = _ACTIONS.get(chosen)
    if handler is None:
        return tool_error(f"action مش معروف: {chosen}")
    return handler(voice=voice, text=text, speed=speed, scope=scope, query=query, preview=preview)


def _act_current(*, voice: str = "", text: str = "", speed: Optional[float] = None,
                 scope: str = "default", query: str = "", preview: bool = False) -> str:
    """What he has now: engine, default voice, and whether that default still exists."""
    config = _load_tts_config() or {}
    configured = (config.get("edge") or {}).get("voice")
    installed = edge_voices()
    payload: dict[str, Any] = {
        "engine": (config.get("provider") or "edge"),
        "edge_voice": configured,
        "command_voices": sorted(command_voices()),
        "scenarios": scenario_voices(config),
        "local_fallback_voices": sorted(piper_voices()),
    }
    if configured and installed:
        payload["default_installed"] = configured in installed
        if configured not in installed:
            # a default that no longer exists is worse than none: it fails at the moment
            # he needs it, in the middle of a reply
            payload["warning"] = (
                f"الصوت الافتراضي «{configured}» مش متنصّب على الجهاز ده — "
                "هيتحول للبديل المحلي وده هيبان في الرد.")
    return json.dumps(payload, ensure_ascii=False)


def _act_list(*, voice: str = "", text: str = "", speed: Optional[float] = None,
              scope: str = "default", query: str = "", preview: bool = False) -> str:
    """The voices that are really installed, Arabic first."""
    config = _load_tts_config() or {}
    installed = edge_voices()
    arabic = [name for name in installed if name.startswith("ar-")]
    return json.dumps({
        "success": True,
        "engine": config.get("provider") or "edge",
        "arabic_voices": arabic or [name for name in _EDGE_ARABIC if name in installed],
        "total_installed": len(installed),
        "command_voices": sorted(command_voices()),
        "local_fallback_voices": sorted(piper_voices()),
        "scenarios": scenario_voices(config),
        "note": "اللي مش في القائمة مش متنصّب — مش هقترح صوت مش موجود.",
    }, ensure_ascii=False)


def _act_search(*, voice: str = "", text: str = "", speed: Optional[float] = None,
                scope: str = "default", query: str = "", preview: bool = False) -> str:
    """Find an installed voice by how he describes it."""
    if not (query or "").strip():
        return tool_error("محتاج كلمة أدور بيها، زي «مصري» أو «راجل» أو جزء من الاسم.")
    found = search_voices(query)
    if not found["installed_matches"] and not found["local_matches"]:
        return tool_error(f"مفيش صوت متنصّب يطابق «{query}». مش هخترع واحد.")
    return json.dumps({"success": True, **found}, ensure_ascii=False)


def _speak(voice: str, text: str, speed: Optional[float]) -> str:
    """One line in one voice, with the local fallback named when the primary engine refuses."""
    args: dict[str, Any] = {"text": text}
    if speed:
        args["speed"] = float(speed)
    failure = ""
    try:
        spoken = json.loads(text_to_speech_tool(voice_id=voice, **args))
        if spoken.get("success") and spoken.get("file_path") and audio_is_audible(
                Path(spoken["file_path"])):
            return json.dumps({"success": True, "engine": spoken.get("provider") or "edge",
                               "voice": voice, "fallback": False, **{
                                   key: spoken.get(key) for key in ("file_path", "chunk_count")}},
                              ensure_ascii=False)
        failure = str(spoken.get("error") or "الملف اللي رجع مش مسموع")
    except Exception as exc:  # the engine raising is a refusal to speak, not a crash of ours
        logger.warning("voice: the primary engine refused (%s)", exc, exc_info=True)
        failure = str(exc)
    return _speak_locally(text, speed, failure)


def _speak_locally(text: str, speed: Optional[float], failure: str) -> str:
    """The local voice, named in the answer; no silent file is ever reported as a success."""
    local = piper_voices()
    if not local:
        return tool_error(f"الصوت مردّش صوت ({failure})، ومفيش صوت محلي بديل متنصّب. "
                          "مش هرجّع ملف صامت وأقول نجح.")
    name, model = next(iter(local.items()))
    target = Path(tempfile.mkdtemp(prefix="voice-")) / f"{name}.wav"
    try:
        speak_with_piper(Path(model), text, target, speed=float(speed or 1.0))
    except Exception as exc:
        logger.warning("voice: the local fallback failed too (%s)", exc, exc_info=True)
        return tool_error(f"الصوت الأساسي فشل ({failure}) والبديل المحلي فشل كمان: {exc}")
    if not audio_is_audible(target):
        return tool_error("الملف اللي اتولد صامت — مرفوض، مش نجاح.")
    return json.dumps({
        "success": True, "engine": "piper", "voice": name, "fallback": True,
        "file_path": str(target), "primary_failure": failure,
        "licence": PIPER_LICENCE,
        "note": "الصوت الأساسي فشل، فاتكلم الصوت المحلي ده. قلتلك عشان تعرف اللي سمعته.",
    }, ensure_ascii=False)


def _act_speak(*, voice: str = "", text: str = "", speed: Optional[float] = None,
               scope: str = "default", query: str = "", preview: bool = False) -> str:
    """Audition a voice, or say one thing in it without changing the default."""
    if not (text or "").strip():
        return tool_error("محتاج الجملة اللي هتتقال.")
    if not voice:
        return tool_error("محتاج اسم الصوت. نادِ list الأول وشوف المتاح.")
    installed = edge_voices()
    if voice in command_voices():
        # a command provider is chosen by switching the provider, then putting it back
        return json.dumps({
            "success": False, "needs_provider_switch": True, "provider": voice,
            "note": ("الصوت ده command provider. عشان أستخدمه لازم tts.provider يتحول له. "
                     "قولي أعمله default ولا أرجّعه بعدها."),
        }, ensure_ascii=False)
    if voice not in installed:
        near = [name for name in installed if voice.split("-")[0] in name][:5]
        return tool_error(f"الصوت «{voice}» مش متنصّب. المتاح القريب: {'، '.join(near) or 'مفيش'}.")
    return _speak(voice, text, speed)


def _act_set(*, voice: str = "", text: str = "", speed: Optional[float] = None,
             scope: str = "default", query: str = "", preview: bool = False) -> str:
    """Make a voice the default, or the voice for one context, for this speaker."""
    if not voice:
        return tool_error("محتاج اسم الصوت.")
    if voice not in edge_voices() and voice not in command_voices():
        return tool_error(f"الصوت «{voice}» مش متنصّب، فمش هخزنه كافتراضي.")
    if preview:
        return _preview_before_saving(voice, text, speed, scope)
    chosen = (scope or "default").strip().lower()
    try:
        _save_voice_choice(chosen, voice)
    except Exception as exc:  # a config write that failed is not a default that changed
        logger.warning("voice: the choice could not be saved (%s)", exc, exc_info=True)
        return tool_error(f"مقدرتش أحفظ الصوت الافتراضي: {exc}")
    return json.dumps({"success": True, "scope": chosen, "voice": voice,
                       "scenarios": {**scenario_voices(),
                                     **({chosen: voice} if chosen != "default" else {})}},
                      ensure_ascii=False)


def _preview_before_saving(voice: str, text: str, speed: Optional[float], scope: str) -> str:
    """Hear it before it is stored: the save waits for a second call without ``preview``."""
    sample = voice_tool("audition", voice=voice, text=text or "أهلاً، ده الصوت اللي هتسمعه.",
                        speed=speed, scope=scope)
    try:
        spoken = json.loads(sample)
    except (TypeError, ValueError):
        return sample
    if not spoken.get("success"):
        return sample
    return json.dumps({
        "success": True, "saved": False, "pending": {"voice": voice, "scope": scope},
        "preview": spoken,
        "note": "دي معاينة. لو عاجبك قول set من غير preview وأنا أحفظه.",
    }, ensure_ascii=False)


_ACTIONS = {
    "current": _act_current,
    "list": _act_list,
    "search": _act_search,
    "audition": _act_speak,
    "use": _act_speak,
    "set": _act_set,
}


registry.register(
    name="voice",
    toolset="voice",
    schema=VOICE_SCHEMA,
    handler=lambda args, **kw: voice_tool(
        action=args.get("action", "list"), voice=args.get("voice", ""),
        text=args.get("text", ""), speed=args.get("speed"),
        scope=args.get("scope", "default"), query=args.get("query", ""),
        preview=bool(args.get("preview", False))),
    emoji="🗣️",
    max_result_size_chars=3000,
)
