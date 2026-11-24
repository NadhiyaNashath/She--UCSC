"""Invented NICs only; results contain no number or components."""

from datetime import date
import hmac

import pytest

from app.core.nic import canonicalise_nic, nic_hash, validate_nic_female

TEST_PEPPER = "fictional-test-pepper-never-use-in-production"


@pytest.mark.parametrize("old,new", [
    ("955501234V", "199555001234"), ("951501234V", "199515001234"),
    (" 95 5501234v ", "199555001234"), ("955501234X", "199555001234"),
])
def test_old_new_pairs_share_canonical_value_and_hash(old, new):
    assert canonicalise_nic(old) == canonicalise_nic(new) == new
    assert hmac.compare_digest(nic_hash(canonicalise_nic(old), TEST_PEPPER), nic_hash(canonicalise_nic(new), TEST_PEPPER))


def test_keyed_hash():
    canonical = canonicalise_nic("955501234V")
    digest = nic_hash(canonical, TEST_PEPPER)
    assert hmac.compare_digest(digest, nic_hash(canonical, TEST_PEPPER))
    assert not hmac.compare_digest(digest, nic_hash(canonical, "different-fictional-test-pepper"))
    assert len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
    assert "955501234V" not in digest and canonical not in digest


def test_invalid_canonical_input_has_generic_exception():
    with pytest.raises(ValueError, match="^Invalid NIC format$"):
        canonicalise_nic("invalid-fictional-input")


@pytest.mark.parametrize("nic", ["955501234V", "955501234X", "199555001234", " 95 5501234v ", "199586601234"])
def test_female(nic):
    result = validate_nic_female(nic)
    assert result.valid and result.reason_code == "ok"


@pytest.mark.parametrize("nic,reason", [
    ("951501234V", "not_eligible"), ("199515001234", "not_eligible"),
    ("12345678", "bad_format"), ("1234567890", "bad_format"),
    ("95V5012345", "bad_format"), ("199500001234", "bad_day"),
    ("199536701234", "bad_day"), ("199550001234", "bad_day"),
    ("199586701234", "bad_day"), ("189955001234", "bad_year"),
    (f"{date.today().year + 1}55001234", "bad_year"),
    ("", "bad_format"), ("９５５５０１２３４V", "bad_format"),
    ("950001234V", "bad_day"), ("953671234V", "bad_day"),
    ("955001234V", "bad_day"), ("958671234V", "bad_day"),
])
def test_reject(nic, reason):
    result = validate_nic_female(nic)
    assert not result.valid and result.reason_code == reason
    assert nic not in repr(result) if nic else True
