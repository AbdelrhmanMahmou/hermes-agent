# "نزّل الصوت" downloads the audio, without a menu

- commit: (this commit)
- date: 2026-12-20

His own example of a change worth its own entry: asking for the audio by name should get the
audio. `media_download` now reads the request for صوت / أوديو / audio / mp3 / أغنية / song /
music and downloads the track straight away instead of offering the video qualities.

A plain "نزّل الفيديو ده" still gets the menu: only an audio word skips it.
