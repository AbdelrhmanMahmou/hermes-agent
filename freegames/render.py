"""The digest a person reads: what stays in the library first, then what is unclear, then what is not.

Every entry carries the store's own claim page and the day the offer ends - or says plainly that
the source did not state one. Nothing is rounded into a promise the source did not make.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from freegames.aggregate import AGGREGATED_ONLY, Report
from freegames.model import (
    AGGREGATOR_ONLY,
    EPIC_FREE_GAME,
    KEY_TASK,
    PRICE_ONLY,
    SAID_KEEP,
    SAID_TRIAL,
    SAID_WEEKEND,
    SOURCE_SILENT,
    STEAM_FREE_TO_KEEP,
    Offer,
)

MONTHS = {
    "ar": ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس",
           "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"),
}
WEEKDAYS = {
    "ar": ("الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الأحد"),
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
}
REASONS = {
    "ar": {
        SAID_KEEP: "المصدر بيقول إنها تفضل لك",
        SAID_WEEKEND: "فري ويكند",
        SAID_TRIAL: "تجربة محدودة",
        PRICE_ONLY: "مجانية، بس المصدر مش بيقول إنها تفضل لك",
        SOURCE_SILENT: "المصدر ساكت عن نوعها",
        EPIC_FREE_GAME: "هدية Epic الرسمية - تفضل في مكتبتك",
        STEAM_FREE_TO_KEEP: "ستيم بيقول Free to keep",
        KEY_TASK: "مفتاح مقابل مهمة، مش هدية من المتجر",
        AGGREGATOR_ONLY: "GamerPower بيقول مجانية، والمتجر نفسه مش بيأكدها دلوقتي",
    },
    "en": {
        SAID_KEEP: "the store says it is yours to keep",
        SAID_WEEKEND: "free weekend",
        SAID_TRIAL: "limited trial",
        PRICE_ONLY: "free, but the store does not say you keep it",
        SOURCE_SILENT: "the source says nothing about the kind",
        EPIC_FREE_GAME: "Epic's own giveaway - it stays in your library",
        STEAM_FREE_TO_KEEP: "Steam says free to keep",
        KEY_TASK: "a key for an account task, not a store giveaway",
        AGGREGATOR_ONLY: "GamerPower lists it free, the store's own feed does not confirm it today",
    },
}
WORDS = {
    "ar": {
        "title": "ألعاب مجانية تفضل لك",
        "keep": "✅ تفضل في مكتبتك",
        "unclear": "❓ مش مؤكد إنها تفضل لك",
        "excluded": "🚫 فري ويكند أو تجربة - مش للاحتفاظ",
        "discounts": "💸 أعمق الخصومات (ستيم)",
        "missing": "⚠️ مصادر مش راجعة",
        "silent": "ℹ️ مفيش حاجة النهاردة من",
        "caveat": "ℹ️ مفيش API عام لـ",
        "caveat_tail": "بنعرف عنهم من GamerPower، فسكوتهم معناه إن GamerPower مفيهوش حاجة عنهم.",
        "nothing": "مفيش ألعاب مجانية للاحتفاظ دلوقتي.",
        "ends": "آخر يوم",
        "ends_unknown": "المصدر مش قال آخر يوم",
        "today": "النهاردة",
        "tomorrow": "بكرة",
        "worth": "قيمتها",
        "off": "خصم",
        "sources": "المصادر",
        "checked": "اتفحص",
    },
    "en": {
        "title": "Free games to keep",
        "keep": "✅ Yours to keep",
        "unclear": "❓ Not confirmed as yours to keep",
        "excluded": "🚫 Free weekend or trial - not yours to keep",
        "discounts": "💸 Deepest discounts (Steam)",
        "missing": "⚠️ Sources that did not answer",
        "silent": "ℹ️ Nothing today from",
        "caveat": "ℹ️ No public feed for",
        "caveat_tail": "they are read through GamerPower, so silence here means GamerPower lists nothing.",
        "nothing": "Nothing free to keep right now.",
        "ends": "Last day",
        "ends_unknown": "the source did not state an end date",
        "today": "today",
        "tomorrow": "tomorrow",
        "worth": "worth",
        "off": "off",
        "sources": "Sources",
        "checked": "checked",
    },
}


def _zone(name: str):
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _clock(moment: datetime, language: str) -> str:
    hour = moment.hour % 12 or 12
    suffix = ("ص", "م") if language == "ar" else ("am", "pm")
    return f"{hour}:{moment.minute:02d} {suffix[1] if moment.hour >= 12 else suffix[0]}"


def _day_text(day: date, now_local: datetime, language: str) -> str:
    words = WORDS[language]
    if day == now_local.date():
        return words["today"]
    if day == now_local.date() + timedelta(days=1):
        return words["tomorrow"]
    return f"{day.day} {MONTHS[language][day.month - 1]}"


def _ends_text(offer: Offer, now_local: datetime, language: str) -> str:
    """When the offer ends, in the speaker's own day words - or that the source did not say."""
    words = WORDS[language]
    zone = now_local.tzinfo
    if offer.ends_at:
        try:
            moment = datetime.fromisoformat(offer.ends_at).astimezone(zone)
        except ValueError:
            moment = None
        if moment is not None:
            return f"{_day_text(moment.date(), now_local, language)} {_clock(moment, language)}"
    if offer.ends_date:
        try:
            day = date.fromisoformat(offer.ends_date)
        except ValueError:
            day = None
        if day is not None:
            return _day_text(day, now_local, language)
    return words["ends_unknown"]


