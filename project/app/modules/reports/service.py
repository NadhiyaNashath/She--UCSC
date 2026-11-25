"""Owner D: pure report tools and unchanged, stateless acknowledgement stubs."""

from dataclasses import dataclass, field
import math
import re
from typing import Literal, NoReturn

from app.modules.reports.schemas import ConsentRequest, FollowupRequest, ReportRequest, ReportResponse
from app.core.countries import CountryRecord

LOCATION_GRID_KM: float = 1.0
# Versioned fixed spherical latitude-band grid. Approximately 1 km both north-
# south and east-west at each band's centre; see contract section 18.
LOCATION_GRID_VERSION = "spherical-bands-v1"
_EARTH_RADIUS_M = 6_371_008.8
_GRID_METRES = LOCATION_GRID_KM * 1000
_LATITUDE_ROWS = math.ceil(math.pi * _EARTH_RADIUS_M / _GRID_METRES)
_OUTPUT_DECIMALS = 4


@dataclass(frozen=True, slots=True)
class ReplacementCount:
    """Occurrence counts, not distinct-value counts; never retain matched values."""

    type: Literal["PHONE", "EMAIL", "ID"]
    count: int


@dataclass(frozen=True, slots=True)
class RedactionResult:
    # Even redacted narratives must not appear in debug repr/logs.
    text: str = field(repr=False)
    replacements: list[ReplacementCount]


# One-character translations preserve offsets and leave non-identifier text intact.
_DIGITS = str.maketrans({
    chr(start + digit): str(digit)
    for start in (0x0DE6, 0x0BE6) for digit in range(10)
})
_SPACE = r"[ \t\u00a0]*"
_SEP = r"[ \t\u00a0().-]*"
_EMAIL = r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+"
_NIC = rf"(?:[0-9](?:{_SPACE}[0-9]){{8}}{_SPACE}[vVxX]|[0-9](?:{_SPACE}[0-9]){{11}})"
# Domestic 0 + nine digits; international +94/94/0094 + nine digits.
# Parenthesized trunk (0) is permitted only after an international prefix.
_PHONE = rf"\(?(?:(?:\+?94|0094){_SEP}(?:\(0\){_SEP})?|0{_SEP})[1-9](?:{_SEP}[0-9]){{8}}\)?(?![@+])"
_IDENTIFIER = re.compile(
    rf"(?<![\w+])(?:(?P<EMAIL>{_EMAIL})|(?P<ID>{_NIC})|(?P<PHONE>{_PHONE}))(?!\w)"
)
_PLACEHOLDER = re.compile(r"\[(PHONE|EMAIL|ID|PERSON)_([1-9][0-9]*)\]")
_DIGIT_WORDS = dict(zip(("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"), "0123456789"))
_DIGIT_WORDS.update(oh="0", o="0")
_FILLERS = frozenset({"um", "uh", "erm"})
_SPOKEN_TOKEN = re.compile(r"\b(?:zero|oh|o|one|two|three|four|five|six|seven|eight|nine|double|triple|plus|um|uh|erm)\b", re.IGNORECASE)
_SPOKEN_GAP = re.compile(r"[\s,.?\-\u2010-\u2015]*")


