# The Revideo renderer

`tools/video_production` drew every frame with Pillow. That ceiling is what the rejected
videos hit: Arabic shaped by hand, easing hand-rolled, choreography limited to the primitives
someone wrote.

This directory is the replacement. A scene is TypeScript, rendered by Revideo in a headless
Chromium and encoded by ffmpeg. The reason is the text: Chromium shapes Arabic and lays out
RTL and mixed runs correctly with no library of ours in the path.

## Licence

Revideo is MIT. Remotion is not open source (source-available, company licence above three
people), which is why it was not used.

## Running it

```bash
npm install            # once; ~350 MB with the bundled ffmpeg and Chromium
node render.mjs        # writes output/<name>.mp4
```

Verified on a 1-core Linux box: a 3 s 30 fps scene renders in about 85 s.

## Status

Scaffold only, verified by a real render:

- Arabic in Chromium: correct joining and RTL, no reshaper.
- Animated: card scales and fades in, text fades and lifts, rule grows to width.
- Output: h264 + aac, 30 fps.

Not wired to `video_produce` yet. Next: a JSON spec -> scene template, so the Python side
keeps the plain-language request and the asset refusal while Revideo does the drawing.
