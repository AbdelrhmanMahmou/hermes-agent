"""What he meant, not the words he used.

A person writes one sentence and expects it to land on the thing the two of you were already
talking about. The failure this package exists to end is the other kind: a feature that catches one
literal word and acts on it - the list he asked for becomes a reminder about the word "list", the
day he named becomes midnight because nobody said an hour.

The reading has three parts, and none of them is per-feature:

* ``meanings`` reads the sentence for what it carries - a moment, a repetition, a reference, a
  negation - in Arabic and English alike. The word lists there are about grammar (time, number,
  pointing, negation), never about a capability: nothing in this package knows that "remind" is a
  feature.
* ``focus`` and ``referent`` answer "what is *it*" from the conversation itself, across a gap,
  including when he says not that one but the one before it.
* ``capabilities`` is a table of declarations, so a new thing to do is one entry beside the module
  that does it - the same shape as ``briefing/sources.py``. ``read`` is where a sentence, the
  conversation and that table meet.

The layer speaks only when the message is about something already on the table: something it can
point at, or a question it asked and he is answering. A fresh request is the turn's job, and the
layer stays out of it, which is also why most messages cost no model call at all. Where two
readings are both supported, ``judge`` asks the cheapest configured model to pick between them;
where that cannot run, the layer asks him rather than guessing - a wrong reminder is worse than a
question.

``engine`` is the entry point: it reads one message and answers with either a note the turn reads
or a question that ends the turn before a model is spent.
"""

from awareness.capabilities import Capability, candidates, declared, get, register
from awareness.engine import TurnReading, before_turn, note_for, question_for, read
from awareness.model import (
    Conversation,
    Extraction,
    Focus,
    FocusItem,
    Intent,
    Meaning,
    Moment,
    Question,
    Reading,
    Reference,
    Turn,
)

__all__ = [
    "Capability",
    "Conversation",
    "Extraction",
    "Focus",
    "FocusItem",
    "Intent",
    "Meaning",
    "Moment",
    "Question",
    "Reading",
    "Reference",
    "Turn",
    "TurnReading",
    "before_turn",
    "candidates",
    "declared",
    "get",
    "note_for",
    "question_for",
    "read",
    "register",
]
