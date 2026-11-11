"""Text normalisation shared by ingestion, retrieval and display.

Three pure functions:

* :func:`clean_text` strips the SYN generator's boilerplate and collapses whitespace.
  Every SYN description is wrapped in the same two sentences, so without this the 300
  synthetic tickets cluster together on boilerplate rather than on content.
* :func:`mask_pii` replaces emails, phone numbers and explicit user IDs. SAP message
  codes, transaction codes, company codes and document numbers must survive untouched --
  they are the signal this whole system retrieves on.
* :func:`incident_text` builds the one string that represents an incident.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

#: The two sentences the SYN generator wraps every synthetic description in.
SYN_PREFIX = "Synthetic SolMan ticket."
SYN_SUFFIX = (
    "This is a constructed training example; "
    "exact code/text must be checked in the target landscape."
)

_WHITESPACE_RE = re.compile(r"\s+")

_EMAIL_RE = re.compile(r"\b[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+\b")

# A phone number here means 8 or more digits that may be broken up by spaces, dashes,
# dots, brackets or a leading +. The 8-digit floor is what keeps SAP identifiers safe:
# company codes (4100), document numbers (1800000123 is longer, but 4-7 digit ones are
# common), transport numbers (DEVK900123) and message codes (F5 201) all stay as they are.
_PHONE_RE = re.compile(
    r"(?<![\w.])"           # not mid-word and not after a decimal point
    r"\+?\d(?:[\s.\-()]?\d){7,}"  # first digit then >=7 more, separators allowed between
    r"(?![\w])"
)

# "user ID JSMITH", "user id: jsmith", "userid = j.smith". Only an explicitly announced
# identifier is masked; a bare token is far more likely to be an SAP object name.
_USER_ID_RE = re.compile(
    r"\b(user\s*id|userid|user\s*name|username)\b(\s*[:=]?\s*)"
    r"(?!is\b|was\b|for\b|of\b|in\b|the\b)"
    r"([A-Za-z][\w.\-]{2,})",
    re.IGNORECASE,
)

EMAIL_TOKEN = "[EMAIL]"
PHONE_TOKEN = "[PHONE]"
USER_TOKEN = "[USER]"


def clean_text(value: Any) -> str:
    """Return ``value`` with SYN boilerplate removed and whitespace collapsed.

    Safe to call on anything: ``None`` and NaN become ``""``.
    """
    if value is None:
        return ""
    text = str(value)
    if text.lower() == "nan":
        return ""
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if text.startswith(SYN_PREFIX):
        text = text[len(SYN_PREFIX) :].lstrip()
    if text.endswith(SYN_SUFFIX):
        text = text[: -len(SYN_SUFFIX)].rstrip()
    return text.strip()


def _digit_count(value: str) -> int:
    """Number of digit characters in ``value``."""
    return sum(character.isdigit() for character in value)


def mask_pii(value: Any) -> tuple[str, int]:
    """Replace emails, phone-like digit runs and explicit user IDs.

    Returns ``(masked_text, number_of_substitutions)``. SAP identifiers such as
    ``F5 201``, ``SU53``, ``DEVK900123`` and company code ``4100`` are left alone.
    """
    if value is None:
        return "", 0
    text = str(value)
    masked = 0

    text, count = _EMAIL_RE.subn(EMAIL_TOKEN, text)
    masked += count

    phones = 0

    def _phone(match: re.Match[str]) -> str:
        # Separator-tolerant matching can swallow adjacent short numbers, so re-check
        # the digit count on the actual match before masking.
        nonlocal phones
        if _digit_count(match.group(0)) < 8:
            return match.group(0)
        phones += 1
        return PHONE_TOKEN

    text = _PHONE_RE.sub(_phone, text)
    masked += phones

    def _user(match: re.Match[str]) -> str:
        return f"{match.group(1)}{match.group(2)}{USER_TOKEN}"

    text, count = _USER_ID_RE.subn(_user, text)
    masked += count

    return text, masked


def incident_text(row: Mapping[str, Any]) -> str:
    """Return the canonical embedding/display text for a unified incident row.

    SYN tickets carry a short description; TRN tickets do not. When present it is
    prepended, since it names the process area the ticket belongs to.
    """
    short = clean_text(row.get("short_description"))
    description = clean_text(row.get("description"))
    if short:
        if not short.endswith((".", "!", "?", ":", ";")):
            short = f"{short}."
        return clean_text(f"{short} {description}")
    return description
