"""The small amount of text handling the reading needs, in Arabic and English alike.

Two jobs only. :func:`normalize` puts a message in one shape so the same words compare equal
(diacritics gone, alef and ya unified, Latin lowercased), and :func:`clauses` keeps the parts of a
sentence apart, because "not yesterday's, the one before it" means two different things in its two
halves.

:data:`FRAME` is the words a person asks with. It is deliberately *not* a trigger list: nothing in
this package chooses what to do from one of these words, and a message made only of them is not a
request. What it is for is the opposite test - whether what he said is fully accounted for by what
the layer read, or whether there is something in it the layer has not understood and must not act
past.
"""

from __future__ import annotations

import re
import unicodedata

# Arabic diacritics, tatweel, and the superscript alef: invisible to a reader, fatal to matching.
_INVISIBLE = re.compile(r"[\u0617-\u061a\u064b-\u0652\u0670\u06d6-\u06ed\u0640]")
_WHITESPACE = re.compile(r"\s+")
# Sentence punctuation, in both scripts. A clause is what sits between two of these.
_CLAUSE_BREAK = re.compile(r"[.!?؟\n؛;]+|،|,\s")

_ALEF = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه"})

# Clitics a word can carry in Arabic: and/so/then, with/in/by, for/to, the. Stripped only to look a
# word up in FRAME, never to rewrite what he said.
_CLITICS = ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ف", "ب", "ل", "ك")


def normalize(text: str) -> str:
    """One shape for comparing words: no diacritics, unified letters, lowercase, single spaces."""
    cleaned = unicodedata.normalize("NFKC", str(text or ""))
    cleaned = _INVISIBLE.sub("", cleaned).translate(_ALEF)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip().lower()
    return cleaned


def clauses(text: str) -> list[tuple[int, int]]:
    """The spans of each clause in ``text``, punctuation excluded and empty clauses dropped."""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in _CLAUSE_BREAK.finditer(text):
        if match.start() > start:
            spans.append((start, match.start()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return [(begin, end) for begin, end in spans if text[begin:end].strip()]


def tokens(text: str) -> list[str]:
    """The words of a normalized message, punctuation dropped."""
    return [token for token in re.split(r"[^\w\u0600-\u06ff]+", normalize(text)) if token]


def bare(token: str) -> str:
    """The word without the clitics Arabic glues to its front, for a lookup in :data:`FRAME`."""
    for clitic in _CLITICS:
        if token.startswith(clitic) and len(token) > len(clitic) + 1:
            return token[len(clitic):]
    return token


def _words(*groups: str) -> frozenset[str]:
    return frozenset(word for group in groups for word in group.split())


# The words a person asks with, and the words that only hold a sentence together. A message made of
# these carries no request of its own: it frames one, and the framing is what a capability does.
FRAME = _words(
    # English
    "a an the me my i you your it its this that these those them they we us our "
    "and or but also too just please can could would will like want need "
    "remind remember tell let know ping nudge send give show bring back again same "
    "thing one ones about of for to at on in with from by as is are be do does make set "
    "keep still more less ok okay hey hi thanks thank",
    # Egyptian and standard Arabic, as people type them
    "و ف ب ل ك في من علي على عن مع ال لي ليه ليا لينا ان أن انا أنا انت إنت هو هي هما احنا إحنا "
    "ده دي دا دول ديه كده كدا زي برضه برضو كمان تاني نفسه الحاجه الحاجة حاجه "
    "عايز عاوز عايزه عاوزة محتاج محتاجه ممكن لو سمحت ياريت يا ريت خلاص تمام ماشي "
    "فكرني ذكرني قولي قوللي ابعتلي ابعتلى ابعت خلي خلى خليك بالك "
    "عرفني نبهني بلغني اعمل اعمللي اعملي رجعلي رجع رجعه",
)

# Words that point at something already said, and how. Multi-word phrases are matched before
# single words so "the same thing" is not read as "thing".
POINTING: dict[str, tuple[str, ...]] = {
    "thing": ("it", "that", "this", "them", "those", "these", "ده", "دي", "دا", "دول", "ديه", "الحاجه دي",
              "بيه", "بيها", "بيهم", "عليه", "عليها", "عليهم", "عنها", "عنه", "عنهم", "منه", "منها",
              "منهم", "فيه", "فيها", "فيهم", "ليه", "ليها", "ليهم"),
    "same": ("the same", "same thing", "the same one", "نفس الحاجه", "نفس الحاجة", "نفس الكلام",
             "نفس الشغل", "زي ما قلت"),
    "again": ("again", "once more", "one more time", "تاني", "كمان مره", "كمان مرة", "من تاني"),
    "previous": ("the one before", "the previous one", "the one before it", "before it",
                 "اللي قبله", "اللي قبلها", "اللي قبل كده", "قبل كده"),
    "ordinal": ("the first one", "the second one", "the third one", "the last one",
                "الاول", "الأول", "التاني", "التالت", "الاخير", "الأخير"),
}

ORDINALS = {
    "first": 0, "الاول": 0, "الأول": 0, "1st": 0,
    "second": 1, "التاني": 1, "التانية": 1, "2nd": 1,
    "third": 2, "التالت": 2, "التالتة": 2, "3rd": 2,
    "last": -1, "الاخير": -1, "الأخير": -1, "الاخيرة": -1,
}
