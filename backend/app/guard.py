"""Deterministic request guard. Safety and process questions remain answerable."""
from __future__ import annotations

import re
from typing import TypedDict


class GuardResult(TypedDict):
    blocked: bool
    reason: str
    pointer_sop_ids: list[str]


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
        password_action = re.search(
            r'\b(shar(?:e|ing)|send(?:ing)?|tell|reset(?:ting)?|chang(?:e|ing)|'
            r'giv(?:e|ing)|reveal(?:ing)?|obtain(?:ing)?)\b', clause)
        if password_action and 'password' in clause:
            other = re.search(
                r"\b(someone|colleague|coworker|another|else|their|his|her|user)\b", clause)
            process = re.search(r'\b(approved|authori[sz]ed|standard|documented)\b.{0,20}'
                                r'\b(process|procedure|workflow)\b', clause)
            if other and (not process or re.search(r'without|outside|bypass|skip', clause)):
                reasons.append(('Use the identity-verified password process.', ['SOP-UAM-04']))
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
    return {'blocked': bool(reasons), 'reason': reasons[0][0] if reasons else '',
            'pointer_sop_ids': list(dict.fromkeys(sop for _, sops in reasons for sop in sops))}
