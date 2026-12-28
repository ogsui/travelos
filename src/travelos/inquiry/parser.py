"""Gateway-backed inquiry parser (task 010b).

The model returns a requirement plus, for each filled field, a confidence score
and verbatim quotes from the customer message. The parser turns those quotes into
character spans against the original message. Quotes are used instead of
model-reported offsets because the gateway redacts PII before the provider sees
the text, which can change offsets; a verbatim quote still identifies the source
unambiguously and is easy for a reviewer to check.

No field is saved without evidence. A field the model fills without a quote is a
silent assumption and raises ``SilentAssumptionError``; a quote that does not
occur in the message raises ``RequirementParseError``. Neither case is repaired
automatically: a model that invented support cannot be trusted to self-correct,
so a human reviews it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Final, NoReturn, cast
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session

from travelos.core.clock import Clock, SystemClock
from travelos.inquiry.errors import RequirementParseError, SilentAssumptionError
from travelos.inquiry.requirement import ParsedRequirement, Requirement, SourceSpan
from travelos.llm.gateway import LLMGateway
from travelos.llm.types import DataClass, LLMResult

PROMPT_NAME: Final = "inquiry_parser"
LANGUAGE_HINTS: Final[frozenset[str]] = frozenset({"en", "hi", "hinglish", "unknown"})

_OUTPUT_KEYS: Final[frozenset[str]] = frozenset(
    {"requirement", "confidence", "sources", "ambiguous_fields"}
)
_LIST_FIELDS: Final[frozenset[str]] = frozenset(
    {"destinations", "children_ages", "preferences", "special_needs"}
)


@dataclass(frozen=True, slots=True)
class ParseOutcome:
    """A parsed requirement plus the provenance needed for audit and eval."""

    parsed: ParsedRequirement
    prompt_name: str
    prompt_version: int
    provider: str
    model: str
    call_id: UUID | None


class InquiryParser:
    """Run the versioned parser prompt through the one LLM gateway."""

    def __init__(
        self,
        gateway: LLMGateway,
        *,
        prompt_name: str = PROMPT_NAME,
        version: int | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._gateway = gateway
        self._prompt_name = prompt_name
        self._version = version
        self._clock = clock or SystemClock()

    def parse(
        self,
        db: Session,
        *,
        message: str,
        channel: str,
        language_hint: str = "unknown",
        tenant_id: UUID | None = None,
        actor_id: UUID | None = None,
    ) -> ParseOutcome:
        if not message.strip():
            raise RequirementParseError("cannot parse an empty message")
        if not channel.strip():
            raise RequirementParseError("channel is required")

        result = self._gateway.complete(
            db,
            prompt_name=self._prompt_name,
            version=self._version,
            variables={
                "message": message,
                "channel": channel.strip(),
                "language_hint": _language_hint(language_hint),
                "current_date": self._clock.now().date().isoformat(),
            },
            data_class=DataClass.CUSTOMER,
            tenant_id=tenant_id,
            actor_id=actor_id,
        )
        return _outcome(result, message)


def _outcome(result: LLMResult, message: str) -> ParseOutcome:
    parsed = parse_model_output(result.parsed, message)
    return ParseOutcome(
        parsed=parsed,
        prompt_name=result.prompt_name,
        prompt_version=result.prompt_version,
        provider=result.provider,
        model=result.model,
        call_id=result.call_id,
    )


def parse_model_output(payload: object, message: str) -> ParsedRequirement:
    """Validate one model payload against the schema, evidence and quote rules.

    Public so the eval can score recorded/fake payloads without a gateway call.
    """
    if payload is None:
        raise RequirementParseError("parser returned no structured output")
    document = _as_mapping(payload, "parser output")
    unknown = sorted(set(document) - _OUTPUT_KEYS)
    if unknown:
        raise RequirementParseError(f"unexpected parser output fields: {unknown}")

    requirement = _requirement(document.get("requirement"))
    confidence = _confidence(document.get("confidence"))
    sources = _sources(document.get("sources"))
    ambiguous = _ambiguous(document.get("ambiguous_fields"))
    spans = _resolve_sources(sources, message)

    try:
        parsed = ParsedRequirement(
            requirement=requirement,
            confidence=confidence,
            spans=spans,
            ambiguous_fields=ambiguous,
        )
    except ValidationError as exc:
        raise RequirementParseError(f"parser evidence failed validation: {exc}") from exc

    missing = parsed.silent_assumptions()
    if missing:
        raise SilentAssumptionError(
            "parser filled fields without a source quote: " + ", ".join(missing)
        )
    unconfident = tuple(field for field in spans if field not in confidence)
    if unconfident:
        raise RequirementParseError(
            "parser gave evidence without confidence: " + ", ".join(unconfident)
        )
    empty = tuple(field for field in spans if not _has_value(requirement, field))
    if empty:
        raise RequirementParseError(
            "parser gave source quotes for fields without a value: " + ", ".join(empty)
        )
    problems = parsed.span_problems(message)
    if problems:
        raise RequirementParseError("; ".join(problems))
    _validate_value_evidence(requirement, sources, spans, message)
    return parsed


def _requirement(value: object) -> Requirement:
    try:
        return Requirement.model_validate(value)
    except ValidationError as exc:
        raise RequirementParseError(f"requirement failed validation: {exc}") from exc


def _confidence(value: object) -> dict[str, float]:
    mapping = _as_mapping(value, "confidence")
    scores: dict[str, float] = {}
    for field, score in mapping.items():
        if not isinstance(field, str):
            raise RequirementParseError("confidence keys must be field names")
        if isinstance(score, bool) or not isinstance(score, int | float):
            raise RequirementParseError(f"confidence for {field} must be a number")
        scores[field] = float(score)
    return scores


def _sources(value: object) -> dict[str, tuple[str, ...]]:
    mapping = _as_mapping(value, "sources")
    result: dict[str, tuple[str, ...]] = {}
    for field, quotes in mapping.items():
        if not isinstance(field, str):
            raise RequirementParseError("source keys must be field names")
        result[field] = _quotes(quotes, field)
    return result


def _quotes(value: object, field: str) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        raise RequirementParseError(f"sources.{field} must be a list of quotes")
    quotes: list[str] = []
    for quote in value:
        if not isinstance(quote, str) or not quote.strip():
            raise RequirementParseError(f"sources.{field} contains an empty quote")
        quotes.append(quote)
    if not quotes:
        raise RequirementParseError(f"sources.{field} must contain at least one quote")
    return tuple(quotes)


def _ambiguous(value: object) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        raise RequirementParseError("ambiguous_fields must be a list")
    fields: list[str] = []
    for field in value:
        if not isinstance(field, str):
            raise RequirementParseError("ambiguous_fields must contain field names")
        fields.append(field)
    return tuple(fields)


def _resolve_sources(
    sources: Mapping[str, tuple[str, ...]], message: str
) -> dict[str, tuple[SourceSpan, ...]]:
    spans: dict[str, tuple[SourceSpan, ...]] = {}
    for field, quotes in sources.items():
        resolved: list[SourceSpan] = []
        for quote in quotes:
            span = locate_quote(quote, message)
            if span is None:
                raise RequirementParseError(
                    f"source quote for {field} does not occur in the message: {quote[:80]!r}"
                )
            resolved.append(span)
        spans[field] = tuple(resolved)
    return spans


def locate_quote(quote: str, message: str) -> SourceSpan | None:
    """Find a verbatim quote, tolerating case and whitespace differences."""

    text = quote.strip()
    if not text:
        return None
    index = message.find(text)
    if index >= 0:
        return SourceSpan(start=index, end=index + len(text))
    tokens = text.split()
    if not tokens:
        return None
    pattern = re.compile(r"\s+".join(re.escape(token) for token in tokens), re.IGNORECASE)
    match = pattern.search(message)
    if match is None:
        return None
    return SourceSpan(start=match.start(), end=match.end())


def _has_value(requirement: Requirement, field: str) -> bool:
    value = getattr(requirement, field)
    if field in _LIST_FIELDS:
        return bool(value)
    return value is not None


def _as_mapping(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise RequirementParseError(f"{label} must be a JSON object")
    return cast(Mapping[str, object], value)


def _language_hint(value: str) -> str:
    hint = value.strip().lower()
    return hint if hint in LANGUAGE_HINTS else "unknown"


_NUMBER_WORDS: Final[dict[str, int]] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "ek": 1,
    "do": 2,
    "teen": 3,
    "char": 4,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
    "chhe": 6,
    "che": 6,
    "saat": 7,
    "aath": 8,
    "nau": 9,
    "das": 10,
}

_MONTHS: Final[dict[str, int]] = {
    "jan": 1,
    "january": 1,
    "जनवरी": 1,
    "feb": 2,
    "february": 2,
    "फरवरी": 2,
    "फ़रवरी": 2,
    "mar": 3,
    "march": 3,
    "मार्च": 3,
    "apr": 4,
    "april": 4,
    "अप्रैल": 4,
    "may": 5,
    "मई": 5,
    "jun": 6,
    "june": 6,
    "जून": 6,
    "jul": 7,
    "july": 7,
    "जुलाई": 7,
    "aug": 8,
    "august": 8,
    "अगस्त": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "सितंबर": 9,
    "oct": 10,
    "october": 10,
    "अक्टूबर": 10,
    "nov": 11,
    "november": 11,
    "नवंबर": 11,
    "dec": 12,
    "december": 12,
    "दिसंबर": 12,
}

_MONEY_UNIT_FACTORS: Final[dict[str, int]] = {
    "thousand": 100_000,
    "k": 100_000,
    "lakh": 10_000_000,
    "lakhs": 10_000_000,
    "lac": 10_000_000,
    "lacs": 10_000_000,
    "crore": 1_000_000_000,
    "crores": 1_000_000_000,
    "cr": 1_000_000_000,
}

_MONEY_RE: Final = re.compile(
    r"(?P<low>\d+(?:\.\d+)?)\s*(?:-|\u2013|\u2014|\bto\b)\s*(?P<high>\d+(?:\.\d+)?)\s*"
    r"(?P<range_unit>lakhs?|lacs?|crores?|cr|thousand|k)(?![a-z])"
    r"|(?P<amount>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>lakhs?|lacs?|crores?|cr|thousand|k)(?![a-z])"
    r"|(?<![A-Za-z])(?:₹|rs\.?|inr)(?![A-Za-z])\s*"
    r"(?P<rupees>[0-9][0-9,]*(?:\.\d+)?)",
    re.IGNORECASE,
)

_PER_PERSON_RE: Final = re.compile(
    r"\bper[\s-]*(?:person|head|pax|travell?er|passenger)\b"
    r"|\beach\s+(?:person|head|pax|traveller|traveler|passenger)\b"
    r"|\beach\b",
    re.IGNORECASE,
)

_NEGATION_WORDS: Final = (
    "nahi",
    "nahin",
    "nai",
    "na",
    "no",
    "not",
    "mat",
    "नहीं",
    "नही",
    "मत",
    "ना",
)
_NEGATION_ALT: Final = "|".join(re.escape(word) for word in _NEGATION_WORDS)
_NEGATION_PREFIX_RE: Final = re.compile(
    rf"\s*(?:(?:ko|को)\s+)?(?:{_NEGATION_ALT})(?!\w)",
    re.IGNORECASE,
)
_NEGATION_SUFFIX_RE: Final = re.compile(
    rf"(?<!\w)(?:{_NEGATION_ALT})\s+(?:(?:a|an|on)\s+)?$",
    re.IGNORECASE,
)

_CITY_ALIASES: Final[dict[str, str]] = {
    "baroda": "vadodara",
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "calcutta": "kolkata",
    "cochin": "kochi",
    "madras": "chennai",
    "mysore": "mysuru",
    "new delhi": "delhi",
    "pondicherry": "puducherry",
    "poona": "pune",
    "simla": "shimla",
    "trivandrum": "thiruvananthapuram",
}
_WORD_RE: Final = re.compile(
    r"[^\W\d_](?:[^\W\d_]|[\u0300-\u036f\u0900-\u097f])*",
    re.UNICODE,
)
_ADULT_COUNT_RE: Final = re.compile(
    r"(?P<num>\d+|[A-Za-z]+)\s*(?:"
    r"adults?|people|persons?|pax|log|grown[\s-]?ups?|guests?|members?|"
    r"वयस्क[^\s,.;!?]*|लोग|व्यक्ति|आदमी)(?!\w)",
    re.IGNORECASE,
)

_ISO_DATE_RE: Final = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY_DATE_RE: Final = re.compile(
    r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"([^\W\d_](?:[^\W\d_]|[\u0300-\u036f\u0900-\u097f])*)"
    r"(?:\s+(\d{4}))?",
    re.UNICODE | re.IGNORECASE,
)
_CITY_FIELDS: Final = frozenset({"origin_city", "destinations"})
_NUMERIC_FIELDS: Final = frozenset(
    {"adults", "children_ages", "infants", "rooms", "date_flexibility_days"}
)
_TAG_FIELDS: Final = frozenset({"preferences", "special_needs"})
_DATE_FIELDS: Final = frozenset({"start_date", "end_date"})


def _validate_value_evidence(
    requirement: Requirement,
    sources: Mapping[str, tuple[str, ...]],
    spans: Mapping[str, tuple[SourceSpan, ...]],
    message: str,
) -> None:
    """Reject values that the quote only mentions but does not support.

    Span checks prove the quote exists in the message. They do not prove that
    the parsed value follows from the quote (a model can quote "Goa" and claim
    "Dubai", or quote "2 adults" and claim 9). Check the deterministic fields
    against their own quotes before saving.
    """
    for field, quotes in sources.items():
        if not _has_value(requirement, field):
            continue
        value = getattr(requirement, field)
        if field in _CITY_FIELDS:
            _check_city(field, value, spans.get(field, ()), message)
        elif field in _NUMERIC_FIELDS:
            _check_numeric(field, value, quotes)
        elif field in _DATE_FIELDS:
            if not _date_supported(value, quotes):
                _unsupported(field, value)
        elif field == "budget_paise":
            _check_budget(value, quotes, spans.get(field, ()), message)
        elif field in _TAG_FIELDS:
            _check_tags(field, value, quotes)


def _unsupported(field: str, value: object) -> NoReturn:
    raise RequirementParseError(f"{field} value {value!r} is not supported by its source quote")


def _text_items(field: str, value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Sequence) and not isinstance(value, bytes):
        return [str(item) for item in value]
    _unsupported(field, value)


def _canonical_city(city: str) -> str:
    folded = " ".join(city.strip().casefold().split())
    return _CITY_ALIASES.get(folded, folded)


def _city_terms(city: str) -> tuple[str, ...]:
    folded = " ".join(city.strip().casefold().split())
    canonical = _canonical_city(city)
    terms = {folded, canonical}
    terms.update(alias for alias, target in _CITY_ALIASES.items() if target == canonical)
    return tuple(sorted(terms, key=len, reverse=True))


def _city_occurrences(city: str, text: str, offset: int = 0) -> list[tuple[int, int]]:
    occurrences: list[tuple[int, int]] = []
    for term in _city_terms(city):
        pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
        for match in pattern.finditer(text):
            start, end = offset + match.start(), offset + match.end()
            if any(
                not (end <= old_start or start >= old_end) for old_start, old_end in occurrences
            ):
                continue
            occurrences.append((start, end))
    return occurrences


def _is_negated_at(text: str, start: int, end: int, *, ignore_negated_total: bool = False) -> bool:
    after = text[end : end + 32]
    prefix = _NEGATION_PREFIX_RE.match(after)
    if prefix is not None:
        rest = after[prefix.end() :]
        if not (ignore_negated_total and re.match(r"\s+total\b", rest, re.IGNORECASE)):
            return True
    before = text[max(0, start - 32) : start]
    return bool(_NEGATION_SUFFIX_RE.search(before))


def _explicit_city_role(text: str, start: int, end: int) -> str | None:
    before_words = [word.casefold() for word in _WORD_RE.findall(text[max(0, start - 24) : start])]
    after_words = [word.casefold() for word in _WORD_RE.findall(text[end : end + 40])]
    before = before_words[-1] if before_words else None
    after = after_words[0] if after_words else None
    roles: set[str] = set()
    if before == "from":
        roles.add("origin")
    if before in {"to", "se", "से"}:
        roles.add("destination")
    if after in {"se", "से"}:
        roles.add("origin")
    if after == "to" and len(after_words) > 1 and after_words[1] not in _MONTHS:
        roles.add("origin")
    if len(roles) == 1:
        return roles.pop()
    return None


def _city_supported(
    city: str,
    spans: tuple[SourceSpan, ...],
    message: str,
    expected_role: str,
) -> bool:
    for span in spans:
        segment = message[span.start : span.end]
        for start, end in _city_occurrences(city, segment, offset=span.start):
            if _is_negated_at(message, start, end):
                continue
            role = _explicit_city_role(message, start, end)
            if role is None or role == expected_role:
                return True
    return False


def _check_city(
    field: str,
    value: object,
    spans: tuple[SourceSpan, ...],
    message: str,
) -> None:
    expected_role = "origin" if field == "origin_city" else "destination"
    for city in _text_items(field, value):
        if not _city_supported(city, spans, message, expected_role):
            _unsupported(field, city)


def _check_numeric(field: str, value: object, quotes: tuple[str, ...]) -> None:
    candidates = _numeric_candidates(field, quotes)
    if field == "children_ages":
        if not isinstance(value, Sequence) or isinstance(value, str | bytes):
            _unsupported(field, value)
        missing = [age for age in value if age not in candidates]
        if missing:
            _unsupported(field, value)
    elif value not in candidates:
        _unsupported(field, value)


def _numeric_candidates(field: str, quotes: tuple[str, ...]) -> set[int]:
    candidates: set[int] = set()
    for quote in quotes:
        if field == "adults":
            candidates.update(_implicit_adult_counts(quote))
            for match in _ADULT_COUNT_RE.finditer(quote):
                token = match.group("num").casefold()
                if token.isdigit():
                    candidates.add(int(token))
                elif token in _NUMBER_WORDS:
                    candidates.add(_NUMBER_WORDS[token])
            continue
        for digits in re.findall(r"\d+", quote):
            candidates.add(int(digits))
        for word in re.findall(r"[A-Za-z]+", quote.casefold()):
            if word in _NUMBER_WORDS:
                candidates.add(_NUMBER_WORDS[word])
    return candidates


def _implicit_adult_counts(quote: str) -> set[int]:
    text = " ".join(quote.casefold().split())
    if "mummy papa" in text and ("hum dono" in text or re.search(r"\bdono\b", text)):
        return {4}
    if "mummy papa" in text:
        return {2}
    if "hum dono" in text or "humdon" in text:
        return {2}
    if re.search(r"\bmain\s*,?\s*(?:aur\s+)?wife\b", text):
        return {2}
    if (
        "me and my partner" in text
        or "me and my wife" in text
        or "my parents" in text
        or "my mother and father" in text
    ):
        return {2}
    return set()


def _date_supported(value: object, quotes: tuple[str, ...]) -> bool:
    if not isinstance(value, date):
        return False
    for quote in quotes:
        for match in _ISO_DATE_RE.finditer(quote):
            try:
                parsed = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                continue
            if parsed == value:
                return True
        for match in _DMY_DATE_RE.finditer(quote):
            month = _MONTHS.get(match.group(2).casefold().rstrip("."))
            if month is None:
                continue
            day = int(match.group(1))
            year_text = match.group(3)
            if year_text is not None and int(year_text) != value.year:
                continue
            try:
                date(value.year, month, day)
            except ValueError:
                continue
            if value.day == day and value.month == month:
                return True
    return False


def _has_per_person_wording(text: str) -> bool:
    for match in _PER_PERSON_RE.finditer(text):
        if not _is_negated_at(text, match.start(), match.end(), ignore_negated_total=True):
            return True
    return False


def _check_budget(
    value: object,
    quotes: tuple[str, ...],
    spans: tuple[SourceSpan, ...],
    message: str,
) -> None:
    for quote in quotes:
        if _has_per_person_wording(quote):
            raise RequirementParseError("budget_paise must be null for a per-person budget")
    for span in spans:
        context = message[max(0, span.start - 40) : min(len(message), span.end + 40)]
        if _has_per_person_wording(context):
            raise RequirementParseError("budget_paise must be null for a per-person budget")
    if not isinstance(value, int) or isinstance(value, bool):
        _unsupported("budget_paise", value)
    candidates: set[int] = set()
    for quote in quotes:
        candidates.update(_money_candidates(quote))
    if value not in candidates:
        _unsupported("budget_paise", value)


def _money_candidates(quote: str) -> set[int]:
    candidates: set[int] = set()
    for match in _MONEY_RE.finditer(quote):
        if match.group("high") is not None:
            number = match.group("high")
            unit = match.group("range_unit")
            factor = _MONEY_UNIT_FACTORS[unit.casefold()] if unit else None
        elif match.group("amount") is not None:
            number = match.group("amount")
            unit = match.group("unit")
            factor = _MONEY_UNIT_FACTORS[unit.casefold()] if unit else None
        else:
            number = match.group("rupees")
            factor = 100
        if number is None or factor is None:
            continue
        paise = _decimal_paise(number, factor)
        if paise is not None:
            candidates.add(paise)
    return candidates


def _decimal_paise(number: str, factor: int) -> int | None:
    try:
        amount = Decimal(number.replace(",", "")) * factor
    except InvalidOperation:
        return None
    if amount != amount.to_integral_value():
        return None
    return int(amount)


def _check_tags(field: str, value: object, quotes: tuple[str, ...]) -> None:
    for tag in _text_items(field, value):
        needle = tag.replace("_", " ").casefold()
        if not any(needle in quote.casefold() for quote in quotes):
            _unsupported(field, tag)
