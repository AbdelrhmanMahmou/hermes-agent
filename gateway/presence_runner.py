"""The loop that lets the check-in actually happen: one voice note, never a stack.

Every pass looks at the identities that turned the check-in on, asks ``presence_checkin.due``
whether now is the moment, and sends a single voice note in the voice that identity chose. The
send is the ordinary adapter voice delivery, so a failure is reported, never swallowed.
"""

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from gateway.presence_checkin import (PresenceIndex, PresenceStore, due_with_judgement,
                                      mark_sent)

logger = logging.getLogger(__name__)

CHECK_SECONDS = 300  # how often the loop looks; the gap itself is what decides


async def cheap_judge(situation: dict) -> bool:
    """The one case a rule cannot settle, asked of the cheapest model that can answer it.

    Routing is by task name, so the auxiliary model configured for ``presence_check`` is what runs
    here - the small tier - and the expensive model is never spent on a yes/no about a silence.
    """
    from agent.auxiliary_client import async_call_llm
    import json

    prompt = (
        "A person is usually reachable around this hour and has gone quiet. Should the assistant "
        "reach out with a short warm voice note now, or stay silent?\n"
        f"Situation: {json.dumps(situation, ensure_ascii=False)}\n"
        'Answer with JSON only: {"reach_out": true or false}')
    try:
        response = await async_call_llm(task="presence_check", temperature=0.0, max_tokens=20,
                                        messages=[{"role": "user", "content": prompt}])
    except Exception:  # a judge that cannot run settles nothing: silence, never a guess
        logger.warning("presence: the cheap judge could not run", exc_info=True)
        return False
    content = getattr(response, "content", None) or getattr(response, "text", "") or ""
    text = str(content).strip().lower()
    return '"reach_out": true' in text or text in {"true", "yes"}


def _talked_today(store: PresenceStore, now: datetime) -> bool:
    state = store.load()
    if not state.last_message_at:
        return False
    return state.last_message_at[:10] == now.date().isoformat()


def _speak_locally(line: str) -> Optional[tuple[str, str]]:
    """A local voice for the check-in when the primary engine refuses; None when none can speak."""
    import tempfile

    from tools.voice_tool import audio_is_audible, piper_voices, speak_with_piper

    voices = piper_voices()
    if not voices:
        return None
    name, model = next(iter(voices.items()))
    target = Path(tempfile.mkdtemp(prefix="presence-")) / f"{name}.wav"
    try:
        speak_with_piper(Path(model), line, target, speed=1.0)
    except Exception:  # no local voice could say it: the caller reports no audio
        logger.warning("presence: the local voice could not speak the line", exc_info=True)
        return None
    return (str(target), "piper") if audio_is_audible(target) else None


async def speak_checkin(adapter, chat_id: str, line: str) -> tuple[bool, Optional[str], Optional[str]]:
    """Synthesize the line in the identity's own voice and send it as a voice note alone."""
    from tools.tts_tool import text_to_speech_tool
    import json

    try:
        spoken = json.loads(text_to_speech_tool(text=line))
    except Exception as exc:  # a synthesis that raised is a check-in that did not happen
        logger.warning("presence: synthesis raised (%s)", exc, exc_info=True)
        return False, None, str(exc)
    if not spoken.get("success") or not spoken.get("file_path"):
        failure = str(spoken.get("error") or "no audio was produced")
        # The engine refusing is not a reason to skip him: fall back locally, and say so in the log.
        local = await asyncio.to_thread(_speak_locally, line)
        if local is None:
            return False, None, failure
        path, _engine = local
        result = await adapter.play_tts(chat_id=chat_id, audio_path=path, caption=None)
        ok = bool(getattr(result, "success", False))
        if ok:
            logger.info("presence check-in used the local voice after %s", failure)
        return ok, path, None if ok else "the platform refused the voice note"
    result = await adapter.play_tts(chat_id=chat_id, audio_path=spoken["file_path"], caption=None)
    return bool(getattr(result, "success", False)), spoken.get("file_path"), None


async def run_once(base: Path, adapter_for: Callable[[str], Any], now: Optional[datetime] = None,
                   rng=None, ask_model=None) -> list[dict[str, Any]]:
    """One pass over the enabled identities; returns what was sent, for the log and for tests."""
    moment = now or datetime.now()
    index = PresenceIndex(base)
    sent: list[dict[str, Any]] = []
    for key, entry in index.entries().items():
        store = PresenceStore(Path(base) / key)
        state = store.load()
        if not state.enabled:
            index.remove(key)
            continue
        line = await due_with_judgement(
            state, moment, talked_today=_talked_today(store, moment), rng=rng,
            ask_model=ask_model if ask_model is not None else cheap_judge)
        if not line:
            continue
        adapter = adapter_for(entry.get("platform") or state.platform)
        if adapter is None:
            continue
        ok, path, error = await speak_checkin(adapter, entry.get("chat_id") or state.chat_id, line)
        if ok:
            store.save(mark_sent(state, moment))
            sent.append({"identity": key, "line": line, "file": path})
        else:
            logger.warning("presence check-in failed for %s: %s", key, error)
            sent.append({"identity": key, "line": line, "error": error})
    return sent


async def presence_loop(base: Path, adapter_for: Callable[[str], Any],
                        seconds: int = CHECK_SECONDS) -> None:
    """Run forever, one pass per ``seconds``; the check-in itself is never on a fixed cadence."""
    while True:
        try:
            await run_once(base, adapter_for)
        except Exception as exc:  # the loop outlives a bad pass
            logger.warning("presence pass failed: %s", exc, exc_info=True)
        await asyncio.sleep(seconds)


def start_presence_loop(base: Path, adapter_for: Callable[[str], Any],
                        seconds: int = CHECK_SECONDS) -> "asyncio.Task[None]":
    return asyncio.create_task(presence_loop(base, adapter_for, seconds))


def note_message(base: Path, key: str, platform: str, chat_id: str, now: Optional[datetime] = None) -> None:
    """Record that this identity spoke, so the gap restarts and any nudge is forgotten."""
    store = PresenceStore(Path(base) / key)
    store.note_message(now or datetime.now())
    state = store.load()
    state.platform, state.chat_id = platform, chat_id
    store.save(state)
    if state.enabled:
        PresenceIndex(base).add(key, platform, chat_id)