def _spoken_run(run, text):
    meaningful = [token for token in run if token[0].lower() not in _FILLERS]
    if not meaningful:
        return None
    tokens = [token[0].lower() for token in meaningful]
    plus = tokens[0] == "plus"
    position = 1 if plus else 0
    digits = []
    while position < len(tokens):
        token = tokens[position]
        repeat = 1
        if token in ("double", "triple"):
            repeat = 2 if token == "double" else 3
            position += 1
            if position == len(tokens):
                return None
            token = tokens[position]
        if token not in _DIGIT_WORDS:
            return None
        digits.extend([_DIGIT_WORDS[token]] * repeat)
        if len(digits) > 13:
            return None
        position += 1
    number = "".join(digits)
    punctuated = any(re.search(r"[,.?]", text[left.end():right.start()])
                     for left, right in zip(run, run[1:]))
    # Never skip actual words across a sentence break. Only immediate pure
    # digit/repeat fragments may join, and only into a 9/10-digit phone run.
    if punctuated and (len(number) not in (9, 10) or
                       any(token[0].lower() not in {*_DIGIT_WORDS, "double", "triple"} for token in run)):
        return None
    if len(number) == 12 and not plus:
        return meaningful[0].start(), meaningful[-1].end(), "ID", number
    if len(number) == 13 and number.startswith("0094") and number[4] != "0" and not plus:
        canonical = number[2:]
    elif len(number) == 11 and number.startswith("94") and number[2] != "0":
        canonical = number
    elif len(number) == 9 and not plus:
        # Do not alias possibly truncated trunk numbers to a different complete
        # number. A bare nine-digit national form, however, can share its key.
        canonical = "incomplete:" + number if number.startswith("0") else "94" + number
    elif len(number) == 10 and not plus:
        canonical = "94" + number[1:] if number.startswith("0") else "unverified:" + number
    else:
        return None
    return meaningful[0].start(), meaningful[-1].end(), "PHONE", canonical


def _spoken_identifier_matches(text):
    """Maximal English token runs only; no partial suffix matches or I/O."""
    run = []
    for token in _SPOKEN_TOKEN.finditer(text):
        if run and not _SPOKEN_GAP.fullmatch(text[run[-1].end():token.start()]):
            candidate = _spoken_run(run, text)
            if candidate is not None:
                yield candidate
            run = []
        run.append(token)
    candidate = _spoken_run(run, text)
    if candidate is not None:
        yield candidate


def _identifier_key(kind: str, value: str) -> str:
    """Transient canonical key only, never returned, stored or logged."""
    if kind == "EMAIL":
        local, domain = value.rsplit("@", 1)
        return local + "@" + domain.lower()
    if kind == "ID":
        return re.sub(r"[ \t\u00a0]", "", value).upper()
    digits = re.sub(r"[^0-9]", "", value)
    if digits.startswith("0094"):
        digits = digits[2:]
    if digits.startswith("940"):
        digits = "94" + digits[3:]
    return "94" + digits[1:] if digits.startswith("0") else digits


def redact(text: str) -> RedactionResult:
    """Regex identifier redaction only; NOT a complete privacy clearance.

    No I/O, global input state, auth lookup or model call. Original matches and
    canonical keys exist only in this invocation's working memory. Names and
    addresses are not detected. See reporting-contract.md section 17 for limits.
    """
    if not isinstance(text, str):
        raise ValueError("redaction_text_required") from None
    normalized = text.translate(_DIGITS)
    counters = {"PHONE": 0, "EMAIL": 0, "ID": 0}
    # Reserve existing placeholder numbers so newly detected values never acquire
    # a label already present in the text. Existing labels are not evidence of PII.
    for match in _PLACEHOLDER.finditer(text):
        if match[1] in counters:
            counters[match[1]] = max(counters[match[1]], int(match[2]))
    seen: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}
    parts: list[str] = []
    offset = 0
    numeric_matches = list(_IDENTIFIER.finditer(normalized))
    candidates = [(match.start(), match.end(), match.lastgroup,
                   _identifier_key(match.lastgroup, match[0])) for match in numeric_matches]
    # Prevent word matching inside an email/ID/phone or an existing placeholder,
    # while preserving character offsets. Never build a persisted lookup map.
    protected = [*numeric_matches, *_PLACEHOLDER.finditer(normalized)]
    masked = list(normalized)
    for match in protected:
        masked[match.start():match.end()] = "!" * (match.end() - match.start())
    candidates.extend(_spoken_identifier_matches("".join(masked)))
    for start, end, kind, canonical in sorted(candidates):
        key = (kind, canonical)
        if key not in seen:
            counters[kind] += 1
            seen[key] = f"[{kind}_{counters[kind]}]"
        parts.extend((text[offset:start], seen[key]))
        counts[kind] = counts.get(kind, 0) + 1
        offset = end
    parts.append(text[offset:])
    return RedactionResult("".join(parts), [ReplacementCount(kind, count) for kind, count in counts.items()])


