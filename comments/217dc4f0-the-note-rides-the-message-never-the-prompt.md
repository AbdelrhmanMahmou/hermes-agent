# gateway: the note rides the message, never the prompt

- commit: `217dc4f0`
- date: 2026-12-20

`AGENTS.md` says per-conversation prompt caching is sacred. A note appended to the system prompt per turn would re-key the cached prefix on every message of the conversation, which is a cost paid on every call to save tokens on a few. So the note rides the user message, which is already new bytes on every turn.

The turn seam is the same one awareness uses, for the same reason: it holds the message and the delivery route, and it runs before a model is asked anything. Two deterministic readings on one seam, neither of them able to fail a turn.
