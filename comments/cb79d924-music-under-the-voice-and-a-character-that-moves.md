# video: music under the voice, and a character that moves

- commit: `cb79d924ea096b1363873132824d832ce51a9020`
- date: 2026-12-20

Sound first:  mixes the narration with a bed ducked under it by ffmpeg's sidechain
compressor, loudness-normalises the result, and measures the finished file. The bed is
synthesised here (two sine layers a fifth apart, slow tremolo, fade in and out) so there is no
licence question and nothing was pulled off the internet.

The character: a flat figure built from primitives - head, body, arms, eyes, legs - in the
brand palette. It arrives with an ease, breathes (scale chained, not raced: two threads on one
property abort the scene in Revideo and the figure disappears), blinks on its own beat, and
gestures with one arm toward the scene before settling.

Measured on the shipped file: mean_volume -14.5 dB, max_volume -1.4 dB, 1080x1920, 26.000 s
video, 25.999 s audio. The voice is still Edge ar-EG-ShakirNeural through the command
provider; VoiceTut is a one-line swap when his Mac runs it, and nothing here pretends
otherwise.
