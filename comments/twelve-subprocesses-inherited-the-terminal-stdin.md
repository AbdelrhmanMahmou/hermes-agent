# Twelve subprocesses inherited the terminal's stdin

- commit: (this commit)
- date: 2026-12-20

`tests/tools/test_subprocess_stdin_guard.py` was red on this branch: `scripts/check_subprocess_stdin.py`
found twelve `subprocess.run` calls with no `stdin=`, across the media, voice and video paths.

    ❌ 12 subprocess calls missing stdin=:
      tools/media_download_tool.py:107, 220, 300, 324
      tools/voice_tool.py:113, 145
      tools/video_production/assemble.py:30
      tools/video_production/fonts.py:44
      tools/video_production/revideo_bridge.py:45, 63, 87, 128

A child that inherits the parent's stdin reads the terminal. In the TUI that means a `yt-dlp` or
`ffmpeg` invocation can consume the user's keystrokes, or block until EOF on a prompt nobody sees;
in a detached gateway it inherits whatever the supervisor handed the process. Every one of these is a
non-interactive tool call that wants no input at all, so each gets `stdin=subprocess.DEVNULL`.

After: `✅ All TUI-context subprocess calls have explicit stdin=`; ruff clean on the five files.

Pre-existing and untouched: `tests/tools/test_voice_tool.py` fails 7 tests on this branch with and
without this change (`assert 'edge' == 'masry'`, a voice-engine default), verified by stashing the
change and re-running.
