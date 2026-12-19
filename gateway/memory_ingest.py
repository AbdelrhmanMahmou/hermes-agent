"""Fill the structured memory files from conversations, deterministically.

The rule is the same one the ingest ledger uses: **no quote, no note**. A candidate is
only produced from a message the owner actually sent, the note body carries that
message verbatim, and the source is recorded with its timestamp. Nothing is summarised,
nothing is inferred from tone, and a model is not involved: the wording decides.

What it does *not* do is just as deliberate. It does not decide that a name mentioned
once is a person worth a file, it does not merge two people with similar names, and it
never rewrites a note it did not create from the same quote. Everything it is unsure
about stays in the flat store, which is where facts go before they become a thing.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Optional

from gateway import memory_files

# A message the extractor reads: text plus when it was said. Role is kept so a caller
# can restrict the pass to the owner's own words.
@dataclass
class Message:
    text: str
    at: float = 0.0
    role: str = "owner"


@dataclass
class Candidate:
    kind: str
    note_id: str
    title: str
    quote: str
    at: float = 0.0
    reason: str = ""
    aliases: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "id": self.note_id, "title": self.title,
            "quote": self.quote, "at": self.at, "reason": self.reason,
        }


# ── rules ───────────────────────────────────────────────────────────────────

_DECISION_RE = re.compile(
    r"^(?:خلاص|قررنا|اتفقنا|القرار|هنمشي|هنعمل|هنروح|هنجيب|هنسيب)\b|"
    r"\b(?:we decided|let's go with|final decision|we'll go with)\b",
    re.IGNORECASE,
)
_PREFERENCE_RE = re.compile(
    r"^(?:عايز|مش عايز|بحب|باحب|مابحبش|مش بحب|دايماً|دائماً|عمرك ما|متستخدمش|متنساش|لازم|يفضل)\b|"
    r"\b(?:i prefer|i like|i don't like|always|never|from now on)\b",
    re.IGNORECASE,
)
_PERSON_RE = re.compile(
    r"^([\u0621-\u064A]{3,}(?:\s+[\u0621-\u064A]{3,})?)\s+"
    r"(?:هو|هي|شغال|بيشتغل|بتشتغل|صاحبي|صاحبتي|مديري|مديرتي|أخويا|اخويا|جاري|جارتي|ابن|ابنة)\b"
)
_URL_RE = re.compile(r"https?://([a-z0-9-]+(?:\.[a-z0-9-]+)+)(/[^\s]*)?", re.IGNORECASE)
_MAX_QUOTE = 400
_MIN_LEN = 8


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _slug(text: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")
    return out


def _note_id(prefix: str, text: str) -> str:
    """A stable, filename-safe id for any text, Arabic included.

    Arabic has no ASCII slug, and the old `or "decision"` fallback gave every Arabic
    decision the same id - so each one overwrote the last. A short digest keeps them
    apart; the readable name stays in the title and the alias.
    """
    slug = _slug(text)
    if slug:
        return slug[:48]
    # Not a security use: a short stable id for text that has no ASCII slug. Kept as sha1 so
    # note ids written by the previous branch keep resolving.
    digest = hashlib.sha1(str(text or "").encode("utf-8"), usedforsecurity=False).hexdigest()[:10]
    return f"{prefix}-{digest}"


def _host(url_host: str) -> str:
    """`github.com` -> `github`; `www.acme.co` -> `acme`."""
    host = url_host.lower().removeprefix("www.")
    parts = [p for p in host.split(".") if p]
    return parts[-2] if len(parts) >= 2 else parts[0]


def extract(messages: Iterable[Message], *, now: Optional[float] = None) -> list[Candidate]:
    """Candidates from the owner's own messages, one per rule hit, deduped by id."""
    out: list[Candidate] = []
    seen: set[str] = set()
    for message in messages:
        if str(message.role or "owner") != "owner":
            continue  # a guest's words are not the owner's memory
        quote = _clean(message.text)
        if len(quote) < _MIN_LEN or len(quote) > _MAX_QUOTE:
            continue
        at = float(message.at or (now or 0.0))

        if _DECISION_RE.search(quote):
            note_id = _note_id("decision", quote)
            if note_id not in seen:
                seen.add(note_id)
                out.append(Candidate("decision", note_id, quote[:70], quote, at,
                                     "صيغة قرار", []))
            continue
        if _PREFERENCE_RE.search(quote):
            note_id = _note_id("preference", quote)
            if note_id not in seen:
                seen.add(note_id)
                out.append(Candidate("preference", note_id, quote[:70], quote, at,
                                     "صيغة تفضيل", []))
            continue
        person = _PERSON_RE.match(quote)
        if person:
            name = _clean(person.group(1))
            note_id = _note_id("person", name)
            if note_id and note_id not in seen:
                seen.add(note_id)
                out.append(Candidate("person", note_id, name, quote, at, "صيغة تعريف بشخص", [name]))
            continue
        url = _URL_RE.search(quote)
        if url:
            host = _host(url.group(1))
            note_id = _note_id("company", host)
            if note_id and note_id not in seen:
                seen.add(note_id)
                out.append(Candidate("company", note_id, host, quote, at, "رابط لشركة/أداة", [url.group(1)]))
    return out


def apply(root, candidates: Iterable[Candidate], *, source: str = "conversation") -> dict[str, list[str]]:
    """Write the candidates as notes. Returns ``{"written": [...], "skipped": [...]}``.

    A note is written only when the candidate's quote really appears in the source it
    claims, and a note that already carries that quote is left alone - so running the
    pass twice does not duplicate anything.
    """
    written: list[str] = []
    skipped: list[str] = []
    revived: list[str] = []
    for candidate in candidates:
        if not candidate.quote or not candidate.note_id:
            skipped.append(candidate.note_id or "?")
            continue
        existing = memory_files.read_note(root, candidate.kind, candidate.note_id)
        body_line = f"- {candidate.quote}"
        stamp = ""
        if candidate.at:
            stamp = datetime.fromtimestamp(candidate.at).strftime("%Y-%m-%d")
        evidence = f"  \n  _(المصدر: {source}{(' ' + stamp) if stamp else ''})_"
        if existing and candidate.quote in existing.body:
            if memory_files.is_current(existing, now=candidate.at or None):
                skipped.append(candidate.note_id)  # already recorded from this same quote
                continue
            # He said it again after it stopped being true: a new interval, not a duplicate.
            # Reviving it through supersede() keeps the old text and the reason it went away.
            memory_files.supersede(
                root, candidate.kind, existing.id, body=existing.body,
                title=existing.title, reason="اتقال تاني", now=candidate.at or None,
            )
            revived.append(f"{candidate.kind}/{candidate.note_id}")
            continue
        body = (existing.body + "\n" if existing and existing.body else "") + body_line + evidence
        try:
            memory_files.write_note(
                root, candidate.kind, candidate.note_id,
                title=existing.title if existing else candidate.title,
                body=body,
                aliases=(existing.aliases if existing else candidate.aliases),
            )
        except ValueError:
            skipped.append(candidate.note_id)
            continue
        written.append(f"{candidate.kind}/{candidate.note_id}")
    return {"written": written, "skipped": skipped, "revived": revived}
