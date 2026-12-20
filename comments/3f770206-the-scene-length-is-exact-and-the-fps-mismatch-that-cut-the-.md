# video: the scene length is exact, and the fps mismatch that cut the narration

- commit: `3f77020619baea49022e257ab3f4e5be3d561e7d`
- date: 2026-12-20

Two measured bugs, both found by reading the file back rather than reasoning about the sum.

1. Every scene came out short. Subtracting an assumed animation length from the scene's
   duration is guessing: the animations are not that long. The scene now yields one all()
   that also waits out the scene, and all() runs until the longest thread finishes, so the
   scene lasts exactly its spec seconds whatever the animations do.

2. The render was 20.83 s for a 26.06 s script. The video stream was 625 frames: the frame
   generator used the spec's 24 fps while the encoder wrote 30, so the picture played fast and
   the audio was cut to fit. At 30 fps both agree and the file is 780 frames / 26.000 s with
   26.000 s of audio.

Measured before and after with ffprobe, per stream, not from the file's format duration.
