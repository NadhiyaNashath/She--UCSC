"""Only allowlisted error metadata may enter diagnostic logs."""

from types import SimpleNamespace

import pytest
from postgrest.exceptions import APIError

from app.core.logging import safe_upstream_error_fields


@pytest.mark.parametrize("code", ["PGRST202", "PGRST301", "42501", "42702"])
def test_postgrest_code_without_retained_http_status(code):
    error = APIError({"message": "fictional-private-diagnostic", "code": code,
                      "details": "fictional-private-details", "hint": "fictional-private-hint"})
    assert safe_upstream_error_fields(error) == ("APIError", "unknown", code)


@pytest.mark.parametrize("field", ["status", "status_code", "response"])
def test_retained_http_status_is_numeric_only(field):
    error = RuntimeError("fictional-private-diagnostic")
    setattr(error, field, SimpleNamespace(status_code=401) if field == "response" else 401)
    assert safe_upstream_error_fields(error) == ("RuntimeError", "401", "unknown")


def test_postgrest_non_json_error_can_retain_numeric_status_as_code():
    error = APIError({"code": 403, "message": "fictional-private-diagnostic"})
    assert safe_upstream_error_fields(error) == ("APIError", "403", "unknown")


def test_arbitrary_metadata_and_exception_text_never_become_log_fields():
    error = RuntimeError("fictional-private-password 955501234V")
    error.code = "fictional-private-key"
    error.status = "fictional-private-pepper"
    error.status_code = 999
    error.response = SimpleNamespace(status_code=True)
    assert safe_upstream_error_fields(error) == ("RuntimeError", "unknown", "unknown")


def test_helper_does_not_stringify_exception():
    class PrivateError(Exception):
        def __str__(self):
            pytest.fail("Exception text must never be inspected by logging")

    assert safe_upstream_error_fields(PrivateError()) == ("PrivateError", "unknown", "unknown")
