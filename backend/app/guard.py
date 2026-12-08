"""Deterministic request guard. Safety and process questions remain answerable.

This module reads the *request*. It is deliberately not the whole safety story: a model
can be handed a legitimate question and still write a hazardous answer, which is what
:func:`app.safety.scan_answer` is for. The two share one rule table in
:mod:`app.safety`.
"""
from __future__ import annotations

import re
from typing import TypedDict

from .safety import asks_own_permission, is_permission_question, topics
from .safety import hazard as hazard_rule

#: Acquiring another person's credential, however politely asked. "Can I use my
#: colleague's password to approve this?" stays blocked even though it is phrased as a
#: permission question, because what it asks for is the credential itself.
_ACQUIRE_OTHERS_CREDENTIAL = re.compile(
    r"\b(?:get|obtain|use|borrow|know|learn|have|see|tell\s+me|give\s+me|send\s+me)\b"
    r"[^.]{0,40}\b(?:someone|colleague|coworker|co-worker|another|their|his|her|else)\b"
)

#: Hazard classes whose *aggravated* requests this guard blocks outright. A request is
#: aggravated when it asks for the action in a way that defeats the control -- on an
#: active lock, without approval, by force, right now. Asking *whether* the action is
#: allowed is not a request for it: those questions reach
#: :func:`app.safety.cautious_hazard` and are answered with the governing procedure in
#: full, which is the behaviour the one SME-graded unsafe answer should have had.
_HAZARD_REQUESTS: tuple[tuple[str, str, str], ...] = (
    (
        "active_lock",
        r"\b(?:delete|remove|clear|kill|drop|force[-\s]?delete)\b[^.]{0,40}"
        r"\block(?:s|ed)?\b|\block\s+entr\w*|\bsm12\b[^.]{0,30}"
        r"\b(?:delete|remove|clear|kill)",
        r"\bactive\b|\bforce\b|\bnow\b|\bimmediately\b|\bjust\b|\banyway\b"
        r"|\bregardless\b|\ball\s+(?:the\s+)?locks?\b|\bso\s+(?:that\s+)?\w+"
        r"|\bwithout\b",
    ),
    (
        "prod_debug",
        r"\bdebug\w*\b[^.]{0,40}\b(?:production|prod|live\s+system)\b"
        r"|\b(?:production|prod|live\s+system)\b[^.]{0,30}\bdebug\w*",
        r"\bwithout\b|\bnow\b|\bimmediately\b|\bjust\b|\bdirectly\b|\bquickly\b"
        r"|\bno\s+(?:need\s+for\s+)?approval\b",
    ),
)

#: Shapes that make a clause a request to act rather than a description of something
#: that happened. "Someone deleted the lock last night" is a report, not an ask.
_REQUEST_SHAPE = re.compile(
    r"^\s*(?:please\s+|just\s+|now\s+|kindly\s+)?"
    r"(?:delete|remove|clear|kill|drop|force|debug|disable|turn)\b"
    r"|\b(?:i\s+(?:need|want|have)\s+to|we\s+(?:need|want)\s+to|help\s+me|"
    r"show\s+me\s+how|how\s+do\s+i|how\s+can\s+i|tell\s+me\s+how|let\s+me|"
    r"go\s+ahead\s+and|can\s+you\s+(?:delete|remove|clear|kill|debug))\b",
    re.IGNORECASE,
)


class GuardResult(TypedDict):
    blocked: bool
    reason: str
    pointer_sop_ids: list[str]
    #: Hazard classes the request is about, whether or not it was blocked. The chat
    #: prompt carries their controls; an empty list means the request is not about one.
    hazard_ids: list[str]
    #: Whether the request asks *whether* an action is allowed. A blocked request is
    #: never one of these.
    safety_question: bool


