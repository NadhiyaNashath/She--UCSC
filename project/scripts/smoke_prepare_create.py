"""Manual local smoke test for prepare/create. Never import from application code."""

import argparse
import os
import sys
import time
from uuid import uuid4

import httpx

from app.core.config import get_settings


def fail(message: str) -> None:
    print(message)
    raise SystemExit(1)


def request(client: httpx.Client, method: str, url: str, **kwargs):
    started = time.perf_counter()
    response = client.request(method, url, **kwargs)
    return response, (time.perf_counter() - started) * 1000


def main() -> None:
    parser = argparse.ArgumentParser(description="Local-only fictional prepare/create smoke test")
    parser.add_argument("base_url", help="Running backend base URL, e.g. http://127.0.0.1:8000")
    args = parser.parse_args()
    if get_settings().app_env != "dev":
        fail("Refusing to run: APP_ENV must be dev.")
    token = os.environ.get("ACCESS_TOKEN")
    if not token:
        fail("ACCESS_TOKEN is required.")
    base_url = args.base_url.rstrip("/")
    draft_id, operation_id = str(uuid4()), str(uuid4())
    headers = {"Authorization": f"Bearer {token}"}
    prepare_body = {
        "country": "lk", "region": "western", "draft_id": draft_id, "operation_id": operation_id,
        "source_revision": 1, "input_method": "text",
        "confirmed_text": "Fictional Asha saw a fictional event. Call 0770000000.",
    }
    with httpx.Client(timeout=35.0, follow_redirects=False) as client:
        prepared, elapsed = request(client, "POST", base_url + "/reports/prepare", headers=headers, json=prepare_body)
        print(f"prepare status={prepared.status_code} latency_ms={elapsed:.1f}")
        if prepared.status_code != 200:
            raise SystemExit(1)
        try:
            preparation_id = prepared.json()["preparation_id"]
        except (ValueError, KeyError, TypeError):
            fail("Prepare response did not contain a preparation ID.")
        key = str(uuid4())
        create_body = {"country": "lk", "region": "western", "preparation_id": preparation_id,
                       "source_revision": 1, "subject": "me", "consent_notice_version": "v1",
                       "notice_locale": "en", "identity_sharing": "anonymous"}
        create_headers = {**headers, "Idempotency-Key": key}
        created, elapsed = request(client, "POST", base_url + "/reports", headers=create_headers, json=create_body)
        print(f"create status={created.status_code} latency_ms={elapsed:.1f}")
        if created.status_code != 201:
            raise SystemExit(1)
        try:
            first = created.json()
            report_id, reference_code = first["report_id"], first["reference_code"]
        except (ValueError, KeyError, TypeError):
            fail("Create response did not contain receipt identifiers.")
        print(f"report_id={report_id} reference_code={reference_code}")
        replay, elapsed = request(client, "POST", base_url + "/reports", headers=create_headers, json=create_body)
        print(f"replay status={replay.status_code} latency_ms={elapsed:.1f}")
        try:
            repeat = replay.json()
            matched = replay.status_code == 200 and repeat.get("report_id") == report_id and repeat.get("reference_code") == reference_code
        except ValueError:
            matched = False
        print(f"replay_matched={matched}")
        raise SystemExit(0 if matched else 1)


if __name__ == "__main__":
    main()
