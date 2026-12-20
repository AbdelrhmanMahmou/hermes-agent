# video: the scene library, driven by the spec

- commit: `4e5b5e4863a948c2c30ff716cddc2b18b016f644`
- date: 2026-12-20

One template now builds every scene from spec.json, so a new video is a new spec rather than
new code: labelled bar chart, counting number, icon-and-label rows, a device mockup with a UI
inside it, a rule that draws on, and an arrow that draws to its target. Every element animates
in its own window inside the scene's single all(), which also waits out the scene, so the
length stays exact.

Measured on the real render: 780 frames at 30 fps = 26.000 s, audio 26.000 s, six scenes,
elements in every scene.
