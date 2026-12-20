# feat(memory): record his own words at the one seam that knows who sent them

- commit: `566068645bc8de40c80bee5757c534c592973060`
- date: 2026-12-19

The inbox had a drain and no writer. This branch's owner_identity is about surfaces (Desktop,
TUI, CLI, webapp), not about who is on the other end of a messenger, so the write was left
out rather than guessed - a guest's words becoming the owner's memory is silent and is
exactly what the inbox exists to prevent.

The hook that does exist: PairingStore.is_approved(platform, user_id), a first-class grant an
operator creates by approving a code. On a single-user agent that is the owner. So the write
now sits at the end of the inbound admission (gateway/run_inbound.py), after authorization and
the bot-loop check, and it requires both halves: an individually paired sender AND a direct
conversation. A group member reaches the bot through a chat grant, never as the owner, so a
group chat is refused outright even when the sender is paired. A pairing store that raises is
not an approval.

The cost is stated in the code: an allowlist-only deployment keeps no memory here, because
"the sender is allowlisted" and "the sender is the owner" are not the same claim. A missing
note is recoverable; a leak into his memory is not.

5 tests: a paired sender in a DM is kept, an unpaired sender is refused, a group is refused
even when paired, a sender with no id is refused, and a store that raises (or is missing) is
not an approval. 30 passed across the inbox/consolidation/housekeeping suites, and the
inbound suites that own this path still pass (4 + 27). ruff clean.
