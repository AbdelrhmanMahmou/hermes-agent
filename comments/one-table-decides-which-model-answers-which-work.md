# One table decides which model answers which work

- commit: (this commit)
- date: 2026-12-21

Every caller that picks a model for itself is a place the bill can drift up. `agent/model_routing.py`
is the one place instead: a table of task classes, a deterministic first step, and a chooser that
takes the cheapest candidate that can actually do the job.

**The table, as it stands.** Deterministic rows answer without a model at all: `cache_hit` and
`parsed` (a pattern the parser already recognised). Cheap rows - `classify`, `summarize`, `extract`,
`title` - are bounded judgement with no reasoning to speak of. Standard rows - `chat`, `tools` - have
to hold the thread and drive tools but do not need the strongest model. `code` is the one frontier
row: it is where a cheap model costs more than it saves. A class the table does not name takes
`DEFAULT` (standard), so a new caller cannot quietly downgrade itself.

**Two rules the tests pin, one per row plus the edges.** No deterministic row ever returns a model.
No row takes a model below its tier, even when that model is much cheaper. The cheapest capable
model wins by the prompt-token price from the pricing snapshot the rest of the code already reads,
and a candidate with no known price never beats a priced one - which is why `price_of` takes the
provider: several routes only resolve at all when their provider is named (`claude-sonnet-4-5` at
$3/M resolves with `anthropic`, and `gpt-5.6` has no entry without `openai`). No capable candidate
returns a decision with no model and says why, so a caller keeps what it had instead of being handed
something that cannot do the job.

**What is routed and what still falls back.** The table and the chooser are complete and tested;
**no caller consults them yet**. The turn loop still uses its configured model, the auxiliary
summarizer its own, the brief's judge its own. Wiring each call site to `choose()` is the next
slice, one caller at a time, because each one changes what a real turn costs.

`tests/agent/test_model_routing.py`: 14 tests, one per row, plus the unknown class, the unpriced
candidate, nothing priced, no capable candidate, and every row reachable by name.
