# architecture: the route runs on the turn, not on the model's memory

- commit: `e45d55446d`
- date: 2026-12-20

The framework was vendored, its CLI ran, and nothing made the agent use it. That is the shape of an
optional dependency, and it failed the way optional things do: a model that already believes it
knows how to write a migration never asks the router, and the rule stays on disk.

So the route moved to where a turn is assembled, the same place `awareness/` already reads a message
before the model is asked anything. Deterministic, cached for a fortnight, and silent on every
failure path - a change must never go unstarted because a rule could not be read.

The reading is narrow on purpose. An act on a code surface routes; a question about code does not,
and neither does a chat. The tests are the negative cases, because a router that fires on
"good morning" spends a process spawn and 1.2k tokens of brief on a greeting.
