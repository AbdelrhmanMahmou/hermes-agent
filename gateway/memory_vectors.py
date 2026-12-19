"""Finding a note by what it means, offline: local vectors, no network and no model.

Substring search answers a question only when the words match. The owner asks in his own
words, which are often the same word in another shape - ``تقرير`` against ``التقارير``,
``deploy`` against ``deploying`` - and a memory layer that misses those is a memory layer
he stops trusting.

So each note gets a vector built locally, from the text itself:

* the text is normalised for Arabic (tashkeel and tatweel dropped, alef and yeh and teh
  marbuta folded) and case-folded for Latin;
* every word and every 3-character shard of every word is hashed into a fixed number of
  buckets with a sign, which is the hashing trick: no vocabulary to build, no model to
  download, and the same text always gives the same vector;
* the vector is L2-normalised, so a cosine is a fair comparison between a short note and a
  long one.

This is lexical-fuzzy, not neural: it knows that two spellings of one word are near each
other, not that "car" and "automobile" are. That is the honest ceiling of a thing that runs
with no network and no weights, and it is why the score keeps a bonus for an exact
substring - the boring case has to stay first. A real model can replace :func:`embed`
behind the same interface.

The index is one JSON file beside the notes, rebuilt by the nightly pass. A missing or
corrupt index is not an error: the search embeds on the fly instead.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any, Optional

from gateway import memory_files

logger = logging.getLogger(__name__)

INDEX_FILE = ".vectors.json"
DIM = 256
# Exact-substring hits outrank a merely similar note: fuzzy is the fallback, not the rule.
_EXACT_BONUS = 0.25
_MIN_SCORE = 0.05
_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u0600-\u06ff]+")
_DROP = str.maketrans("", "", "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670\u0640")
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})


def normalize(text: str) -> str:
    """The text with the differences that carry no meaning removed."""
    folded = str(text or "").casefold().translate(_DROP).translate(_FOLD)
    return " ".join(_TOKEN_RE.findall(folded))


_AR_SUFFIXES = ("ات", "ين", "ون", "ها", "هم", "ه", "ي", "ة")


def _stem(token: str) -> str:
    """A word with the Arabic article and one plural/possessive ending removed.

    ``التقارير`` and ``تقرير`` differ by the article and by one vowel letter; shards of the
    stripped form are what let them meet.
    """
    if not _TOKEN_RE.fullmatch(token) or not token[0] in "\u0600-\u06ff":
        return token
    out = token.removeprefix("ال") if len(token) > 4 else token
    for suffix in _AR_SUFFIXES:
        if len(out) > len(suffix) + 2 and out.endswith(suffix):
            out = out[: -len(suffix)]
            break
    return out


def _add(vector: list[float], feature: str, weight: float) -> None:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    raw = int.from_bytes(digest, "big")
    vector[raw % DIM] += weight if raw & 1 else -weight


def embed(text: str, *, dim: int = DIM) -> list[float]:
    """A unit vector for one piece of text. Empty text embeds to zeros, not to a division by zero."""
    vector = [0.0] * dim
    for token in normalize(text).split():
        _add(vector, token, 1.0)
        forms = {token, _stem(token)}
        for form in forms:
            # 2-shards catch an inflection, 3-shards a near miss; the word itself is above.
            for size, weight in ((2, 0.4), (3, 0.5)):
                for i in range(len(form) - size + 1):
                    _add(vector, form[i:i + size], weight)
    length = math.sqrt(sum(value * value for value in vector))
    if not length:
        return vector
    return [round(value / length, 6) for value in vector]


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=False))


def _note_text(note: memory_files.Note) -> str:
    return " ".join([note.title, " ".join(note.aliases), note.body])


def build_index(root: Path, *, now: Optional[float] = None) -> dict[str, Any]:
    """Embed every current note and write the index. Expired notes are not indexed."""
    moment = float(now if now is not None else time.time())
    vectors = {
        note.id: embed(_note_text(note))
        for note in memory_files.current_notes(root, now=moment)
    }
    index = {"built_at": moment, "dim": DIM, "count": len(vectors), "vectors": vectors}
    from utils.files import atomic_write_text

    try:
        atomic_write_text(Path(root) / INDEX_FILE,
                          json.dumps(index, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError as exc:
        logger.debug("vector index not written: %s", exc)
    return index


def load_index(root: Path) -> Optional[dict[str, Any]]:
    """The stored index, or None when it is missing or unusable."""
    try:
        loaded = json.loads((Path(root) / INDEX_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(loaded, dict) or not isinstance(loaded.get("vectors"), dict):
        return None
    if loaded.get("dim") != DIM:
        return None  # a different width cannot be compared with this one
    return loaded


def search(
    root: Path,
    query: str,
    *,
    limit: int = 10,
    include_expired: bool = False,
    now: Optional[float] = None,
) -> list[memory_files.Note]:
    """Notes ranked by how close they are to the query, best first.

    The index is used when it covers a note; anything it does not cover (a note written
    since the last pass) is embedded on the spot, so a fresh note is never invisible.
    """
    needle = normalize(query)
    if not needle:
        return []
    moment = float(now if now is not None else time.time())
    index = load_index(root)
    stored: dict[str, list[float]] = dict((index or {}).get("vectors") or {})
    query_vector = embed(query)
    scored: list[tuple[float, memory_files.Note]] = []
    for note in memory_files.notes(root):
        if not include_expired and not memory_files.is_current(note, now=moment):
            continue
        vector = stored.get(note.id)
        if not vector or len(vector) != DIM:
            vector = embed(_note_text(note))
        score = cosine(query_vector, vector)
        if needle in normalize(_note_text(note)):
            score += _EXACT_BONUS
        if score > _MIN_SCORE:
            scored.append((score, note))
    scored.sort(key=lambda pair: (-pair[0], pair[1].id))
    return [note for _score, note in scored[:limit]]
