# media_download: probe first, offer the choices, download the pick

- commit: `4b295f569ab1860fc9a846a9a8fb29c1a79655e9`
- date: 2026-12-20

He asked to see the options instead of silently getting the best. So the tool now probes the
source and returns a numbered menu: audio only first, then one line per distinct resolution
with the size the source itself reports - never an estimate, and 'unknown' when the source
does not say. His reply is a number, and the second call downloads exactly that.

Shortcuts kept: 'best quality' or a named resolution (720, 1080, ...) downloads straight away,
and a source with a single video option is downloaded rather than turned into a question with
one answer. Formats are collapsed to resolutions - a source reporting thirty formats that
differ by codec is noise on a phone.

The menu is remembered per URL so the second call does not re-probe, and a number outside the
menu is refused with the numbers that do exist. Failures, cookies and the version in the
result are unchanged.

Tests: 18, all without a network - menu shape, unknown sizes, quality shortcuts, the exact
option a choice maps to, audio as choice 1, out-of-range refusal, single-option auto-download.
