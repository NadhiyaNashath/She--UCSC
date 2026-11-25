"""App-wide request validation with schema-owned identifiers only, no logging."""

import re
from typing import get_args

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from pydantic_core import ErrorType
from starlette.responses import JSONResponse

from app.shared.schemas.validation import ValidationErrorResponse, ValidationIssue

_FIELD_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,63}$")
_ERROR_TYPES = frozenset(get_args(ErrorType))


def _declared_fields(request: Request) -> set[str]:
    """Collect only developer-defined parameter/model names, never request keys.

    Nested/union/list models and dependencies are inspected through annotations.
    Unrecognized paths, union tags and injected extra-field names become request.
    Diagnostics use field names only, not values, list indices or JSON key paths.
    """
    names = {"request"}
    dependants = [getattr(request.scope.get("route"), "dependant", None)]
    annotations = []
    visited = set()

    def add_name(value):
        if isinstance(value, str) and _FIELD_NAME.fullmatch(value):
            names.add(value)

    while dependants:
        dependant = dependants.pop()
        if dependant is None or id(dependant) in visited:
            continue
        visited.add(id(dependant))
        dependants.extend(dependant.dependencies)
        for group in ("body_params", "query_params", "path_params", "header_params", "cookie_params"):
            for parameter in getattr(dependant, group, ()):
                add_name(parameter.name)
                add_name(parameter.alias)
                annotations.append(parameter.field_info.annotation)

    model_types = set()
    while annotations:
        annotation = annotations.pop()
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            if annotation in model_types:
                continue
            model_types.add(annotation)
            for name, field in annotation.model_fields.items():
                add_name(name)
                add_name(field.alias)
                if isinstance(field.validation_alias, str):
                    add_name(field.validation_alias)
                annotations.append(field.annotation)
        else:
            annotations.extend(get_args(annotation))
    return names


async def request_validation_error_handler(request: Request, error: RequestValidationError) -> JSONResponse:
    """Never stringify/log the error or serialize its body/input/msg/ctx.

    The original exception contains sensitive data; suppressing a field after
    serializing it is too late. Build a fresh, bounded, allowlisted response.
    """
    declared = _declared_fields(request)
    issues = []
    seen = set()
    for entry in error.errors()[:32]:
        location = entry.get("loc", ())
        field = next((part for part in reversed(location)
                      if isinstance(part, str) and part in declared), "request")
        error_type = entry.get("type")
        error_type = error_type if isinstance(error_type, str) and error_type in _ERROR_TYPES else "value_error"
        key = (field, error_type)
        if key not in seen:
            issues.append(ValidationIssue(field=field, type=error_type))
            seen.add(key)
    if not issues:
        issues.append(ValidationIssue(field="request", type="value_error"))
    payload = ValidationErrorResponse(detail=issues)
    return JSONResponse(status_code=422, content=payload.model_dump(), headers={"Cache-Control": "no-store"})
