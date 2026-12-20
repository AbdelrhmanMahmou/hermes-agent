# media_download: a missing vcodec is unknown, not audio-only

- commit: `f9c77f65f97cdfa545c24dad2d376ceedc0cfdde`
- date: 2026-12-20

archive.org omits vcodec on its video formats, so every one of them was filtered out as
audio-only and a video item offered an audio-only menu. 'none' means audio; a missing field
means unknown, and it stays in.

Verified against the live source: archive.org/details/BigBuckBunny_124 now returns
1) audio mp3, 2) 720p avi 317 MB, 3) 360p mp4 59 MB, 4) 300p ogv 45 MB - all sizes from the
probe, none estimated.
