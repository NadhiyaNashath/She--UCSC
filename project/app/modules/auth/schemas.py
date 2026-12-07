"""Sensitive signup inputs are hidden from repr and all public validation errors."""

import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator, model_validator

ELIGIBILITY_ERROR = "We could not verify eligibility from the details provided."


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    email: EmailStr
    password: SecretStr = Field(repr=False)
    confirm_password: SecretStr = Field(repr=False)
    nic: SecretStr = Field(repr=False, exclude=True)
    name: str | None = Field(default=None, repr=False)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if len(value) > 60:
            raise ValueError("Invalid signup details")
        return value

    @model_validator(mode="after")
    def validate_password(self) -> "SignupRequest":
        password = self.password.get_secret_value()
        # Supabase's 72 limit uses UTF-8 bytes; never truncate a password.
        if (not 8 <= len(password) <= 72 or len(password.encode("utf-8")) > 72
                or not re.search(r"[A-Za-z]", password)
                or not re.search(r"[0-9]", password)
                or password != self.confirm_password.get_secret_value()):
            raise ValueError("Invalid signup details")
        return self


class AccountResponse(BaseModel):
    id: UUID
    email: str


class SignupResponse(AccountResponse):
    # True when the user must enter the emailed code before logging in.
    email_confirmation_required: bool = False


class MeResponse(AccountResponse):
    role: str
    country: str
