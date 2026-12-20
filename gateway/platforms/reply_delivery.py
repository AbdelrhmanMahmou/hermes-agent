"""How one reply reaches the person: voice, text, or a single copyable item beside the voice.

The reply path used to send the text body and attach the audio after it, so a voice note came
back as the same answer twice. This module holds the decision and the small bookkeeping the
decision needs - the last few turns and their form - so the adapter itself stays a transport.
"""

import re
from typing import Optional

_COPYABLE = re.compile(r"(https?://|www\.|\b\d{4,}\b)")
TURNS_KEPT = 6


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
