# architecture: the cases the router has to handle

- commit: `5309bb16`
- date: 2026-12-20

Both of these came from running it, not from reading it. A new-project message routed to a skill and lost the one instruction that matters first: scaffold, so the hooks and configs exist before the code does.

And the router calls a close call `ambiguous`, not `unmatched`. Refusing those threw away the brief over a tie between two skills that were both plausible. The note names the closest and says it was a tie, which is more useful than silence.
