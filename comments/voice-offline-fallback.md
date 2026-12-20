# A voice that works offline, and says so when it is used

- commit: (this commit)
- date: 2026-12-20

Edge refused to synthesize ("finished without sending any audio"), which left audition with
nothing. There is now an explicit fallback: a local piper voice, chosen from the voices on this
machine.

Rules it follows:

- the fallback is named in the result - `engine: piper`, `fallback: true`, plus the primary
  engine's own failure text - so he always knows which voice he heard;
- piper is MIT and needs no key, so it works offline; the voice model's training-data licence is
  stated in the result as unclear rather than assumed;
- the produced file is measured with volumedetect and a silent one is a failure, not a success:
  that is the mistake that shipped silent videos earlier tonight.

Verified: with Edge failing, audition returned a piper file at mean_volume -17.5 dB.
