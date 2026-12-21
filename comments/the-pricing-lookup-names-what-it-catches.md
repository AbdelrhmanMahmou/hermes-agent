# The pricing lookup names what it catches

- commit: (this commit)
- date: 2026-12-21

`price_of` is the default price callable the routing table uses to rank candidates, so it runs on
the path that picks a model. It caught `Exception`, which the code-health ratchet reads as a blind
catch (BLE001) and which hides the difference between "no price known" and "something went wrong".

**What it can actually meet.** A missing pricing snapshot (`ImportError` on the import), no entry for
the model (`LookupError`), a metadata fetch that reached the network and did not answer (`OSError`),
and a cost that is not a number (`TypeError`, `ValueError`). Those are the failures the function is
written to absorb.

**What does not change.** An unpriced candidate stays unpriced, and the table ranks it below every
priced one rather than guessing a price - the rule that keeps an unknown model from silently
outranking a known cheap one. A failure outside the tuple is no longer swallowed, which is the point
of narrowing it: a bug in the lookup should surface, not quietly turn every candidate unpriced.

`tests/agent/test_model_routing.py` (16 tests) unchanged and green: unpriced loses to priced, and a
pricing lookup that raises returns None.
