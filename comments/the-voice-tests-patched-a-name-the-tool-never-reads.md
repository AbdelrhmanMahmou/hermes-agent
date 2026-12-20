# The voice tests patched a name the tool never reads

- commit: (this commit)
- date: 2026-12-20

`tests/tools/test_voice_tool.py` had seven failures on this branch, and they predate this work
(verified by stashing the change and re-running). The cause was in the tests, not the tool:

    from tools.tts_tool import _load_tts_config, ...        # tools/voice_tool.py:31

`voice_tool` binds the function into its own module namespace at import, so
`monkeypatch.setattr("tools.tts_tool._load_tts_config", ...)` rebinds an attribute that nothing under
test reads. The tool kept reading the machine's real config, and the assertions compared against it:
`assert result["engine"] == "masry"` got the live `"edge"`.

Fourteen patches now target `tool._load_tts_config`, the name the tool actually calls. Seven failures
drop to four, thirteen pass.

The four that remain are not this: they reach `speech.platform.bing.com` for real and the test fence
refuses the connection (`ClientConnectorDNSError: ... 'speech.platform.bing.com' is off this machine;
serve it from a fixture ... or mark the test live`). Those need a stubbed TTS transport or a live
marker; on this box they cannot pass either way.
