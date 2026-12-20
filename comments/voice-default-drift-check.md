# A default voice that is gone is flagged before it fails

- commit: (this commit)
- date: 2026-12-20

A configured default that is no longer installed fails at the worst moment: in the middle of a
reply, silently falling back. `voice current` now checks the configured voice against the
installed list and says `default_installed: false` with a warning naming it, instead of waiting
for the first sentence to go wrong.

Two tests: a vanished default is flagged, an installed one is not.
