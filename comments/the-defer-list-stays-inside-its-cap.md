# The defer list stays inside its cap

- commit: (this commit)
- date: 2026-12-20

`hermes_cli/config_defaults.py` was two lines over its cap (3039 > 3037) because `brief` went into
the `defer` list as a comment plus its own entry. The reason is real - a tool that runs on its own
once configured must not sit in every call's tool list - but the list's own comment already says it
carries cold, event-triggered built-ins, so the entry belongs on the line with its neighbours and
the reason belongs in that comment. The file is back to 3037, its value on main: it may only go
down from here.

`tests/ci/test_docs_drift.py` has two failures on this tree with and without this change
(`KeyError` at line 95, and the reference-list check); they are not from this commit and are not
fixed here.
