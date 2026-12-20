"""The three readings that matter, printed from the real code with no model in the loop.

Run it with ``python3 scripts/awareness_transcripts.py``. Each scenario is a chat as it would
arrive - the turns before the message, then the message - and what comes out is what the turn would
actually receive: a question that ends the turn, or the note that rides it.

The three are the cases that used to go wrong:

1. "remind me about it every day" after a list. No hour was given, so the layer asks for it; the
   answer completes the same intent, and the call it hands the turn is the whole thing.
2. "the same thing" several turns after the thing, with unrelated talk in between.
3. "not yesterday's, the one before it" - the message a literal word sends the wrong way, because
   the word it catches is the one being rejected.

A scenario prints ``model calls: 0`` when nothing needed the judge. That number is the point: the
rules settle all three, so the cheapest model is spent only where a person's intention is genuinely
two-way.
"""

from __future__ import annotations

import datetime
import os
import sys
import tempfile

# The repository targets 3.11, where ``datetime.UTC`` exists; a dev box on 3.10 needs this line
# before ``reminders.parse`` (and so ``awareness``) is imported.
if not hasattr(datetime, "UTC"):
    datetime.UTC = datetime.timezone.utc  # type: ignore[attr-defined]

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime as dt, timezone  # noqa: E402

from awareness import before_turn  # noqa: E402
from awareness.model import Conversation, Turn  # noqa: E402

ZONE = "Africa/Cairo"
NOW = dt(2026, 12, 20, 9, 40, tzinfo=timezone.utc)  # 11:40 in Cairo


def _history(turns: tuple[Turn, ...]) -> list[dict]:
    """The turns in the shape the gateway's history rows arrive in."""
    return [{"role": turn.role, "content": turn.text} for turn in turns]


class _Event:
    """The one field of a gateway event the reading uses."""

    def __init__(self, text: str):
        self.text = text


class _Source:
    """The authenticated speaker, as an adapter would hand it over."""

    platform = "whatsapp"
    user_id = "+201227269960"


def _short(value, limit: int = 96) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _show(title: str, turns: tuple[Turn, ...], text: str, outcome, *, model_calls: int = 0) -> None:
    print("=" * 78)
    print(title)
    print("-" * 78)
    for turn in turns[-4:]:
        said = " ".join(turn.text.split())
        print(f"  {turn.role:9}: {said[:150]}{'…' if len(said) > 150 else ''}")
    print(f"  {'he says':9}: {text}")
    print("-" * 78)
    reading = outcome.reading
    print(f"  reading   : {reading.kind}   (model calls: {model_calls})")
    for reference in reading.references:
        label = reference.resolved.label if reference.resolved else "(nothing on the table)"
        back = reference.turns_back
        print(f"  refers    : {reference.text!r} -> {label!r} "
              f"({f'{back} turn' + ('s' if back > 1 else '') + ' back' if back else 'this turn'})"
              f"{'  [rejected]' if reference.rejected else ''}")
    if reading.intent is not None:
        print(f"  wants     : {reading.intent.capability} {reading.intent.action}"
              f"{'  missing: ' + ','.join(reading.intent.missing) if reading.intent.missing else ''}")
        for name, value in reading.intent.slots.items():
            print(f"              {name} = {_short(value)}")
    if outcome.question:
        print(f"  HE SEES   : {outcome.question}")
    elif outcome.note:
        print("  TURN READS:")
        for line in outcome.note.splitlines():
            print(f"    {line}")
    else:
        print("  (silent: the turn runs exactly as it would have)")
    print()


def main() -> int:
    # His own space, in a throwaway home: the harness must never touch a real ~/.hermes.
    os.environ["HOME"] = tempfile.mkdtemp(prefix="awareness-home-")

    games = Conversation(turns=(
        Turn("user", "هاتلي ألعاب الأسبوع المجانية"),
        Turn("assistant",
             "ألعاب مجانية الأسبوع ده:\n"
             "- Ghostrunner 2 (Epic) - بينتهي الجمعة\n"
             "- Sniper Elite 5 (Steam) - بينتهي الأحد\n"
             "- Dredge (GOG) - مفتوح للأبد\n"
             "- Hell Pie (Epic) - بينتهي الجمعة\n"
             "- Call of the Wild (Steam) - بينتهي الأحد\n"
             "- Figment 2 (GOG) - مفتوح للأبد\n"
             "عايز تفاصيل أكتر عن أي واحدة؟"),
        Turn("user", "لأ تمام"),
        Turn("assistant", "تحت أمرك."),
    ))

    # 1. A list, then a repetition with no hour. The hour is his, so it is asked for - and the
    #    answer, three turns later in the chat, completes the same intent.
    first = before_turn(_Event("فكرني بيهم كل يوم"), _Source(), _history(games.turns), now=NOW, zone=ZONE)
    _show("1. 'remind me about it every day' - no hour given", games.turns,
          "فكرني بيهم كل يوم", first)

    answered = before_turn(_Event("٧ الصبح"), _Source(), _history(games.turns), now=NOW, zone=ZONE)
    _show("1b. he answers the question with a time", games.turns, "٧ الصبح", answered)

    # 2. The thing was delivered six turns back, with unrelated talk in between.
    later = Conversation(turns=(
        Turn("user", "هاتلي ألعاب الأسبوع المجانية"),
        Turn("assistant",
             "ألعاب مجانية الأسبوع ده:\n"
             "- Ghostrunner 2 (Epic) - بينتهي الجمعة\n"
             "- Sniper Elite 5 (Steam) - بينتهي الأحد\n"
             "- Dredge (GOG) - مفتوح للأبد\n"
             "عايز تفاصيل أكتر عن أي واحدة؟"),
        Turn("user", "اسمك إيه؟"),
        Turn("assistant", "هيرميس."),
        Turn("user", "إنت شغال على إيه؟"),
        Turn("assistant", "بساعدك في تنظيم يومك وأخبارك."),
    ))
    _show("2. 'the same thing', six turns after the thing", later.turns,
          "ابعتلي نفس الحاجة على الإيميل",
          before_turn(_Event("ابعتلي نفس الحاجة على الإيميل"), _Source(), _history(later.turns), now=NOW, zone=ZONE))

    # 3. The rejection: the literal word in this message is the one he is refusing.
    videos = Conversation(turns=(
        Turn("user", "إيه الجديد في قناتي؟"),
        Turn("assistant",
             "آخر فيديوهاتك:\n"
             "- Docker في ١٠ دقايق (امبارح)\n"
             "- Kubernetes من الصفر (قبل امبارح)\n"
             "- Nginx بالعربي (الأسبوع اللي فات)\n"
             "أنهي واحد تحب نشتغل عليه؟"),
    ))
    _show("3. 'not yesterday's, the one before it'", videos.turns,
          "مش عايز الفيديو بتاع امبارح، عايز اللي قبله",
          before_turn(_Event("مش عايز الفيديو بتاع امبارح، عايز اللي قبله"), _Source(),
                      _history(videos.turns), now=NOW, zone=ZONE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
