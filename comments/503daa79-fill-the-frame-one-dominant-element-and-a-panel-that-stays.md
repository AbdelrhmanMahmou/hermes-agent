# video: fill the frame, one dominant element, and a panel that stays

- commit: `503daa795ccb99e2cf1c4877f24a277dff0538bb`
- date: 2026-12-20

The composition was a small cluster floating in the middle of a 1080x1920 canvas, which is
the single biggest reason it did not look like the reference work.

- the panel is full width (94%) and always on screen, so a scene change changes its contents
  instead of cutting to a new box: the text slides in from the right and leaves before the
  next scene arrives, which gives motion continuity across the cut;
- type is sized to be read on a phone at arm's length (104 for the line, 260 for a number);
- each scene has one dominant element at real size - bars at 34% of the frame height, a
  device at 62% of its width - with the rest secondary;
- the bullet dots are gone: each icon row is a rounded chip with a drawn tick, which reads as
  an icon rather than a list marker.

Measured: 1080x1920, 780 frames, 26.000 s video and audio.
