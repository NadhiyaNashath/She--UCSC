"""Migration 019: the pending analysis row is created with its report, so the stale sweep can recover a lost job.

The behaviour itself is checked against a database by tests/report_analysis_queue_smoke.sql.
"""

import re
from pathlib import Path

MIGRATIONS = Path(__file__).parents[1] / "app/db/migrations"
SQL = (MIGRATIONS / "019_durable_report_analysis.sql").read_text(encoding="utf-8")


def compact(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_a_trigger_queues_the_analysis_in_the_report_transaction():
    sql = compact(SQL)
    assert "create trigger reports_queue_analysis after insert on public.reports" in sql
    assert "for each row execute function public.queue_report_analysis()" in sql
    assert "if new.status = 'received' then" in sql
    assert ("insert into public.report_analyses (report_id, country, region) "
            "values (new.id, new.country, new.region) on conflict on constraint report_analyses_pkey do nothing") in sql


def test_the_trigger_function_is_locked_down():
    sql = compact(SQL)
    assert "security definer set search_path = ''" in sql
    assert "revoke all on function public.queue_report_analysis() from public, anon, authenticated" in sql
    assert sql.strip().startswith("--") and "begin;" in sql and sql.rstrip().endswith("commit;")


def test_backfill_is_limited_to_recent_unstarted_reports():
    sql = compact(SQL)
    assert "r.status = 'received'" in sql
    assert "r.received_at > now() - interval '7 days'" in sql
    assert "not exists (select 1 from public.report_analyses a where a.report_id = r.id)" in sql


def test_start_still_reuses_an_existing_row():
    # The job's start must keep working when the trigger has already created the row.
    start = compact((MIGRATIONS / "006_incident_analysis.sql").read_text(encoding="utf-8"))
    assert "on conflict on constraint report_analyses_pkey do nothing" in start
    assert "return jsonb_build_object('state', v_row.state, 'generation_token', v_row.generation_token)" in start
