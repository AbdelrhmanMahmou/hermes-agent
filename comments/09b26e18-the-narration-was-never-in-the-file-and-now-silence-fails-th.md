# video: the narration was never in the file, and now silence fails the render

- commit: `09b26e18969c0a6798cc13beee661c98584c02a9`
- date: 2026-12-20

Every render shipped so far was silent. The audio stream existed, matched the duration, and
was digitally empty: mean_volume -91.0 dB. It passed every check I had, which is exactly the
kind of check that is worse than none.

Cause: the mux had no -map, so ffmpeg took the first audio stream - the renderer's own silent
track - and dropped the narration. Fixed with -map 0:v:0 -map 1:a:0.

Gate: the finished file is now measured with ffmpeg volumedetect and a mean below -50 dB fails
the render. The Pillow pipeline reports the same measurement as audio_audible and audio_mean_db,
and a measurement that cannot run counts as a failure, not a pass.

Measured after the fix: mean_volume -20.8 dB, max_volume -4.6 dB on the muxed mp4.

Two tests: a silent mux is refused by name, and a real narration survives the mux with levels.
