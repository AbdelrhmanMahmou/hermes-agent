"""How one reply reaches the person: voice, text, or a single copyable item beside the voice.

The reply path used to send the text body and attach the audio after it, so a voice note came
back as the same answer twice. This module holds the decision and the small bookkeeping the
decision needs - the last few turns and their form - so the adapter itself stays a transport.
"""

import logging
import re
from typing import Optional

_COPYABLE = re.compile(r"(https?://|www\.|\b\d{4,}\b)")
TURNS_KEPT = 6

logger = logging.getLogger(__name__)


def text_needs_its_own_message(text_content: str) -> bool:
    """Whether a voice reply still needs a text message of its own.

    Only for what cannot be spoken: a link, a code, a number to copy. The rule is one delivery
    per reply - a voice note answered with a voice note, not with the same words twice.
    """
    return bool(_COPYABLE.search(text_content or ""))


def should_send_text_alongside_voice(*, tts_played: bool, text_content: str,
                                     caption_delivered: bool, voice_only: bool) -> bool:
    """The single decision: does this reply also go out as text?"""
    if voice_only or not text_content:
        return False
    if not tts_played:
        return True  # no audio went out: the text is the reply
    if caption_delivered:
        return False
    return text_needs_its_own_message(text_content)


def turns_for(store: Optional[dict], chat_id: str) -> list[dict]:
    """The last few turns of this chat as the register decision sees them (form + words)."""
    if store is None:
        return []
    return store.setdefault(chat_id, [])


def record_turn(store: Optional[dict], chat_id: str, *, role: str, form: str, text: str) -> None:
    """One turn in the register history, trimmed to the window the decision reads."""
    turns = turns_for(store, chat_id)
    turns.append({"role": role, "form": form, "text": text or ""})
    del turns[:-TURNS_KEPT]


async def reply_register_for(adapter, event, busy: Optional[str] = None) -> str:
    """Voice or text for this reply, decided by the model over the whole turn.

    The decision gets the last few turns with their form, what he just sent and in what form, and
    what the assistant is in the middle of; a failed call mirrors how he wrote last. Every durable
    read is scoped to the speaker: a refusal narrows the context and never widens it.
    """
    from gateway.platforms.reply_context import assemble as assemble_reply_context
    from gateway.platforms.reply_context import memory_root as reply_memory_root
    from gateway.platforms.voice_intent import decide_reply_register
    from gateway.platforms.event import MessageType
    from gateway.user_scope import BLOCKED

    chat_id = event.source.chat_id
    form = "voice" if getattr(event, "message_type", None) == MessageType.VOICE else "text"
    text = getattr(event, "text", "") or ""
    scope, sharing_store, viewer_is_owner, audit, viewer = adapter._reply_scope(event.source)
    memory_dir = scope.probe("memory")
    if memory_dir is None and scope.identity.role != BLOCKED:
        # No memory space of their own: a note the owner shared with them, or with this group, must
        # still reach them. The search runs over the installation's notes and the sharing rules
        # decide note by note; a blocked sender gets nothing at all.
        memory_dir = reply_memory_root()
    project_dir = scope.probe("project") if adapter._project_record_root() else None
    group_id = getattr(event.source, "chat_id", None) if getattr(
        event.source, "chat_type", "dm") in {"group", "channel", "thread"} else None
    turns = adapter._reply_turns(chat_id)
    context = assemble_reply_context(
        query=text, turns=turns, busy=busy, memory=memory_dir, project=project_dir or None,
        sharing=sharing_store, viewer_id=viewer, viewer_is_owner=viewer_is_owner, audit=audit,
        group_id=str(group_id) if group_id else None)
    register, _why = await decide_reply_register(
        turns=turns, current_text=text, message_type=form, busy=busy, context=context)
    adapter._record_reply_turn(chat_id, role="user", form=form, text=text)
    return register


def project_record_root():
    """The checkout whose comments/ folder documents this project, when there is one."""
    from pathlib import Path

    candidate = Path(__file__).resolve().parents[2]
    return candidate if (candidate / "comments").is_dir() else None


