"""Which rule owns this change, read before any code is written.

The framework in ``vendor/well-architected`` carries 143 architecture skills and 63 deterministic
checks. This package puts them on the turn's path instead of beside it:

* ``task`` reads a message and answers one question - is this a change to a codebase at all;
* ``route`` asks the framework's router which skill owns the change and reads that skill's brief;
* ``note`` turns the answer into the few lines that ride the turn;
* ``check_map`` decides which deterministic check judges which changed file, and runs it;
* ``plan`` binds a multi-step change to a checked plan, so a compaction does not cost the reasoning;
* ``gate`` runs the repository gate before a push.

None of it is a model call. The router, the brief and the checks are deterministic - that is the
whole point of adopting the framework - so the architectural decision is written down and
machine-checked instead of re-reasoned by a model on every task. A failure in any of them is
silence: a change must never go unstarted because a rule could not be read.
"""
