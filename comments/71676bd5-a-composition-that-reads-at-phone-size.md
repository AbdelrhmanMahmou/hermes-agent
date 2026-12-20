# video: a composition that reads at phone size

- commit: `71676bd556db204f290dbac7c951cdeec256ae3b`
- date: 2026-12-20

Three passes over the real render, each checked in the frames rather than assumed:

- icon rows did not draw at all: a JSX fragment inside Revideo's Layout renders nothing, so
  each row now has its own Layout;
- the row labels were centred near the frame edge and ran off it, so the text is centred on
  the frame with a width that stops short of its dot;
- the art sat too small and too far from the card: bars, labels, dots and the counter are
  all scaled for a phone, and the bar labels moved below the bars instead of inside them.

Measured on the shipped render: 1080x1920, 780 frames, 26.000 s video and 26.000 s audio.