def _entry(offer: Offer, now_local: datetime, language: str) -> str:
    words = WORDS[language]
    worth = f" ({words['worth']}: {offer.worth})" if offer.worth else ""
    reason = REASONS[language].get(offer.reason, offer.reason)
    lines = [f"• {offer.title} - {offer.store}{worth}"]
    if offer.kind != "keep":
        lines.append(f"  {reason}")
    lines.append(f"  {words['ends']}: {_ends_text(offer, now_local, language)}")
    lines.append(f"  {offer.claim_url}")
    return "\n".join(lines)


def _section(heading: str, offers: tuple[Offer, ...], now_local: datetime, language: str) -> str:
    if not offers:
        return ""
    body = "\n".join(_entry(offer, now_local, language) for offer in offers)
    return f"{heading} ({len(offers)})\n{body}"


def entry_text(offer: Offer, now_local: datetime, language: str) -> str:
    """One entry exactly as the digest prints it: title, store, last day, the store's claim page."""
    return _entry(offer, now_local, language)


def report_notes(report: Report, language: str) -> tuple[str, ...]:
    """The blocks after the entries: discounts, feeds that failed, stores with nothing, what was read."""
    words = WORDS[language]
    blocks: list[str] = []
    if report.discounts:
        lines = [f"{words['discounts']} ({len(report.discounts)})"]
        for row in report.discounts:
            price = f" - {row.price}" if row.price else ""
            lines.append(f"• {row.title} - {words['off']} {row.percent}%{price}\n  {row.url}")
        blocks.append("\n".join(lines))
    if report.missing:
        lines = [words["missing"]]
        lines.extend(f"• {result.name}: {result.error}" for result in report.missing)
        blocks.append("\n".join(lines))
    silent = report.silent_stores()
    if silent:
        blocks.append(f"{words['silent']}: {', '.join(silent)}")
    covered = [store for store in AGGREGATED_ONLY if store in silent]
    if covered:
        blocks.append(f"{words['caveat']} {', '.join(covered)}: {words['caveat_tail']}")
    blocks.append(_sources_line(report, language))
    return tuple(blocks)


def _sources_line(report: Report, language: str) -> str:
    words = WORDS[language]
    parts = []
    for result in report.sources:
        if result.ok:
            parts.append(f"{result.name} {result.count}")
        else:
            parts.append(f"{result.name}: {result.error}")
    return f"{words['sources']} ({words['checked']}): " + " · ".join(parts)


def render_report(
    report: Report,
    *,
    language: str = "ar",
    zone: str = "Africa/Cairo",
    now: Optional[datetime] = None,
) -> str:
    """The whole digest as one message, in Arabic or English."""
    language = "en" if str(language).lower().startswith("en") else "ar"
    words = WORDS[language]
    now_local = (now or report.generated_at or datetime.now(UTC)).astimezone(_zone(zone))
    heading = (
        f"🎮 {words['title']} — {WEEKDAYS[language][now_local.weekday()]} "
        f"{now_local.day} {MONTHS[language][now_local.month - 1]}"
    )
    blocks = [heading]
    if not report.offers:
        blocks.append(words["nothing"])
    blocks.extend(
        block
        for block in (
            _section(words["keep"], report.keep, now_local, language),
            _section(words["unclear"], report.unclear, now_local, language),
            _section(words["excluded"], report.excluded, now_local, language),
        )
        if block
    )
    blocks.extend(report_notes(report, language))
    return "\n\n".join(blocks)
