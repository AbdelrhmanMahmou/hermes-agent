# The voice tool finds the engine even when it is not on PATH

- commit: (this commit)
- date: 2026-12-20

`edge-tts --list-voices` works on this machine, but the tool reported zero voices installed:
the binary lives beside the interpreter and a process started with the venv's python directly
does not have that directory on PATH.

It now tries PATH, then the interpreter's own bin directory, then `python -m edge_tts`.
Measured after the fix: 309 voices installed, including the Egyptian pair.