def reply_scope_for(source):
    """``(the speaker's space, the sharing store, whether they own it, the audit, the viewer)``.

    The owner's handles come from the configuration (``HERMES_OWNER_ID`` and the home channel), so
    the owner keeps his own space even on an install that never set the env var. Grants always live
    in the OWNER's space: a guest's read is judged by his grants, never by the guest's empty store.
    """
    from gateway.guest_tier import identity_for_source, owner_space
    from gateway.people import FILE_NAME as PEOPLE_FILE, PeopleRegistry, canonical_viewer
    from gateway.share_audit import FILE_NAME, ShareAudit
    from gateway.sharing import SharingStore
    from gateway.user_scope import UserScope

    try:
        from gateway.run import _load_gateway_config, _platform_config_key
        config = _load_gateway_config()
        platform_key = _platform_config_key(source.platform)
    except Exception:  # a turn outside the gateway (a test, a CLI): no config, no home channel
        logger.debug("reply delivery: no gateway config for the scope", exc_info=True)
        config, platform_key = {}, str(getattr(source, "platform", "") or "")
    identity = identity_for_source(source, config, platform_key)
    scope = UserScope(identity)
    owner = owner_space(config, platform_key)
    store_root = owner.root if owner is not None else scope.root
    registry = PeopleRegistry(store_root / PEOPLE_FILE)
    # One person, one identity: a grant names the person, so the same person writing from another
    # platform is judged by the same grants.
    viewer = canonical_viewer(identity.platform, identity.user_id, registry)
    return (scope, SharingStore(store_root), identity.role == "owner",
            ShareAudit(store_root / FILE_NAME), viewer)


async def play_tts_file(adapter, event, text_content: str, tts_path: str, first: bool,
                        metadata: dict, record_delivery) -> bool:
    """Play one synthesized file. True when the reply text rode along as a Telegram caption.

    The words were spoken, so only a link, path or code rides along as text.
    """
    from gateway.platforms.voice_intent import copyable_part

    caption = None
    if first and str(getattr(adapter.platform, 'value', adapter.platform)) == 'telegram':
        copyable = copyable_part(text_content)
        if copyable and len(copyable) <= 1024:
            caption = copyable
    tts_result = await adapter.play_tts(
        chat_id=event.source.chat_id, audio_path=tts_path, caption=caption, metadata=metadata)
    record_delivery(tts_result)
    return bool(caption and getattr(tts_result, "success", False))


async def deliver_menu_poll(adapter, event, session_key: str, metadata: dict) -> bool:
    """Ask a tool's menu as a poll, and feed the tap back into the turn as a typed number.

    True when the poll was sent, so the caller can skip printing the same list as text.
    """
    from gateway.pending_menu import take_pending
    from gateway.platforms.event import MessageEvent, MessageType

    menu = take_pending(session_key)
    if not menu or not hasattr(adapter, "send_download_poll"):
        return False

    async def _on_menu_choice(number, label, _source=event.source):
        await adapter.handle_message(MessageEvent(
            text=str(number), message_type=MessageType.TEXT, source=_source))
        return ""

    result = await adapter.send_download_poll(
        event.source.chat_id, menu, session_key, _on_menu_choice, metadata)
    return bool(getattr(result, "success", False))


async def wants_auto_tts(adapter, event, session_key: str, interrupt_event, text_content: str,
                         media_files: list) -> bool:
    """Auto-TTS on a voice-first turn, gated by /voice or voice.auto_tts.

    Skipped when streaming TTS already delivered audio this turn, or the reply itself carries
    audio (an image or a file still speaks).
    """
    import os

    from gateway.platforms.base import _AUDIO_EXTS

    generation = getattr(interrupt_event, "_hermes_run_generation", None)
    # The cheap gate first: asking the model for a register on a chat where auto-TTS is off buys
    # nothing and puts a model call inside the delivery path of every reply.
    if not adapter._should_auto_tts_for_chat(event.source.chat_id):
        return False
    register = await adapter._reply_register(event)
    return bool(
        register == "voice"
        and text_content and not any(os.path.splitext(p)[1].lower() in _AUDIO_EXTS
                                     for p, _ in media_files)
        and not event.voice_reply_consumed
        and not adapter._streaming_tts_turn_completed(session_key, generation, event=event))
