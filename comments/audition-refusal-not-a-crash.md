# An engine that refuses to speak is a message, not a traceback

- commit: (this commit)
- date: 2026-12-20

`edge_tts` raised `NoAudioReceived` for one Arabic line, and the voice tool let the exception
escape, so the audition failed as a crash instead of an answer. It now catches it and returns
the engine's own reason, and treats a non-JSON reply from the engine as an error rather than
trying to read it as success.

Found by auditioning a real voice, not by a test: one test now covers it.
