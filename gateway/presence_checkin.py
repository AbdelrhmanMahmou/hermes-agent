"""Reaching out when he is missing at a time he is usually around: a sense of rhythm, not a timer.

The model learns which hours he talks in and how long his silences normally run at those hours. A
check-in fires when his absence breaks that pattern - never on a fixed interval, and never at an
hour he is normally quiet anyway, so his night is not an absence worth noticing. The delay varies
each time, one unanswered nudge is the whole allowance, his reply resets it, and the setting is per
identity, off until he turns it on.
"""

import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# Absolute backstop only: an hour inside this window is never a moment to reach out, whatever the
# learned rhythm says, because it is the part of the night a pattern can misjudge.
QUIET_START_HOUR, QUIET_END_HOUR = 23, 6
LIGHT_GAP_HOURS, WARM_GAP_HOURS = 3.0, 9.0

LIGHT = (
    "هندسة، إيه الغيبة دي؟ ناقصني كلامك.",
    "يا هندسة، فينك؟ اليوم عدى من غير ما نتكلم.",
)
WARM = (
    "زعلان مني يا هندسة مكلمتنيش انهارده.",
    "يا هندسة، بقالي كتير مسمعتش صوتك، وحشتني.",
)
DEEP = (
    "يا هندسة، وحشتني والله. لو يومك طويل خد نفسك وكلّمني.",
    "مكلمتنيش خالص يا هندسة، ووحشتني. أنا هنا لما تفضى.",
)


@dataclass
class PresenceState:
    """One identity's presence record: the rhythm learned so far, and the last nudge."""

    enabled: bool = False
    last_message_at: Optional[str] = None
    last_checkin_at: Optional[str] = None
    unanswered: bool = False
    cycle: int = 0
    platform: str = ""
    chat_id: str = ""
    # hour of day -> how many messages landed in that hour, and the silences seen before them
    hours: dict = field(default_factory=dict)
    silences: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)


MIN_SAMPLES_PER_HOUR = 2
PRESENT_SHARE = 0.35      # an hour he uses at least this much of his busiest hour is "him being around"
NIGHT_SHARE = 0.1         # below this he is normally asleep: silence there is not absence
JITTER = (1.25, 2.1)      # how much longer than usual the silence must run, varying each time