def redact_names_with_model_pending(text: str) -> NoReturn:
    """Fail closed: name/address strategy must be approved before prepare opens.

    Deliberately not a pass-through and never calls a model. Do not route raw
    names to the language classifier/translator as a substitute for this step.
    """
    raise NotImplementedError("name_redaction_not_implemented") from None


def coarsen(lat: float, lng: float) -> tuple[float, float]:
    """Pure fixed-grid centre, never a raw-coordinate pass-through.

    Cell edges are half-open, north pole belongs to the last row, +180 wraps to
    -180, and longitude at either exact pole is canonicalized to zero. Nearby
    points across an edge can occupy different cells. Not a navigation tool.
    A point already at the returned centre can numerically equal that centre;
    this is quantization, not a promise that outputs always differ from inputs.
    """
    # Manual validation avoids Pydantic errors retaining raw coordinate inputs.
    # Reject booleans, strings, NaN/Infinity and custom numeric conversion hooks.
    # Check bounds before float conversion so oversized integers cannot overflow.
    if type(lat) not in (int, float) or type(lng) not in (int, float):
        raise ValueError("invalid_coordinates") from None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValueError("invalid_coordinates") from None
    row = min(_LATITUDE_ROWS - 1, math.floor((lat + 90) / 180 * _LATITUDE_ROWS))
    centre_lat = -90 + (row + 0.5) * 180 / _LATITUDE_ROWS
    columns = max(1, round(2 * math.pi * _EARTH_RADIUS_M * math.cos(math.radians(centre_lat)) / _GRID_METRES))
    longitude = 0.0 if abs(lat) == 90 else (-180.0 if lng == 180 else lng)
    column = min(columns - 1, math.floor((longitude + 180) / 360 * columns))
    centre_lng = -180 + (column + 0.5) * 360 / columns
    return round(centre_lat, _OUTPUT_DECIMALS), round(centre_lng, _OUTPUT_DECIMALS)


def get_district_centre(country: CountryRecord, district_id: str) -> tuple[float, float]:
    """Pure lookup of a configured public district centre, never device location.

    Caller loads config separately. Missing IDs never use a map/GPS fallback.
    This does not convert a district-only report into a coordinate report.
    """
    if not isinstance(country, CountryRecord) or not isinstance(district_id, str):
        raise ValueError("district_not_configured") from None
    if not 1 <= len(district_id) <= 64 or district_id not in country.districts:
        raise ValueError("district_not_configured") from None
    centre = country.districts[district_id].centre
    # Validate even a trusted in-memory config modified after loading; do not
    # raise a validation exception containing its values. Public centres are
    # config data, not raw report coordinates, and are rounded for display only.
    if type(centre.lat) not in (int, float) or type(centre.lng) not in (int, float):
        raise ValueError("invalid_district_configuration") from None
    if not (-90 <= centre.lat <= 90 and -180 <= centre.lng <= 180):
        raise ValueError("invalid_district_configuration") from None
    return round(centre.lat, _OUTPUT_DECIMALS), round(centre.lng, _OUTPUT_DECIMALS)


def intake(payload: ReportRequest) -> ReportResponse:
    return ReportResponse(id="stub-report", country=payload.country, region=payload.region, status="stub_received")


def followup(report_id: str, payload: FollowupRequest) -> ReportResponse:
    return ReportResponse(id=report_id, country=payload.country, region=payload.region, status="stub_followup_received")


def consent(report_id: str, payload: ConsentRequest) -> ReportResponse:
    return ReportResponse(id=report_id, country=payload.country, region=payload.region, status="stub_consent_received")
