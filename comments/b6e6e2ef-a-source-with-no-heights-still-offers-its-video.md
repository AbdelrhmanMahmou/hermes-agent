# media_download: a source with no heights still offers its video

- commit: `b6e6e2ef09a7d00a2dc7d7e933bfc94c174b72c2`
- date: 2026-12-20

archive.org reports formats without a height, so the menu came back with audio only and the
single-option path downloaded an mp3 when a video was asked for. It now offers one honest
'best available' video entry rather than inventing a resolution, and the single-option path
prefers the video entry when there is one.

Found by probing a real source, not by a test: 20 tests now, two of them for this.
