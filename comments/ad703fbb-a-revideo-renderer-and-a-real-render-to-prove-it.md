# video: a Revideo renderer, and a real render to prove it

- commit: `ad703fbb812a09ed1e4547bb776593741aa52f50`
- date: 2026-12-20

The Pillow renderer's ceiling is what the rejected videos hit. This adds the replacement
behind the same package: a TypeScript scene rendered by Revideo (MIT) in a headless Chromium
and encoded by ffmpeg.

Why Revideo: the text. Chromium shapes Arabic, lays out RTL and mixed runs itself, which is
the exact thing the Pillow path had to do by hand. Remotion was rejected on licence (source
available, company licence above three people), Motion Canvas on headless maturity, Editly
and MoviePy because their text path is the same PIL/cairo problem.

Verified by a real render on a 1-core Linux box: 3 s, 30 fps, h264 + aac, Arabic correctly
joined and right-to-left, card scaling in, text lifting, rule growing. About 85 s to render.

Scaffold only: not yet wired to video_produce. Next: a JSON spec -> scene template.
