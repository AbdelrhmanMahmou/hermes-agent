# What was downloaded is remembered

- commit: (this commit)
- date: 2026-12-20

"هاته تاني" should not need the link found a second time. Every successful download is
recorded (url, path, title, chosen quality, size, duration, when) in
`.media_download_history.json` beside the files, capped at the last 100, and
`media_download(history=true)` lists them newest first.

A corrupt history file is treated as empty rather than as an error: losing the list must never
break a download.

Two tests: a download is remembered and listed, and a broken file yields an empty list.
