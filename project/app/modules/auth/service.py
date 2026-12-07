"""Traveller provisioning. Only a keyed NIC hash leaves the local check boundary.

nic_registry is private to auth: NEVER join it to reports, report_analysis, cases,
hotspots or any data exposed to officers/admins. Never expose it through a route.
"""

import hashlib
import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from postgrest.exceptions import APIError
from supabase_auth.errors import AuthApiError
from pydantic import SecretStr

from app.core.auth import CurrentUser
from app.core.config import get_settings
from app.core.logging import safe_upstream_error_fields
from app.core.nic import canonicalise_nic, nic_hash, validate_nic_female
from app.modules.auth.schemas import ELIGIBILITY_ERROR, MeResponse, SignupRequest, SignupResponse

logger = logging.getLogger("safestep.auth")
ACCOUNT_CONFLICT = "We could not create an account with these details. If you already have an account, please log in."


def _cleanup_signup(client, user_id: str) -> bool:
    """Compensate by user id, NEVER by hash: a racing loser must not erase a winner.

    A lost insert response might still have committed, so always try both deletes.
    Auth deletion also cascades to registry/profiles. Retry transient cleanup errors.
    """
    for _ in range(3):
        try:
            client.table("nic_registry").delete().eq("user_id", user_id).execute()
            break
        except Exception:
            pass
    for _ in range(3):
        try:
            client.auth.admin.delete_user(user_id)
            return True
        except AuthApiError as error:
            if error.code == "user_not_found":
                return True
        except Exception:
            pass
    # No exception details, ids, hashes or request data enter logs.
    logger.critical("signup_compensation_failed")
    return False


def check_signup_rate_limit(client, ip: str) -> None:
    """Atomic shared rolling-hour limiter. Never trust forwarded headers here."""
    try:
        result = client.rpc("consume_signup_attempt", {
            "ip_hash": hashlib.sha256(ip.encode()).hexdigest(),
            "max_attempts": get_settings().signup_rate_limit_per_hour,
        }).execute()
        if result.data is not True:
            raise HTTPException(429, "Too many signup attempts", headers={"Retry-After": "3600"})
    except HTTPException:
        raise
    except Exception as error:
        # Do not expose/log SDK exceptions: upstream errors can contain inputs.
        logger.warning("rate_limiter_unavailable class=%s status=%s code=%s", *safe_upstream_error_fields(error))
        raise HTTPException(503, "Signup temporarily unavailable") from None


def signup(data: SignupRequest, client) -> SignupResponse:
    # A format eligibility check only; does not prove identity. Raw/canonical NIC
    # are transient, never passed to Supabase, returned, logged or traced.
    try:
        if not validate_nic_female(data.nic.get_secret_value()).valid:
            raise HTTPException(422, ELIGIBILITY_ERROR)
        digest = nic_hash(canonicalise_nic(data.nic.get_secret_value()), get_settings().get_nic_hash_pepper())
    finally:
        data.nic = SecretStr("")
    verified_at = datetime.now(timezone.utc).isoformat()
    confirmation_required = get_settings().signup_email_confirmation
    create_status = 503
    create_detail = "Signup temporarily unavailable"
    user = None
    try:
        attributes = {
            "email": str(data.email), "password": data.password.get_secret_value(),
            # Unconfirmed accounts cannot get a session until the emailed code is entered.
            "email_confirm": not confirmation_required,
            "app_metadata": {"role": "traveller", "nic_verified": True, "nic_verified_at": verified_at},
        }
        if data.name is not None:
            # Display-only user metadata must never carry authorization decisions.
            attributes["user_metadata"] = {"display_name": data.name}
        result = client.auth.admin.create_user(attributes)
        user = result.user
    except AuthApiError as error:
        if getattr(error, "code", None) in ("email_exists", "user_already_exists"):
            create_status, create_detail = 409, "email already registered"
    except Exception:
        pass
    if user is None:
        # Raise outside except, without retaining sensitive upstream exception chains.
        if create_status == 503:
            logger.warning("auth_create_failed")
        raise HTTPException(create_status, create_detail)
    registry_error = None
    registry_fields = ("Exception", "unknown", "unknown")
    try:
        # Primary-key uniqueness is the authority, including concurrent signups.
        client.table("nic_registry").insert({"nic_hash": digest, "user_id": str(user.id)}).execute()
    except APIError as error:
        registry_error = "duplicate" if error.code == "23505" else "unavailable"
        registry_fields = safe_upstream_error_fields(error)
    except Exception as error:
        registry_error = "unavailable"
        registry_fields = safe_upstream_error_fields(error)
    if registry_error:
        cleaned = _cleanup_signup(client, str(user.id))
        if registry_error == "duplicate" and cleaned:
            raise HTTPException(409, ACCOUNT_CONFLICT)
        logger.warning("registry_unavailable class=%s status=%s code=%s target=nic_registry", *registry_fields)
        raise HTTPException(503, "Signup temporarily unavailable")
    profile_failed = False
    profile_fields = ("Exception", "unknown", "unknown")
    try:
        client.table("profiles").insert({
            "id": str(user.id), "nic_verified_at": verified_at,
        }).execute()
    except Exception as error:
        profile_failed = True
        profile_fields = safe_upstream_error_fields(error)
    if profile_failed:
        _cleanup_signup(client, str(user.id))
        logger.warning("profile_unavailable class=%s status=%s code=%s target=profiles", *profile_fields)
        raise HTTPException(503, "Signup temporarily unavailable")
    if confirmation_required:
        send_confirmation_email(client, str(user.email))
    return SignupResponse(id=user.id, email=user.email, email_confirmation_required=confirmation_required)


def send_confirmation_email(client, email: str) -> bool:
    """Ask Supabase to email the signup confirmation code.

    Admin-created users get no email automatically. Best effort: the account is
    already complete, and the app offers "Send a new code" if this one is lost.
    """
    try:
        client.auth.resend({"type": "signup", "email": email})
        return True
    except Exception as error:
        logger.warning("confirmation_email_failed class=%s status=%s code=%s", *safe_upstream_error_fields(error))
        return False


def get_profile(user: CurrentUser, client) -> MeResponse:
    try:
        result = client.table("profiles").select("country").eq("id", str(user.id)).limit(1).execute()
    except Exception:
        logger.warning("profile_unavailable")
        raise HTTPException(503, "Profile temporarily unavailable") from None
    if not result.data:
        raise HTTPException(404, "Profile not found")
    return MeResponse(id=user.id, email=user.email, role=user.role, country=result.data[0]["country"])
