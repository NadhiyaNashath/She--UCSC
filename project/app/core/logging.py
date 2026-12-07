"""Owner D: structured request logging with request-local correlation IDs."""

import json
import logging
import re
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send


def safe_upstream_error_fields(error: Exception) -> tuple[str, str, str]:
    """Allow only a class identifier, numeric HTTP status and PostgREST code.

    Never stringify exceptions, response bodies, headers or arbitrary attributes.
    Some SDK errors discard HTTP status; report unknown rather than guessing.
    """
    name = type(error).__name__
    name = name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", name) else "Exception"
    status = "unknown"
    for candidate in (getattr(error, "status_code", None), getattr(error, "status", None),
                      getattr(getattr(error, "response", None), "status_code", None)):
        if type(candidate) is int and 100 <= candidate <= 599:
            status = str(candidate)
            break
    raw_code = getattr(error, "code", None)
    # PostgREST uses five-character SQLSTATE or PGRSTnnn codes. No SDK messages.
    code = raw_code if isinstance(raw_code, str) and re.fullmatch(r"(?:[0-9A-Z]{5}|PGRST[0-9]{3})", raw_code) else "unknown"
    # postgrest generates an integer code when the response was not valid JSON.
    if status == "unknown" and type(raw_code) is int and 100 <= raw_code <= 599:
        status = str(raw_code)
    return name, status, code


class PrivateShareAccessFilter(logging.Filter):
    """Keep bearer tracking links out of Uvicorn's otherwise automatic URL logs."""

    pattern = re.compile(r"(/(?:emergency-location-shares|track/emergency|track|t)/)[^\s\"]+")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self.pattern.sub(r"\1[redacted]", value) if isinstance(value, str) else value
                                for value in record.args)
        if isinstance(record.msg, str):
            record.msg = self.pattern.sub(r"\1[redacted]", record.msg)
        return True


class JsonFormatter(logging.Formatter):
    """Serialize metadata only; never log request bodies, tokens, or identities."""

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
            "status_code": getattr(record, "status_code", None),
            "latency_ms": getattr(record, "latency_ms", None),
            "job_name": getattr(record, "job_name", None),
        })


def configure_logging(level: str) -> None:
    """Configure one named logger without accumulating handlers across factories."""
    logger = logging.getLogger("safestep")
    logger.setLevel(level)
    logger.propagate = False
    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(item, PrivateShareAccessFilter) for item in access_logger.filters):
        access_logger.addFilter(PrivateShareAccessFilter())
    # An embedded test runner or host may close its capture stream between apps.
    # Replace only our own stale handlers, preserving other host-owned handlers.
    for handler in tuple(logger.handlers):
        if (isinstance(handler, logging.StreamHandler)
                and isinstance(handler.formatter, JsonFormatter)
                and getattr(handler.stream, "closed", False)):
            logger.removeHandler(handler)
            handler.close()
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)


class RequestIdMiddleware:
    """Log metadata only. Never read bodies or query strings on any route.

    Body capture/tracing must honor exclude_body_logging if later introduced.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        path = scope.get("path", "").rstrip("/")
        if path == "/auth/signup" or path == "/reports" or path.startswith(("/reports/", "/authority/patterns")):
            scope["state"]["exclude_body_logging"] = True
            scope["state"]["exclude_query_logging"] = True
        started = perf_counter()
        status = 500

        async def send_response(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [*message.get("headers", []), (b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        finally:
            logging.getLogger("safestep.requests").info("request_completed", extra={
                "request_id": request_id,
                "status_code": status,
                "latency_ms": round((perf_counter() - started) * 1000, 3),
            })
