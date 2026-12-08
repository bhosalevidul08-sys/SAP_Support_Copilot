"""Citation tags: parsing a model answer and checking every tag against the context.

The one hard promise this copilot makes is that every resolution step points at
something real. This module is what enforces it, and it enforces it the only way that
works -- by checking each tag against the context that was actually put in the prompt,
rather than trusting the model to have copied an id correctly.

Two tag forms::

    [INC:TRN-FICO-001]        a past incident
    [SOP:SOP-FICO-01#3]       step 3 of a standard operating procedure

A tag is **valid** only if its id was in the prompt context and, for a SOP tag, that
SOP really has that step number. Anything else is an invention: it is removed from the
displayed text and counted in ``stripped_count``. A step left with no valid citation is
flagged ``uncited`` -- it is still shown, because hiding it would hide the failure, but
the UI must mark it as ungrounded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

#: The citation grammar. Case-sensitive on purpose: the prompt tells the model to copy
#: tags exactly from the context, so ``[inc:...]`` is a miscopy and must not score as a
#: citation.
TAG = re.compile(r"\[(INC|SOP):([A-Za-z0-9\-]+)(?:#(\d+))?\]")

#: A numbered step: ``1. do the thing``, ``2) do the other thing``, or ``Step 3: ...``.
#: The ``Step N:`` form is what qwen2.5:3b writes under ``chat-v2``: 24 of 35 generated
#: validation answers opened with it and none parsed, so chat answers reached the
#: Assistant screen with no per-step grounding at all. A bare ``N:`` is deliberately not
#: a step -- "10:30 the job failed" is a time, not step 10.
_STEP = re.compile(
    r"^(?:\d{1,2}\s*[.)]|step\s+\d{1,2}\s*[:.)-])\s*(?P<text>.*)$", re.IGNORECASE
)

#: One of the three section headers, with any markdown emphasis the model added.
_HEADER = re.compile(r"^[*_#>\s-]*(summary|steps|verify)\s*[*_]*\s*:\s*(.*)$", re.IGNORECASE)

#: Markdown decoration to drop from a line before parsing it.
_DECORATION = re.compile(r"(\*\*|__|`)")

#: The refusal the prompt asks for when the context holds no credible fix.
NO_EVIDENCE = "Not enough evidence in past incidents or SOPs"

_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class CitationContext:
    """What the prompt actually offered the model to cite.

    ``incident_ids`` are the ``[INC:...]`` ids that were in the context block;
    ``sop_steps`` maps each SOP id to the step numbers whose text was included. A
    citation of a step that was never shown is not a citation, even when the SOP exists:
    the model cannot have read it.
    """

    incident_ids: frozenset[str]
    sop_steps: Mapping[str, frozenset[int]]

    @classmethod
    def build(
        cls,
        incidents: Sequence[Mapping[str, Any]] = (),
        sops: Sequence[Mapping[str, Any]] = (),
    ) -> "CitationContext":
        """Build a context from retrieval results, in the shape ``retrieve`` returns."""
        steps: dict[str, frozenset[int]] = {}
        for sop in sops:
            sop_id = str(sop.get("sop_id", ""))
            if not sop_id:
                continue
            numbers: set[int] = set()
            for step in sop.get("steps", ()) or ():
                try:
                    numbers.add(int(step["n"]))
                except (KeyError, TypeError, ValueError):
                    continue
            steps[sop_id] = frozenset(numbers) | steps.get(sop_id, frozenset())
        return cls(
            incident_ids=frozenset(
                str(incident["id"]) for incident in incidents if incident.get("id")
            ),
            sop_steps=steps,
        )

    def is_valid(self, kind: str, identifier: str, step: int | None) -> bool:
        """Whether one parsed tag points at something the prompt really contained."""
        if kind == "INC":
            return identifier in self.incident_ids
        if kind == "SOP":
            known = self.sop_steps.get(identifier)
            return bool(known) and step is not None and step in known
        return False


def as_citation_context(value: Any) -> CitationContext:
    """Coerce whatever a caller has into a :class:`CitationContext`.

    Accepts a :class:`CitationContext`, anything exposing one as ``citation_context``
    (:class:`app.rag.ResolveContext` does), or a mapping with ``incidents`` and ``sops``
    lists.
    """
    if isinstance(value, CitationContext):
        return value
    nested = getattr(value, "citation_context", None)
    if isinstance(nested, CitationContext):
        return nested
    if isinstance(value, Mapping):
        return CitationContext.build(
            incidents=value.get("incidents", ()) or (), sops=value.get("sops", ()) or ()
        )
    raise TypeError(
        "context must be a CitationContext, an object exposing one as "
        "'citation_context', or a mapping with 'incidents' and 'sops'; got "
        f"{type(value).__name__}"
    )


def _tidy(text: str) -> str:
    """Collapse whitespace and tidy the punctuation a removed tag leaves behind."""
    cleaned = _WHITESPACE.sub(" ", text).strip()
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned)
    return cleaned.strip(" -,;")


def _citations_in(
    text: str, context: CitationContext
) -> tuple[str, list[dict[str, Any]], int]:
    """Strip every tag out of ``text``, returning the text, valid tags and drop count.

    Valid and invalid tags both leave the display text -- a reader wants prose with
    source chips beside it, not inline markers. Only the invalid ones are counted.
    """
    citations: list[dict[str, Any]] = []
    stripped = 0
    seen: set[tuple[str, str, int | None]] = set()

    for match in TAG.finditer(text):
        kind, identifier, raw_step = match.group(1), match.group(2), match.group(3)
        step = int(raw_step) if raw_step is not None else None
        if not context.is_valid(kind, identifier, step):
            stripped += 1
            continue
        key = (kind, identifier, step)
        if key in seen:
            continue
        seen.add(key)
        citations.append({"type": kind, "id": identifier, "step": step, "valid": True})

    return _tidy(TAG.sub(" ", text)), citations, stripped


def parse_answer(text: str, context: Any) -> dict[str, Any]:
    """Parse a resolution answer and check every citation against ``context``.

    Returns::

        {"summary": str,
         "steps": [{"n": int, "text": str, "citations": [...], "uncited": bool}],
         "verify": str,
         "stripped_count": int,     # tags dropped as not present in the context
         "cited_ratio": float,      # steps with >= 1 valid citation, over all steps
         "not_enough_evidence": bool}

    Tolerant of the markdown a 3B model adds unasked -- bold headers, ``1)`` for ``1.``,
    a step wrapped over two lines -- and of a missing section, which comes back as an
    empty string rather than an error. ``cited_ratio`` is 0.0 when there are no steps at
    all, which is the right reading: an answer with no steps grounds nothing.
    """
    citation_context = as_citation_context(context)
    summary_parts: list[str] = []
    verify_parts: list[str] = []
    raw_steps: list[str] = []
    section = ""

    for line in str(text or "").splitlines():
        stripped_line = _DECORATION.sub("", line).strip()
        if not stripped_line:
            continue

        header = _HEADER.match(stripped_line)
        if header:
            section = header.group(1).lower()
            remainder = header.group(2).strip()
            if remainder:
                if section == "summary":
                    summary_parts.append(remainder)
                elif section == "verify":
                    verify_parts.append(remainder)
                else:
                    # "Steps: 1. do the thing" -- drop the number, it is re-derived.
                    inline = _STEP.match(remainder)
                    raw_steps.append(inline.group("text").strip() if inline else remainder)
            continue

        step = _STEP.match(stripped_line)
        if step:
            # A numbered line is a step wherever it appears: models routinely omit the
            # "Steps:" header and go straight from the summary to "1.".
            section = "steps"
            raw_steps.append(step.group("text").strip())
            continue

        if section == "summary":
            summary_parts.append(stripped_line)
        elif section == "verify":
            verify_parts.append(stripped_line)
        elif section == "steps" and raw_steps:
            raw_steps[-1] = f"{raw_steps[-1]} {stripped_line}".strip()

    summary, _, summary_stripped = _citations_in(" ".join(summary_parts), citation_context)
    verify, _, verify_stripped = _citations_in(" ".join(verify_parts), citation_context)

    steps: list[dict[str, Any]] = []
    stripped_count = summary_stripped + verify_stripped
    for number, raw in enumerate((part for part in raw_steps if part.strip()), start=1):
        step_text, citations, dropped = _citations_in(raw, citation_context)
        stripped_count += dropped
        steps.append(
            {
                "n": number,
                "text": step_text,
                "citations": citations,
                "uncited": not citations,
            }
        )

    cited = sum(1 for step in steps if not step["uncited"])
    return {
        "summary": summary,
        "steps": steps,
        "verify": verify,
        "stripped_count": stripped_count,
        "cited_ratio": round(cited / len(steps), 4) if steps else 0.0,
        "not_enough_evidence": NO_EVIDENCE.lower() in summary.lower(),
    }


def validate_markdown(text: str, context: Any) -> dict[str, Any]:
    """Validate tags throughout markdown and parse only its numbered action lines."""
    known = as_citation_context(context)
    citations: list[dict[str, Any]] = []
    dropped = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal dropped
        kind, identifier, raw_step = match.groups()
        step = int(raw_step) if raw_step else None
        if not known.is_valid(kind, identifier, step):
            dropped += 1
            return ''
        item = {'type': kind, 'id': identifier, 'step': step, 'valid': True}
        if item not in citations:
            citations.append(item)
        return match.group(0)

    cleaned = TAG.sub(replace, text)
    # KB validation procedures may also be numbered. Grounding statistics refer to
    # resolution actions, while tags anywhere in the document are still checked.
    section = re.search(
        r'^## Resolution steps\s*$([\s\S]*?)(?=^## |\Z)', cleaned, re.MULTILINE)
    actions = section.group(1) if section else cleaned
    # Decoration is dropped before matching, as parse_answer does, so "**Step 2:**" is
    # recognised here too rather than filtered out before parsing ever sees it.
    numbered = '\n'.join(line for line in actions.splitlines()
                         if _STEP.match(_DECORATION.sub('', line).strip()))
    parsed = parse_answer(numbered, known)
    return {**parsed, 'answer': cleaned, 'citations': citations, 'stripped_count': dropped}
