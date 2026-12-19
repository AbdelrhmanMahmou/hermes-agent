"""Programmatic video production: frames drawn in code, assembled with ffmpeg.

No model is involved anywhere in this package. A frame is a Pillow image built from a
spec - shapes, cards, text runs, a pasted logo - written as one PNG per frame; ffmpeg turns
the sequence into an MP4; the music and sound effects are synthesised in numpy; the
voiceover comes from the existing TTS tool. That is the whole pipeline, and every part of it
is deterministic: the same spec and the same voiceover produce the same video.

The pieces:

    spec.py     what a video is: size, rate, scenes, text runs, timings
    fonts.py    which font draws which script, and what to fall back to
    text.py     Arabic shaping and per-run drawing (RTL inside an LTR frame)
    frames.py   the renderer: background, cards, text, logo, progress
    audio.py    synthesis (bed, whoosh, tone), WAV in and out, resampling
    sync.py     scene boundaries bound to voiceover onsets, and the offset check
    assemble.py ffmpeg assembly, probes, loudness, ducking, contact sheet
    pipeline.py the orchestrator that runs the above in order and verifies the result

Nothing here ships content. A caller describes a video; this package makes it.
"""
