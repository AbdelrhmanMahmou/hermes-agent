# A voice per scenario: narration is not a reply

- commit: (this commit)
- date: 2026-12-20

He would want the voice that reads a video to be able to differ from the voice that answers in
chat, without one overwriting the other.

`voice set` now takes a `scope`: `default` (the engine-wide voice), `narration`, or `chat`.
The scenario values live under `tts.scenarios.<name>.voice`, and `voice_for(scenario)` reads
them. A scenario with no voice of its own returns nothing rather than falling back to a guess:
the caller uses the engine default, which is what he set globally.