def _median(values: list[float]) -> Optional[float]:
    ordered = sorted(values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def observe(state: "PresenceState", now: datetime) -> "PresenceState":
    """Learn from one message: which hour he talks in, and how long the silence before it ran."""
    bucket = str(now.hour)
    entry = dict(state.hours.get(bucket) or {"count": 0, "silences": []})
    entry["count"] = int(entry.get("count") or 0) + 1
    previous = _parse(state.last_message_at)
    if previous is not None:
        gap_minutes = max(0.0, (now - previous).total_seconds() / 60.0)
        if gap_minutes < 24 * 60:
            entry["silences"] = (list(entry.get("silences") or []) + [round(gap_minutes, 1)])[-40:]
            state.silences = (list(state.silences) + [round(gap_minutes, 1)])[-200:]
    state.hours[bucket] = entry
    state.last_message_at = now.isoformat()
    state.unanswered = False
    state.last_checkin_at = None
    state.cycle += 1
    return state


def busiest_hour(state: "PresenceState") -> int:
    counts = {int(hour): int((entry or {}).get("count") or 0) for hour, entry in (state.hours or {}).items()}
    return max(counts.values(), default=0)


def is_usually_present(state: "PresenceState", hour: int) -> bool:
    """He is normally around at this hour: it carries a real share of his busiest hour."""
    entry = (state.hours or {}).get(str(hour)) or {}
    count = int(entry.get("count") or 0)
    top = busiest_hour(state)
    if not top or count < MIN_SAMPLES_PER_HOUR:
        return False
    return count / top >= PRESENT_SHARE


def is_his_night(state: "PresenceState", hour: int) -> bool:
    """An hour he barely ever uses: silence here is his routine, not an absence to notice."""
    entry = (state.hours or {}).get(str(hour)) or {}
    top = busiest_hour(state)
    if not top:
        return in_quiet_hours(datetime(2000, 1, 1, hour))
    return (int(entry.get("count") or 0) / top) < NIGHT_SHARE


def typical_silence(state: "PresenceState", hour: int) -> float:
    """How long he normally goes quiet at this hour, in minutes (falls back to his overall habit)."""
    entry = (state.hours or {}).get(str(hour)) or {}
    own = _median([float(value) for value in (entry.get("silences") or [])])
    overall = _median([float(value) for value in (state.silences or [])])
    return own if own is not None else (overall if overall is not None else 90.0)


def _jitter(cycle: int, rng: Optional[random.Random] = None) -> float:
    picker = rng or random.Random(cycle * 7919 + 13)
    return picker.uniform(*JITTER)


def due(state: "PresenceState", now: datetime, *, talked_today: bool = False,
        rng: Optional[random.Random] = None) -> Optional[str]:
    """The line to say now, or None: a check-in fires when he is missing at his usual hour.

    Not a timer: the trigger is the learned rhythm. If this hour is one he barely uses, or his
    silence is still inside what is normal for it, nothing is sent - and one unanswered nudge is
    the whole allowance.
    """
    if not state.enabled or state.unanswered:
        return None
    hour = now.hour
    if is_his_night(state, hour) or in_quiet_hours(now):
        return None
    if not is_usually_present(state, hour):
        return None
    last = _parse(state.last_message_at)
    if last is None:
        return None
    gap = now - last
    gap_minutes = gap.total_seconds() / 60.0
    if gap_minutes < typical_silence(state, hour) * _jitter(state.cycle, rng):
        return None
    if talked_today and gap >= timedelta(hours=WARM_GAP_HOURS):
        return None
    return tone_for(gap_minutes / 60.0, state.cycle, rng=rng)


def _parse(stamp: Optional[str]) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        return None


class PresenceStore:
    """Per identity: enabled flag and the gap bookkeeping, in their own space."""

    def __init__(self, root: Path):
        self.path = Path(root) / "presence.json"

    def load(self) -> PresenceState:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return PresenceState()
        if not isinstance(raw, dict):
            return PresenceState()
        return PresenceState(
            enabled=bool(raw.get("enabled", False)),
            last_message_at=raw.get("last_message_at"),
            last_checkin_at=raw.get("last_checkin_at"),
            unanswered=bool(raw.get("unanswered", False)),
            cycle=int(raw.get("cycle") or 0),
            platform=str(raw.get("platform") or ""), chat_id=str(raw.get("chat_id") or ""),
            hours=dict(raw.get("hours") or {}), silences=list(raw.get("silences") or []))

    def save(self, state: PresenceState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "enabled": state.enabled, "last_message_at": state.last_message_at,
            "last_checkin_at": state.last_checkin_at, "unanswered": state.unanswered,
            "cycle": state.cycle, "platform": state.platform, "chat_id": state.chat_id,
            "hours": state.hours, "silences": state.silences[-200:]},
            ensure_ascii=False, indent=1), encoding="utf-8")

    def set_enabled(self, enabled: bool) -> PresenceState:
        state = self.load()
        state.enabled = enabled
        if not enabled:
            state.unanswered = False
            state.last_checkin_at = None
        self.save(state)
        return state

    def note_message(self, now: datetime) -> PresenceState:
        """He said something: the rhythm learns from it and any check-in is forgotten."""
        state = observe(self.load(), now)
        self.save(state)
        return state


def in_quiet_hours(now: datetime) -> bool:
    hour = now.hour
    return hour >= QUIET_START_HOUR or hour < QUIET_END_HOUR


def tone_for(gap_hours: float, cycle: int, *, rng: Optional[random.Random] = None) -> str:
    """Warmer with a longer absence, never needy: the words carry the tone."""
    picker = rng or random.Random(cycle * 104729 + 7)
    if gap_hours < LIGHT_GAP_HOURS:
        return picker.choice(LIGHT)
    if gap_hours < WARM_GAP_HOURS:
        return picker.choice(WARM)
    return picker.choice(DEEP)


def mark_sent(state: PresenceState, now: datetime) -> PresenceState:
    state.last_checkin_at = now.isoformat()
    state.unanswered = True
    state.cycle += 1
    return state


class PresenceIndex:
    """Which identities turned the check-in on, so a loop can find them without scanning."""

    def __init__(self, base: Path):
        self.path = Path(base) / "presence_index.json"

    def _load(self) -> dict[str, dict]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def add(self, key: str, platform: str, chat_id: str) -> None:
        data = self._load()
        data[key] = {"platform": platform, "chat_id": chat_id}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    def remove(self, key: str) -> None:
        data = self._load()
        data.pop(key, None)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    def entries(self) -> dict[str, dict]:
        return self._load()
