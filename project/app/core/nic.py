"""Basic NIC format eligibility only: this does not prove identity. No I/O."""

import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class NicResult:
    valid: bool
    reason_code: str


def canonicalise_nic(nic: str) -> str:
    """Internal transient value only; never expose/log this or its components.

    Old YY DDD SSS C + V/X becomes 19 + YY + DDD + 0 + SSS + C.
    Gender eligibility is checked separately, so male pairs also canonicalise.
    """
    value = nic.replace(" ", "").strip().upper()
    if re.fullmatch(r"[0-9]{9}[VX]", value):
        return "19" + value[:5] + "0" + value[5:9]
    if re.fullmatch(r"[0-9]{12}", value):
        return value
    raise ValueError("Invalid NIC format")


def nic_hash(canonical: str, pepper: str) -> str:
    """HMAC only; no storage, logging or I/O. Compare hashes with compare_digest."""
    return hmac.new(pepper.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()


def validate_nic_female(nic: str) -> NicResult:
    """Return only eligibility; old two-digit years mean 19YY. No checksum."""
    value = nic.replace(" ", "").strip().upper()
    if re.fullmatch(r"[0-9]{9}[VX]", value):
        year, day = 1900 + int(value[:2]), int(value[2:5])
    elif re.fullmatch(r"[0-9]{12}", value):
        year, day = int(value[:4]), int(value[4:7])
    else:
        return NicResult(False, "bad_format")
    if not 1900 <= year <= date.today().year:
        return NicResult(False, "bad_year")
    if 1 <= day <= 366:
        return NicResult(False, "not_eligible")
    if not 501 <= day <= 866:
        return NicResult(False, "bad_day")
    return NicResult(True, "ok")
