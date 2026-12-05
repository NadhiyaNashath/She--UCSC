"""End-to-end check of journeys and sharing against the real Supabase project (migrations 012-013).

Unlike test_emergency_location_shares.mjs, this one connects to the database in
project/.env. It creates a temporary traveller with a fictional address, drives
the API as that traveller with a real access token, reads the rows back with the
service key, and deletes everything it made. No model is called, and the
background jobs are not started. Tokens, keys and links are never printed.

Usage (from project/):
    python scripts/check_journeys_supabase.py --real-database
"""

import os
import secrets
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
SETTINGS = {"APP_ENV": "dev", "JOURNEY_STORE": "auto", "HOTSPOT_SOURCE": "synthetic",
            "HOTSPOT_AREA_NAMES_ENABLED": "false", "ROUTE_ADVICE_LLM_ENABLED": "false",
            "ROUTE_AUDIT_LLM_ENABLED": "false", "LOG_LEVEL": "CRITICAL"}

# Fictional trip between public places in Colombo.
START, END = (6.9344, 79.8500), (6.9157, 79.8636)
checks = 0


def check(value: object, message: str) -> None:
    global checks
    if not value:
        raise AssertionError(message)
    checks += 1
    print("ok  ", message)


def point(lat: float, lng: float) -> dict:
    return {"lat": lat, "lng": lng}


