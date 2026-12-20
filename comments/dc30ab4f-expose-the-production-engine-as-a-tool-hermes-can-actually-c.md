# video: expose the production engine as a tool Hermes can actually call

- commit: `dc30ab4fc95a0e85479d9129e9c28f67925e83b0`
- date: 2026-12-20

The package was unreachable: nothing registered it, so the agent had no way to
produce a video. `video_produce` now sits in its own `video_production` toolset,
imported by discover_builtin_tools and listed in the `hermes tools` picker.

Not the same job as `video_generate`: that one asks a hosted model to invent a clip.
This one composes the video here from the user's own logo, fonts and voiceover, and
refuses instead of substituting anything. A file he just sent goes in through
`assets`, so the sentence can find it by the name he used.

Refusals are answers, not errors: a missing logo comes back ok=false with the name in
`notes` and an `ask_him` line telling the caller to ask, not to improvise.

Tests: 6 new tool-layer tests (registered, in its toolset, refuses a missing logo,
refuses a path that is not there, asks for a sentence, and renders a real 2 s video
end to end); 151 passed across the video, registry, toolset and tool-search suites.
ruff clean.
