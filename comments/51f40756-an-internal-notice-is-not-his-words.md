# fix(memory): an internal notice is not his words

- commit: `51f407565b8d399fe226ac403180b504e905a9f5`
- date: 2026-12-19

Found while re-reading the seam I had just added: the inbound admission returns
`(event, source, is_internal)` and every authorized message reached the memory inbox,
including internal events - a background-process notice, a heartbeat, anything the system
posts into a chat. Those carry text, so they would have been stored as if he had said them,
and the memory pass would later turn them into notes about him.

The skip now lives in the rule rather than at the call site: `_remember_owner_words(...,
is_internal=...)` returns early, next to the group-chat and pairing rules it belongs with.

1 test: an internal event records nothing, the same event with is_internal=False does.
15 passed in the inbox suite, and the inbound auth/profile-scope suites still pass. ruff clean.
