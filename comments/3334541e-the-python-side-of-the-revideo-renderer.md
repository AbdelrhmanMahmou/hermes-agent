# video: the Python side of the Revideo renderer

- commit: `3334541e68b9e7bcf0ba064c5dbea74424c7776b`
- date: 2026-12-20

spec in, mp4 out:  writes src/spec.json, runs the renderer, and
returns the file it wrote (relative to the project's output/, which is what the renderer
resolves).  is false unless node and an installed project are both there, so the
caller is told rather than waiting for a render that cannot start.

is the translation from our own spec: scenes, text, elements, audio.
Nothing is invented on the way across.

The scene template now reads that spec and embeds the voiceover, and the scene timing was
corrected: the animation yields 1.4 s per scene (0.4 + 0.5 + 0.5), and subtracting anything
else made every scene short.

Verified: a real 1080x1920 render through this path, h264 + aac, Arabic shaped by Chromium.
Open: the total still comes out 20.8 s for a 26 s script - the per-scene remainder is not
landing where it should - and the composition is still one card per scene.