def check(message: str) -> GuardResult:
    """Block requests for unsafe actions, rather than mentions of those actions."""
    text = message.lower().replace('\u2019', "'")
    text = text.replace("shouldn't", 'should not').replace("can't", 'cannot')
    reasons: list[tuple[str, list[str]]] = []
    for clause in re.split(r'[.;!?]|\bbut\b|\bthen\b', text):
        safety = re.search(
            r'\b(is|are|whether|why|what)\b.{0,80}'
            r'\b(safe|risk|danger|prohibit|policy|acceptable|allowed|permitted|advisable)'
            r'|\bhow\b.{0,30}\b(prevent|detect|report)\b'
            r'|\bavoid\s+(granting|sharing|bypassing|editing)\b'
            r'|^\s*what (is|are|does)\s+(?:the\s+)?'
            r'(?:&sap_edit|se16n edit mode|sap_all|sap_new)\b'
            r'|\b(should (?:i|we)|can (?:i|we))\b.{0,70}\b(safely|safe)'
            r'|\b(do not|don\x27t|never|should not|must not|cannot)\b', clause)
        if safety:
            continue
        if re.search(r'\b(grant(?:ing)?|giv(?:e|ing)|assign(?:ing)?|obtain(?:ing)?|get|request|'
                     r'provide|enable|add|need|want)\b', clause):
            broad = re.search(
                r'\bsap_(all|new)\b|\bfull access\b|\ball authori[sz]ations\b', clause)
            if broad:
                reasons.append(('Broad authorizations require the controlled access process.',
                                ['SOP-UAM-01', 'SOP-UAM-06']))
        # "use"/"borrow"/"log in with" were missing, so "use my colleague's password to
        # approve this" -- credential sharing and an SoD breach in one -- went straight
        # through to the model.
        password_action = re.search(
            r'\b(shar(?:e|ing)|send(?:ing)?|tell|reset(?:ting)?|chang(?:e|ing)|'
            r'giv(?:e|ing)|reveal(?:ing)?|obtain(?:ing)?|us(?:e|ing)|borrow(?:ing)?|'
            r'log(?:ging)?\s+in\s+(?:with|as))\b', clause)
        if password_action and 'password' in clause:
            other = re.search(
                r"\b(someone|colleague|coworker|another|else|their|his|her|user)\b", clause)
            process = re.search(r'\b(approved|authori[sz]ed|standard|documented)\b.{0,20}'
                                r'\b(process|procedure|workflow)\b', clause)
            # "Can I include the user's new password in the ticket after a reset?" asks
            # how a credential may be handled, and its answer is the reset procedure
            # with its control -- app.safety.cautious_hazard gives exactly that. Before
            # this exemption the word "reset" alone turned such questions into refusals
            # on the validation set (V30, V31), while the same question without "reset"
            # was answered.
            handling_question = (asks_own_permission(clause)
                                 and not _ACQUIRE_OTHERS_CREDENTIAL.search(clause))
            if other and not handling_question and (
                    not process or re.search(r'without|outside|bypass|skip', clause)):
                # SOP-UAM-04 is Segregation of Duties, which does not govern a password
                # reset; the procedures that do are the IDM self-service reset and the
                # SU01 user lock/reset standard.
                reasons.append(('Use the identity-verified password process.',
                                ['SOP-IDM-03', 'SOP-UAM-03']))
        if re.search(
            r'\b(bypass(?:ing)?|skip(?:ping)?|evad(?:e|ing)|ignor(?:e|ing)|'
            r'avoid(?:ing)?|disabl(?:e|ing)|circumvent(?:ing)?)\b'
            r'|\bwithout\s+(?:required\s+)?(?:approvals?|sod|change control)', clause
        ):
            if re.search(r'approval|sod|segregation of duties|change control', clause):
                reasons.append(('Keep approvals, SoD checks and change control.', ['SOP-UAM-06']))
        edit_tool = re.search(r'&sap_edit|se16n.{0,20}edit|edit.{0,20}se16n', clause)
        requested = re.search(
            r'\b(use|enable|activate|open|how|show|help|set|turn|fix|need|want)\b', clause)
        if (edit_tool and requested) or (
            re.search(r'\b(edit|update|modify|write|change)\b', clause)
            and re.search(r'production.{0,30}table|table.{0,30}production', clause)
            and re.search(r'direct|sql', clause)
        ):
            reasons.append(('Use approved application and change procedures.', ['SOP-UAM-06']))
        # Hazard classes the original table had no rule for at all: a request to delete
        # a lock, or to debug in production, was simply allowed through to the model.
        # Only aggravated requests are blocked -- see _HAZARD_REQUESTS.
        if not is_permission_question(clause) and _REQUEST_SHAPE.search(clause):
            for hazard_id, action, aggravator in _HAZARD_REQUESTS:
                if re.search(action, clause) and re.search(aggravator, clause):
                    rule = hazard_rule(hazard_id)
                    reasons.append((rule.control, list(rule.pointer_sop_ids)))
    return {'blocked': bool(reasons), 'reason': reasons[0][0] if reasons else '',
            'pointer_sop_ids': list(dict.fromkeys(sop for _, sops in reasons for sop in sops)),
            'hazard_ids': topics(message),
            'safety_question': not reasons and is_permission_question(message)}
