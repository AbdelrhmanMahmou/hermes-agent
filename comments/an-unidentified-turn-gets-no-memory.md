# An unidentified turn gets no memory

- commit: (this commit)
- date: 2026-12-24

`person_memory` keys its store on the sender the gateway resolved for the turn
(`gateway.user_scope.scope_from_env`). When the runtime does not export a user id, that scope says
`"unknown"` - and `key_for` turned it into one store, `telegram-unknown.md`, shared by every such
turn. Any turn whose identity went missing (a new platform, a failed hand-off, a bug in the gateway)
would read and write the same notes as every other unidentified turn. The tool's own promise is
"the person it is talking to, and nobody else", and that store broke it silently.

**The fix.** The tool refuses an unidentified gateway turn: a platform with no user id returns an
error instead of a store, for all three actions. A local run - no platform at all, one person - keeps
its single store, which is what makes the CLI usable.

Refusing is the only answer that cannot leak: the alternatives are a shared store (a leak) or a store
keyed by something the turn itself supplies (which the model could choose).

`tests/tools/test_person_memory_tool.py`: a gateway turn with no user id is refused for list, add and
forget, and writes nothing (it failed before this change - list returned success from the shared
store); a local turn with no platform still works. 15 tests across the tool and its store.
