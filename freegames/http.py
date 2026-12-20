"""One GET per source, with a timeout and an error that names what failed.

Nothing here retries or silently falls back: a feed that does not answer is reported as missing by
the digest, which is what he asked to see, instead of shrinking the list without saying so.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping, Optional

TIMEOUT = 20
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "identity",
}


class SourceError(RuntimeError):
    """A feed that did not answer usefully; its message is what the digest prints for it."""


def _open(url: str, params: Optional[Mapping[str, Any]] = None, timeout: int = TIMEOUT):
    if params:
        query = urllib.parse.urlencode(params)
        url = f"{url}{'&' if '?' in url else '?'}{query}"
    request = urllib.request.Request(url, headers=dict(HEADERS))
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as err:
        raise SourceError(f"HTTP {err.code}") from err
    except urllib.error.URLError as err:
        raise SourceError(f"unreachable: {err.reason}") from err
    except (TimeoutError, OSError) as err:
        raise SourceError(f"{type(err).__name__}: {err}") from err


def get_text(url: str, params: Optional[Mapping[str, Any]] = None, timeout: int = TIMEOUT) -> str:
    with _open(url, params, timeout) as response:
        return response.read().decode("utf-8", "replace")


def get_json(url: str, params: Optional[Mapping[str, Any]] = None, timeout: int = TIMEOUT) -> Any:
    text = get_text(url, params, timeout)
    try:
        return json.loads(text)
    except ValueError as err:
        raise SourceError("the answer was not JSON") from err


def resolve(url: str, timeout: int = 12) -> Optional[str]:
    """Where a redirect link lands - the store's own page - or None when it does not answer.

    A store that blocks the bot (Epic answers 403 to a plain client) still names the page it is:
    the redirect has already happened by the time the status arrives, so the URL is kept.
    """
    request = urllib.request.Request(url, headers=dict(HEADERS))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final = str(response.geturl() or "")
    except urllib.error.HTTPError as err:
        final = str(getattr(err, "url", "") or "")
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
    if not final.startswith("http") or "gamerpower.com" in final:
        return None
    return final