def main() -> None:
    if "--real-database" not in sys.argv:
        sys.exit("This writes temporary rows to the Supabase project in .env. Pass --real-database to run it.")
    os.environ.update(SETTINGS)

    from fastapi.testclient import TestClient
    from supabase import create_client

    from app.core.config import get_settings
    from app.core.db import get_admin_client
    from app.modules.journeys.store import SupabaseJourneyStore, get_store
    from main import create_app

    settings = get_settings()
    if not (settings.supabase_url and settings.supabase_secret_key and settings.supabase_publishable_key):
        sys.exit("SUPABASE_URL, SUPABASE_SECRET_KEY and SUPABASE_PUBLISHABLE_KEY must be set in project/.env.")
    check(isinstance(get_store(), SupabaseJourneyStore), "the journeys module uses the Supabase store")

    admin = get_admin_client()
    email, password = f"journey-e2e-{uuid.uuid4().hex[:12]}@example.invalid", secrets.token_urlsafe(24)
    user_id = admin.auth.admin.create_user({
        "email": email, "password": password, "email_confirm": True,
        "app_metadata": {"role": "traveller"},
    }).user.id
    case_id = None

    def rows(table: str, column: str, value: str) -> list[dict]:
        return admin.table(table).select("*").eq(column, value).execute().data

    try:
        signed_in = create_client(settings.supabase_url, settings.supabase_publishable_key.get_secret_value())
        session = signed_in.auth.sign_in_with_password({"email": email, "password": password}).session
        headers = {"Authorization": f"Bearer {session.access_token}"}
        api = TestClient(create_app())  # no `with`: the purge and report jobs stay off

        # --- plan -------------------------------------------------------------------------------
        planned = api.post("/journeys/routes", headers=headers, json={
            "from": point(*START), "to": point(*END), "mode": "walk", "time_period": "night"})
        check(planned.status_code == 200, "routes are planned")
        body = planned.json()
        case_id = body["advice"]["case_id"]
        saved = rows("route_advice", "case_id", case_id)
        check(len(saved) == 1 and saved[0]["status"] == "ready" and saved[0]["advice"],
              "route advice is saved and read back")
        check(saved[0]["context"]["time_period"] == "night" and "case_record" in saved[0] and saved[0]["trace"],
              "its time of day, case record and agent trace are saved (013)")
        check(api.get(f"/journeys/routes/{case_id}/advice").json()["status"] == "ready",
              "the app can poll the saved advice")

        # --- start ------------------------------------------------------------------------------
        route = body["routes"][0]
        start = {"route_id": route["id"], "mode": "walk", "destination": point(*END), "destination_label": "Fictional destination",
                 "geometry": route["geometry"][:2000], "eta_minutes": route["time_minutes"]}
        check(api.post("/journeys/start", json=start).status_code == 401, "starting needs a signed-in traveller")
        started = api.post("/journeys/start", json=start, headers=headers)
        check(started.status_code == 200, "the journey starts with a real access token")
        journey_id = started.json()["id"]
        row = rows("journeys", "id", journey_id)
        check(len(row) == 1 and row[0]["user_id"] == user_id and row[0]["status"] == "active",
              "the journey row belongs to the traveller")

        # --- share ------------------------------------------------------------------------------
        shared = api.post("/share-sessions", json={"journey_id": journey_id}, headers=headers)
        check(shared.status_code == 200, "a share link is created")
        share, token = shared.json(), shared.json()["token"]
        stored = rows("share_sessions", "id", share["id"])
        check(len(stored) == 1 and token not in str(stored), "only a hash of the link token is stored")
        page = api.get(f"/t/{token}")
        check(page.status_code == 200 and "text/html" in page.headers["content-type"], "the tracking page opens")
        view = api.get(f"/track/{token}")
        check(view.status_code == 200 and view.json()["status"] == "active" and view.json()["position"] is None,
              "the contact sees the journey before any position is sent")

        # --- live position ----------------------------------------------------------------------
        for step, (lat, lng) in enumerate(((6.9330, 79.8510), (6.9300, 79.8530), (6.9270, 79.8560)), 1):
            sent = api.post(f"/journeys/{journey_id}/location",
                            json={"location": point(lat, lng), "accuracy_m": 12}, headers=headers)
            check(sent.status_code == 200 and sent.json()["sharing"], f"location update {step} is accepted")
        points = rows("share_points", "session_id", share["id"])
        check(len(points) == 1 and abs(points[0]["latitude"] - 6.9270) < 1e-6,
              "only the latest position is kept, never a track")
        seen = api.get(f"/track/{token}").json()
        check(seen["position"] and abs(seen["position"]["lat"] - 6.9270) < 1e-6, "the contact sees the latest position")

        # --- stop sharing -----------------------------------------------------------------------
        check(api.post(f"/share-sessions/{share['id']}/stop", headers=headers).status_code == 200, "sharing stops")
        check(api.get(f"/track/{token}").status_code == 404, "the stopped link returns nothing")
        check(not rows("journeys", "id", journey_id) and not rows("share_sessions", "id", share["id"])
              and not rows("share_points", "session_id", share["id"]),
              "the journey, link and position rows are deleted")

        # --- expiry -----------------------------------------------------------------------------
        journey_id = api.post("/journeys/start", json=start, headers=headers).json()["id"]
        share = api.post("/share-sessions", json={"journey_id": journey_id}, headers=headers).json()
        api.post(f"/journeys/{journey_id}/location", json={"location": point(*START)}, headers=headers)
        check(api.get(f"/track/{share['token']}").status_code == 200, "a second link is live")
        past = datetime.now(UTC) - timedelta(minutes=1)
        admin.table("share_sessions").update({
            "created_at": (past - timedelta(hours=1)).isoformat(), "expires_at": past.isoformat(),
        }).eq("id", share["id"]).execute()
        check(api.get(f"/track/{share['token']}").status_code == 404, "the expired link returns nothing")
        later = api.post(f"/journeys/{journey_id}/location", json={"location": point(*END)}, headers=headers)
        check(later.status_code == 200 and not later.json()["sharing"], "an expired link takes no more positions")
        kept = rows("share_points", "session_id", share["id"])
        check(not kept or abs(kept[0]["latitude"] - START[0]) < 1e-6, "the expired link's position is not updated")
        stopped = api.post(f"/journeys/{journey_id}/stop", headers=headers)
        check(stopped.status_code == 200 and not rows("journeys", "id", journey_id)
              and not rows("share_points", "session_id", share["id"]), "stopping the journey deletes its rows")
    finally:
        # Journeys, links and positions cascade from the user; advice has no owner column.
        if case_id:
            admin.table("route_advice").delete().eq("case_id", case_id).execute()
        admin.auth.admin.delete_user(user_id)
        left = rows("journeys", "user_id", user_id) + (rows("route_advice", "case_id", case_id) if case_id else [])
        print("cleanup: temporary traveller deleted;", "no rows left" if not left else f"{len(left)} rows LEFT")

    print(f"{checks} checks passed")


if __name__ == "__main__":
    main()
