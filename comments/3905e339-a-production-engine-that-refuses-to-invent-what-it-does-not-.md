# video: a production engine that refuses to invent what it does not have

- commit: `3905e3399327a2c9ff3ce37c9a563b78b7c01122`
- date: 2026-12-20

A sentence in ("اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 30 ثانية"), a finished
1080x1920 mp4 out - or a plain refusal naming exactly what is missing.

The rule the whole package is built around: nothing is improvised. A named logo,
font, voiceover or figure is looked up in an asset store; when it is not there the
render stops and asks, because a plausible substitute is worse than no video.

- spec/brief: parse the sentence (topic, duration, colour, named assets), and turn
  it into a render spec. A duration is kept as a fact, never drawn as a caption.
- frames/text/fonts: Arabic is shaped and reordered, runs are laid out one font per
  script, and the block is centred by its ink rather than by its line box (centring
  the line box put the text 36 px low on a 1920-high frame). A boundary space gets
  its own run, so a mixed line does not read "الربع الأولC2Z".
- audio: tones, whooshes, a music bed and the loudness pass, synthesised in numpy;
  the voiceover is measured against the finished mix and the offset must be zero.
- assemble: ffmpeg encode, probe, loudness and a contact sheet, all checked rather
  than assumed - a duration 40 ms long or an offset of one frame fails the render.

Measured on this box: 4 s 1080x1920 in 7.8 s, duration 4.000 s, h264/yuv420p/aac,
-15.1 LUFS, offset 0.000. Tests: 42 passed in 4.4 s across the two test files;
ruff clean.

Known gap, deliberately not hidden: this is a package, not yet a registered Hermes
tool - `tools/video_production_tool.py` and its toolset entry are the next commit.
