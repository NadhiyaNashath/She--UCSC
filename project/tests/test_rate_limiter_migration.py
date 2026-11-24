"""Guard the RPC contract and the SQL ambiguity found by the live diagnostic."""

from pathlib import Path
import re


SQL = (Path(__file__).resolve().parents[1] / "app/db/migrations/001_profiles.sql").read_text(encoding="utf-8")
FUNCTION = re.search(
    r"create or replace function public\.consume_signup_attempt\((.*?)\)(.*?)as \$\$(.*?)\$\$;",
    SQL, re.DOTALL | re.IGNORECASE,
)


def test_rate_limit_rpc_preserves_named_arguments_and_invoker_permissions():
    assert FUNCTION is not None
    assert FUNCTION.group(1) == "ip_hash text, max_attempts integer"
    assert "security invoker" in FUNCTION.group(2).lower()
    assert "set search_path = ''" in FUNCTION.group(2).lower()


def test_conflict_target_uses_named_primary_key_not_ambiguous_parameter():
    assert FUNCTION is not None
    body = re.sub(r"--[^\n]*", "", FUNCTION.group(3)).lower()
    assert re.search(r"on conflict on constraint signup_rate_limits_pkey\s+do nothing", body)
    assert not re.search(r"on conflict\s*\(", body)


def test_ip_hash_expressions_are_qualified_or_positional():
    assert FUNCTION is not None
    body = re.sub(r"--[^\n]*", "", FUNCTION.group(3)).lower()
    # INSERT target-column names cannot be alias-qualified and are not expressions.
    body, count = re.subn(
        r"insert into public\.signup_rate_limits as limits\s*\(\s*ip_hash\s*\)",
        "insert_target", body,
    )
    assert count == 1
    assert not re.search(r"(?<!limits\.)\bip_hash\b", body)
    assert len(re.findall(r"where limits\.ip_hash = \$1", body)) == 2
    assert "values ($1)" in body
