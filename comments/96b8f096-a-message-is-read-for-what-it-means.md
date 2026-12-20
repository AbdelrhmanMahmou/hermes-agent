# awareness: read what he means, not the words he used

- commit: `96b8f096e5161d243c67fc7ddb894a4bc816b7b4`
- date: 2026-12-20

A message is now read against the conversation it arrived in: meanings are grammatical (time,
repetition, reference, negation, ordinal) in both scripts, the referent comes from what was actually
delivered, and capabilities are declared by the meanings they consume. A missing hour is asked for
and the answer completes the same intent; anything else is carried to the turn or left alone. The
three transcripts cost no model call; 52 tests pass.
