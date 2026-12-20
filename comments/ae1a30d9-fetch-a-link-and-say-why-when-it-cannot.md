# media_download: fetch a link, and say why when it cannot

- commit: `ae1a30d9a008c2b14600c2cc94143158c96d9067`
- date: 2026-12-20

A registered tool, same conventions as video_produce: a URL or a plain-language request, best
video by default, an mp3 when he asks for audio, saved under <hermes home>/downloads, and a
result the agent can quote back - path, size, duration, title, and the yt-dlp version, because
a stale downloader is the usual reason a site stops working.

yt-dlp is Unlicense (public domain, verified on its own repository page), tracks the sites so
we do not have to, and needs no library of ours. ffmpeg was already there for the mux and the
audio extraction.

Refusals are answers: a site that wants a sign-in names the cookies_file option instead of
retrying, a 404 says 404, an unsupported URL says to update. No silent partial file.

Verified end to end on a Creative Commons item - Big Buck Bunny (Blender Foundation, CC-BY),
archive.org/details/BigBuckBunny_124 - audio only: 17.62 MB mp3, 596.48 s, 19 s to fetch,
yt-dlp 2026.10.21. Ten unit tests cover registration and every refusal path without a network.
