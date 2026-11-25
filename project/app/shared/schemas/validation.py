"""Safe request-validation diagnostics; never expose rejected input or context."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from pydantic_core import ErrorType


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    field: Annotated[str, Field(pattern=r"^[a-z_][a-z0-9_]{0,63}$")]
    type: ErrorType


class ValidationErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    detail: Annotated[list[ValidationIssue], Field(min_length=1, max_length=32)]
