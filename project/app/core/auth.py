"""Owner D: development-only role dependencies; production authentication pending."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, HTTPException

from app.core.config import get_settings
from app.shared.schemas.common import Role, StubResponse


class CurrentUser(StubResponse):
    """Fictional dev principal; NIC verification retains only flag and timestamp."""

    role: Role


def get_current_user(x_dev_role: Annotated[str | None, Header()] = None) -> CurrentUser:
    """Accept X-Dev-Role exclusively in dev; fail closed in every other environment."""
    if get_settings().app_env != "dev":
        raise HTTPException(status_code=401, detail="Stub authentication is disabled outside dev")
    if x_dev_role not in ("traveller", "authority"):
        raise HTTPException(status_code=401, detail="Set X-Dev-Role to traveller or authority")
    return CurrentUser(role=x_dev_role)


def require_role(role: Role) -> Callable[..., CurrentUser]:
    """Construct a role guard reusable by routers."""
    def check_role(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if user.role != role:
            raise HTTPException(status_code=403, detail="Role not permitted")
        return user

    return check_role
