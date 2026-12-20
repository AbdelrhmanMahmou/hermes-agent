# The media delivery moves out of base.py

- commit: (this commit)
- date: 2026-12-20

`gateway/platforms/base.py` was 37 lines over its cap (4608 > 4571). `_deliver_media_attachments`
was 54 lines with two nested helpers, and it is one subject: which files a turn sends, and through
which send method. It is `gateway/platforms/media_delivery.py` now, taking the adapter as its first
argument so it reads the same on every platform, and the base class keeps a thin method that calls
it, so its one caller did not move.

Two things the mechanical attempt got wrong before, and this one does on purpose:

- `self` became `adapter` on every line rather than being reindented, which is what broke the first
  attempt (8 F821s);
- the names base.py owns - `_IMAGE_EXTS`, `_VIDEO_EXTS`, `SendResult`, `should_send_media_as_audio` -
  come back through one lazy import inside the function, because base.py imports this module and the
  cycle is real. It carries the waiver for that, with the reason.

Moving the code exposed a BLE001 that base.py's own line-cap finding had been masking (the health
check reports one finding per file): the per-file send loop's `except Exception` logged the message
without the traceback. Both log calls carry `exc_info=True` now.

`base.py`: 4608 -> 4566 lines against a cap of 4571. 15 tests pass in
`tests/gateway/test_send_voice_dispatch_signatures.py` and `tests/gateway/test_telegram_media_flood.py`.
