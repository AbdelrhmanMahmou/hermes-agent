# video: say when the offset cannot be measured instead of inventing one

- commit: `e548f6c9f3b19e309eeb16505b7c3226d4e139f3`
- date: 2026-12-20

A flat-envelope voiceover (a test tone, a sustained note) has no landmark to correlate
against, so the check was reporting a lag from noise: 0.45 s on a clip that was in sync.
It now reports whether the measurement was possible at all; an unmeasurable offset is a
stated limitation, not a failed render, and it is listed in the notes.

The command-provider test drives a real subprocess: a stand-in TTS command writes a WAV,
text_to_speech_tool returns it, and video_produce uses it as the voiceover. That is the
exact contract a local Egyptian model will satisfy.
