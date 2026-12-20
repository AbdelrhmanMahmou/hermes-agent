# fix(tracing): render a trace tree by span id, not by the printed name

- commit: `36d55aa9d716ad10866d505b0842b79da0e6a678`
- date: 2026-12-19

render_tree decided which spans it had already drawn by comparing the first word of each
rendered line. Two spans can share a name, and a name can contain a space ("tool.web search"),
so a span whose parent was outside the read could be silently dropped - the one case that
function exists to handle, since a partial read is exactly when you are looking for a span
whose parent you do not have.

It now tracks span ids as it walks, and draws any span it has not drawn at depth 0.

2 tests: an orphan sharing a name with a drawn child still appears, and a name containing a
space renders intact. 20 passed in the file, ruff clean.
