# Voices: list, audition, set a default, switch per use

- commit: (this commit)
- date: 2026-12-20

The voice was one setting in a config file, which is not something he can use. `voice` is now a
tool with four actions:

- `list` - every voice that is actually available, from the engine's own list plus the command
  providers configured. A voice that is not installed is not shown, because inventing one is
  the one thing that must never happen.
- `audition` - speak one short line in a named voice and return the audio file, so he can hear
  it before committing to it.
- `set` - make a voice the default for everything after it.
- `use` - one call with a different voice, without changing the default.

Plus what he would want next without saying it: `speed` (the engine accepts it), and the engine
stays a swappable command, so a local model and a cloud one are both just a `tts.providers`
entry.
