"""RLS bypass alone does not grant backend access to auth provisioning tables."""

from pathlib import Path


def test_fresh_and_existing_databases_grant_backend_table_access():
    directory = Path(__file__).resolve().parents[1] / "app/db/migrations"
    profiles = (directory / "001_profiles.sql").read_text(encoding="utf-8").lower()
    registry = (directory / "002_nic_registry.sql").read_text(encoding="utf-8").lower()
    repair = (directory / "003_auth_service_role_permissions.sql").read_text(encoding="utf-8").lower()
    assert "grant select, insert, update, delete on public.profiles to service_role;" in profiles
    assert "grant select, insert, update, delete on public.nic_registry to service_role;" in registry
    assert "grant usage on schema public to service_role;" in repair
    assert "grant select, insert, update, delete on table public.profiles, public.nic_registry to service_role;" in repair
    assert "revoke all on table public.nic_registry from public, anon, authenticated;" in repair
    assert "disable row level security" not in repair and "create policy" not in repair
