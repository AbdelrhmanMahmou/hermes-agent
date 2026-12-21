# An in-place pass may absorb the user turn it replaced

- commit: (this commit)
- date: 2026-12-21

His decision, taken in this commit: once a summary fully carries a user turn, the pass may absorb
that turn instead of leaving it on the wire verbatim. Until now `_find_one_exchange` started at the
assistant row and the walk skipped every user turn ("alternation safety, verbatim user text"), so a
user turn whose exchange had been summarized still reached the model in full.

`_absorbed_user_turn_start` extends the exchange back over the user turn the assistant answered, and
stops where the splice would break alternation: a plain assistant row in front is the protected
head, and absorbing past it would put two assistant rows side by side. A summary marker in front is
fine because a superseding pass drops it. The marker now reports
`COMPRESSED_SUMMARY_HAS_USER_TURN_KEY: True` when it absorbed a real user turn, which is the
provenance the batch compressor already reads for the same question.

Two tests encoded the old rule and are updated to the new one, not deleted: the exchange test now
proves that a user text is either still in the transcript or inside what the summarizer was handed
(never dropped), that the protected head and tail keep theirs verbatim, and that a marker which
absorbed a user turn says so; the display-projection test drops its "a supersede merge happened"
premise - absorption removes the adjacency the merge existed for - and keeps the invariant it was
written for: no view paints an input twice, no view invents one, and the head and tail are intact.

**The journey test is still red, and this is not the pass that runs there.** Measured again on this
branch: the preflight pass in that fixture compresses 9 messages into 9 (13508 -> 12189 tokens),
i.e. the region it summarizes is a single assistant row while `PRESSURE_1` sits inside
`protect_last_n`'s two protected exchanges. That is tail protection, not the in-place rule, so this
decision cannot reach it. Making it green needs the overflow to land past the protected tail, which
is the fixture question already recorded in `the-overflow-has-to-land-past-the-protected-tail.md`.
