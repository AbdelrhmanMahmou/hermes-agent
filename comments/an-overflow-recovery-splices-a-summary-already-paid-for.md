# An overflow recovery splices a summary already paid for, when the splice still fits

- commit: (this commit)
- date: 2026-12-21
- files: agent/prepared_compaction.py, agent/context_compressor_window.py, agent/context_compressor.py

`test_worker_compression_admission.py` drives its compression through a provider-proven overflow (the
peer answers `context_length_exceeded`), and an overflow recovery was `fresh` by construction
(`fresh=bool(fresh_summary or focus_topic or bypass_cooldown)`), so a prepared summary was always
refused and the same window was summarised twice: once by the pass, once inline. With the bounded
close wait (`a844f2bcc5`) the pass now completes and is saved, but the worker still refused it with
`reason=fresh summary required`.

An overflow-recovery compaction may now splice a prepared candidate when all of these hold, and only
then:

- the candidate belongs to this session and its window identities equal the messages being replaced
  (`_mismatch`, unchanged: same head boundary, same structure, same durable uids);
- its summary is smaller than the messages it replaces (`_no_shrink`, unchanged);
- the transcript the splice produces is under `threshold_tokens` (`_spliced_transcript_fits`), because
  a provider-proven overflow gets exactly one attempt and a splice that leaves the request over the
  trigger would waste it.

Otherwise the window is summarised fresh exactly as before, with `reason=overflow_too_big` in the log.
A splice on this path logs `splice hit ... (overflow recovery)`. Focus, `/compress here N` and
memory-provider compactions are untouched: they still summarise fresh, and the close bound is unchanged.

Tests: the overflow case leaves the "fresh summary paths" parametrisation and gets two cases of its
own - a candidate that fits is spliced with no second summary, and a candidate whose splice would leave
the protected head alone past the trigger is refused and summarised inline. 54 passed in the suite;
`test_worker_compression_admission.py` 2 passed; the two gateway prepared-summary suites 4 passed.
