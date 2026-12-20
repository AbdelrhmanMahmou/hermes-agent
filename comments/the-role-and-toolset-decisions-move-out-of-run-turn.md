# The role and toolset decisions move out of run_turn

- commit: (this commit)
- date: 2026-12-20

`gateway/run_turn.py` was 47 lines over its cap (2104 > 2057), and the growth was three methods
added together: `_turn_role`, `_resolve_turn_toolsets` and `_granted_tools`. They are one subject -
who is speaking on this source, which toolsets that role is built from, and which tools the owner
granted that speaker by name - so they are now `gateway/turn_toolsets.py` as `TurnToolsetsMixin`,
and `GatewayTurnMixin` carries it in its bases.

A mixin rather than module functions because all three read instance state
(`_is_user_authorized_for_source`, `_resolve_enabled_toolsets_for_source`); as functions they would
have to be handed a `self` anyway. The bodies moved unchanged, the logger moved with them, and
`SessionSource` is a type-checking import so the new module does not import the session module at
runtime.

`run_turn.py`: 2104 -> 2054 lines, under its cap of 2057. 18 tests pass in
`tests/gateway/test_guest_tier{,_wiring}.py`, which is what exercises these three methods.
