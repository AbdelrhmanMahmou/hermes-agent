# gateway: the reading rides the turn

- commit: `1bc42ce700012f567a1a0c1e82b1818bdfd3579e`
- date: 2026-12-20

Wired where a turn is assembled, after the transcript loads and before the model is asked anything.
A question ends the turn with no model spent; a note is staged as a sidecar on the current user
message, so the stored transcript keeps his own words and the prompt cache keeps its prefix. Every
failure path returns None and the turn runs as it would have.
