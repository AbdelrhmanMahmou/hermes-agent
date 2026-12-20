# video: a drawing vocabulary, so elements are drawn rather than placed

- commit: `f9629e848f2bb052267933af2ef542ca31a6487e`
- date: 2026-12-20

A card that grows and text that fades is still a slide. What was missing is the vocabulary
the good videos are made of, and it is all arithmetic on the frame index:

- `stroke` extends along its own polyline, point by point, with round caps;
- `arrow` grows a shaft to its target and lands the head last;
- `rule` sweeps an underline on from either end;
- `bars` grows a chart from the baseline, one bar after another;
- `ring` closes an arc; `tick` draws a check in two strokes;
- `frame` traces a device outline: top, right, bottom, left;
- `counter` counts a number up to the value the caller gave - never a value we computed.

Scenes carry `elements`, each with its own centre, size and window inside the scene, so
choreography is per element rather than per card. The tool exposes the same vocabulary, so
an assistant can build one without touching the engine.

Easing moved to `motion.py` so a scene can be reasoned about as numbers: what moves, when
it starts, how long it takes, what curve it rides.

Tests: 124 passed across the drawing, frames, pipeline, tool and tool-search suites;
10 of them new and each one asserting a shape is *partly* drawn at a partial progress.
ruff clean.
