"""Is this message a change to a codebase? One deterministic answer, and no model call.

The router only earns its keep on work that changes code. Running it on "what's the weather" would
spend a process spawn and a note on a turn that has no code in it, so the reading here is narrow on
purpose: an act (add, fix, migrate, ضيف, صلح ...) *and* a thing to act on (a path, a file type, or
a code surface named in words). One without the other is a question, a chat, or a report, and the
turn runs exactly as it would have.
"""

from __future__ import annotations

import re

# The acts that change a codebase. Grammar about doing, not a list of features: a new capability
# arrives as an entry in the table beside the module that does it, never as a word list here.
_CHANGE_VERBS = frozenset(
    """
    add implement build create make write fix repair refactor rename move remove delete drop
    migrate upgrade port wire hook patch change update improve optimise optimize split merge extract
    replace rewrite extend support enable disable secure harden introduce convert restructure
    simplify dedupe deduplicate
    """.split()
)

# The same acts in the language he writes in most. Matched as substrings because Arabic attaches
# prefixes and suffixes to the verb that no word-boundary regex survives.
_CHANGE_VERBS_AR = (
    "ضيف",
    "أضف",
    "اضف",
    "زود",
    "ازود",
    "عدل",
    "عدّل",
    "صلح",
    "أصلح",
    "ابني",
    "ابن",
    "اعمل",
    "أعمل",
    "احذف",
    "امسح",
    "انقل",
    "حول",
    "حوّل",
    "طور",
    "حسن",
    "حسّن",
    "اربط",
    "فعل",
    "فعّل",
    "عطل",
    "عطّل",
    "امن",
    "أمن",
    "غير",
    "غيّر",
    "قلل",
    "اختصر",
    "صحح",
    "صحّح",
    "اكمل",
    "أكمل",
    "كمل",
    "دمج",
    "فكك",
    "افصل",
    "اضغط",
    "سرع",
)

# What can be acted on. A path with a code extension, or a surface named in words - the words a
# person uses for the parts of a system, not the words of any one feature.
_CODE_SURFACE = re.compile(
    r"(?:\b[\w./-]+\.(?:py|ts|tsx|js|jsx|mjs|cjs|sql|go|rs|rb|php|java|kt|cs|c|h|cc|cpp|sh|ya?ml|"
    r"json|toml|html|css|scss|md|tf|proto|graphql|lock)\b)"
    r"|(?:\b(?:api|endpoint|endpoints|route|routes|router|schema|migration|migrations|table|tables|"
    r"column|columns|index|indexes|query|queries|sql|database|db|ui|page|pages|component|components|"
    r"frontend|front-end|backend|back-end|server|client|docker|dockerfile|compose|deploy|deployment|"
    r"pipeline|test|tests|ci|cache|caching|auth|authz|authorization|authentication|rate-limit|"
    r"ratelimit|throttle|throttling|session|sessions|token|tokens|webhook|webhooks|job|jobs|queue|"
    r"worker|cron|service|services|module|modules|package|packages|library|function|functions|"
    r"class|method|refactor|bug|error|errors|exception|log|logs|logging|metric|metrics|trace|"
    r"tracing|config|configuration|settings|env|secret|secrets|permission|permissions|role|roles|"
    r"tenant|tenants|plugin|plugins|tool|tools|skill|skills|prompt|prompts|agent|gateway|model|"
    r"provider|repository|repo|codebase|code)\b)",
    re.IGNORECASE,
)

_CODE_SURFACE_AR = (
    "الكود",
    "كود",
    "الملف",
    "الملفات",
    "المنصه",
    "المنصة",
    "السيرفر",
    "الداتا",
    "قاعدة البيانات",
    "الجدول",
    "الجداول",
    "الواجهه",
    "الواجهة",
    "الاختبار",
    "الاختبارات",
    "الصلاحيات",
    "الاداء",
    "الأداء",
    "الامان",
    "الأمان",
    "المشروع",
    "مشروع",
    "الداشبورد",
    "التطبيق",
)

# A question about how something works is not a change to it, even when it names the code.
_QUESTION_START = frozenset(
    """
    what why how where when who which does do did is are can could should would
    ايه إيه ليه ازاي إزاي فين امتى إمتى مين هل كام
    """.split()
)


def has_verb(text: str) -> bool:
    """True when the message carries an act that changes a codebase."""
    words = re.findall(r"[a-z][a-z'-]*", text.lower())
    if any(word in _CHANGE_VERBS for word in words):
        return True
    return any(verb in text for verb in _CHANGE_VERBS_AR)


def has_surface(text: str) -> bool:
    """True when the message names something code-shaped to act on."""
    if _CODE_SURFACE.search(text):
        return True
    return any(noun in text for noun in _CODE_SURFACE_AR)


def is_code_change(text: str) -> bool:
    """The whole reading: an act on a code surface, and not a question about one."""
    cleaned = (text or "").strip()
    if len(cleaned.split()) < 2:
        return False
    if cleaned.endswith("?") and not has_verb(cleaned):
        return False
    first = re.findall(r"[a-z][a-z'-]*|[\u0600-\u06ff]+", cleaned.lower())[:1]
    if first and first[0] in _QUESTION_START and not has_verb(cleaned):
        return False
    return has_verb(cleaned) and has_surface(cleaned)
