# A second compression starts while the first one's post-summary turn is blocked

- date: 2026-12-21
- status: open, unexplained
- file: tests/gateway/test_worker_compression_admission.py

`test_automatic_worker_rotation_retains_retry_identity_and_fifo` fails 2 of 2 on this branch and
passes on the upstream base. The assertion is `sum(model == 'summary') == 1`; on the branch it is 2.

**Measured:** the peer sees `original, original, original, summary, original, summary, original`. The
two summary requests are 4.28 s apart, each 14782 bytes over 4 messages, both streamed, not byte
identical. The `original` between them is the post-summary inference that the fixture blocks on
(`SUMMARY_RETAINED_FACTS` in the messages, `release` not yet set), so the second compression starts
while the first one's follow-up turn is still in flight, on the same pre-compression history.

That is not a threshold or a test-count difference: one compression of one history is being requested
twice. It is the same family as the compression journey red, but it is not explained by the larger
turn - the journey red is a boundary that moved, this one is a duplicate request. Not classified as
environment and not called a regression until the requester is identified; the fixture is untouched.
