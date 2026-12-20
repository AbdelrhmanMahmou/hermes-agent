"""Delivering a turn's media files: images batched, the rest one by one.

Split out of ``gateway/platforms/base.py``, which was over its line cap. The function takes the
adapter it sends through, so it reads the same on every platform and the base class keeps a thin
method that calls it.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable

from gateway.platforms.event import MessageEvent

logger = logging.getLogger(__name__)


async def deliver_media_attachments(
    adapter, event: MessageEvent, media_files: list, local_files: list, *,
    force_document_attachments: bool, human_delay: float, metadata: dict[str, Any],
    record_delivery: Callable) -> None:
    """Deliver MEDIA-tag files and detected local files by type: images batched via
    ``send_multiple_images`` unless ``[[as_document]]``; otherwise audio → send_voice (MEDIA
    tags only, never bare local files), video → send_video, else send_document. Every failure is
    reported. Each send feeds ``record_delivery`` so media-only turns report SUCCESS."""
    from urllib.parse import quote as _quote
    # base.py imports this module, so the names it owns come back this way: the cycle is real,
    # and this is the one edge that has to be late.
    from gateway.platforms.base import (  # health: allow PLC0415 -- base imports this module
        _IMAGE_EXTS, _VIDEO_EXTS, SendResult, should_send_media_as_audio,
    )

    def _as_image(path: str) -> bool:
        return Path(path).suffix.lower() in _IMAGE_EXTS and not force_document_attachments
    _image_paths = [p for p, is_voice in media_files if not is_voice and _as_image(p)]
    _image_paths += [p for p in local_files if _as_image(p)]
    if _image_paths:
        await adapter._send_image_batch(
            event, [(f"file://{_quote(p)}", "") for p in _image_paths], metadata, human_delay,
            record_delivery)
    chat_id = event.source.chat_id

    async def _send_one(path: str, *, is_voice: bool, media_tag: bool) -> SendResult:
        """MEDIA tags may route to send_voice (bare files never); an adapter's own failure notice is not repeated."""
        ext = Path(path).suffix.lower()
        if media_tag and should_send_media_as_audio(adapter.platform, ext, is_voice=is_voice):
            result = await adapter.send_voice(chat_id=chat_id, audio_path=path, metadata=metadata, is_voice=is_voice)
        elif ext in _VIDEO_EXTS:
            if media_tag:
                logger.info("[%s] Sending video attachment (%s) to %s", adapter.name, ext, chat_id)
            result = await adapter.send_video(chat_id=chat_id, video_path=path, metadata=metadata)
        else:
            result = await adapter.send_document(chat_id=chat_id, file_path=path, metadata=metadata)
        if not result.success:
            logger.warning("[%s] Failed to send %s (%s): %s", adapter.name,
                           "media" if media_tag else "local file", ext, result.error)
            if not (isinstance(result.raw_response, dict) and result.raw_response.get("failure_notice_sent")):
                await adapter._notify_media_delivery_failure(chat_id, path, is_voice=is_voice, metadata=metadata)
        return result
    queue = [(p, v, True) for p, v in media_files if v or not _as_image(p)]
    if queue:
        logger.info("[%s] Delivering %d non-image MEDIA attachment(s)", adapter.name, len(queue))
    queue += [(p, False, False) for p in local_files if not _as_image(p)]
    for path, is_voice, media_tag in queue:
        if human_delay > 0:
            await asyncio.sleep(human_delay)
        try:
            record_delivery(await _send_one(path, is_voice=is_voice, media_tag=media_tag))
        except Exception as err:
            record_delivery(SendResult(success=False, error=str(err)))
            if media_tag:
                logger.warning("[%s] Error sending media: %s", adapter.name, err, exc_info=True)
            else:
                logger.error("[%s] Error sending local file %s: %s", adapter.name, path, err,
                             exc_info=True)
