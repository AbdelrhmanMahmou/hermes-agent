# plan: a file survives a compaction

- commit: `bde52051`
- date: 2026-12-20

Long builds lose their reasoning at compaction. The plan is the framework's answer and it is a file, so it costs nothing to keep and nothing to re-derive.

The turn only names it. Writing a plan file from a turn that may be a question about a change is a side effect nobody asked for, so the note carries the commands and the work decides.

The gate reads the JSON report, because the CLI exits 0 in commit mode with a failed smoke entry. That was found by running it, not by reading it.
