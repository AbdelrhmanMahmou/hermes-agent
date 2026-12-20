# The download menu becomes a poll, and the tap is a menu number

- commit: (this commit)
- date: 2026-12-20

`send_download_poll` is the one call the download flow needs: it takes the menu `media_download`
returned, builds the poll options from it, sends the poll, and maps the tap back to the menu
number the tool expects - so the second call is `media_download(choice=N)` with nothing typed.

A poll with fewer than two options is not sent: that is not a question.

Three tests against a fake bot: the payload is a non-anonymous single-answer `sendPoll` carrying
the menu numbers, a tap resolves to the right menu number, and a one-option menu sends nothing.
