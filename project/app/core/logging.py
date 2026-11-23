"""Owner D: structured request logging with request-local correlation IDs."""

import json
import logging
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send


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
    """Generate IDs per request; avoid trusting user-controlled logging metadata."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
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
