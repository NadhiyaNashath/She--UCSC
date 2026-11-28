"""Explicit fictional hashing secret for tests; never a production fallback."""

import pytest


@pytest.fixture(autouse=True)
def test_nic_pepper(monkeypatch):
    monkeypatch.setenv("NIC_HASH_PEPPER", "fictional-test-pepper-never-use-in-production")
    monkeypatch.setenv("REPORT_OWNER_PEPPER", "fictional-report-owner-pepper-not-for-production")
    monkeypatch.setenv("REPORT_PURGE_ENABLED", "false")
    monkeypatch.setenv("REPORT_INTEGRITY_ENABLED", "false")
