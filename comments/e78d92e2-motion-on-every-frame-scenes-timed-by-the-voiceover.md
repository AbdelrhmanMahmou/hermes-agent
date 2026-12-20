# video: motion on every frame, scenes timed by the voiceover

- commit: `e78d92e293ae5da19e86cf48149119dd3afc59b6`
- date: 2026-12-20

A video where the only thing that changes is the words reads as static, however many
cards it has. Every frame is now a function of its index:

- the card opens from a slightly tighter box over its first third of a second;
- the lines arrive one after another, each easing up 30 px as it fades in;
- the rule draws on from the right, or a bar wipes down the card edge, per layout;
- the whole block slides in from the right and, on a scene change, slides out left;
- it keeps drifting while it holds, so no two frames a second apart are identical.

Scene lengths come from the recording, not from an even split: `sync.segment_seconds`
snaps every boundary to a measured onset, so a card turns over on a breath instead of
mid-word. `pipeline.voiceover_seconds` measures it; the tool uses it when a scene list
carries no durations.

Three layouts differ in composition, not just geometry: box position, corner radius and
the accent device all move with the scene index.

Tests: 53 passed across the video, pipeline and tool suites (motion, onset snapping,
minimum card length, layouts differing between consecutive cards). ruff clean.

Still missing against the Code2z standard, and next: drawn strokes, icons and arrows,
numbers counting up, and per-element (not per-card) choreography.
