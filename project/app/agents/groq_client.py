"""Owner A: minimal Groq chat client for the route graph (implements agents.base.LLMClient).

Used by Route Risk drafts and the Integrity route audit. Background-worker only.
Inputs are aggregate route tool output and the draft, never report text,
coordinates or identity. Fixed endpoint, no redirects, errors carry no provider
body (the log keeps the status and the provider's short error code), and the only retry is one short wait when rate limited. The model can only
ask for a function it is offered; the caller decides whether to run it. Enabled
only with ROUTE_ADVICE_LLM_ENABLED=true.
"""

import json
import logging
import re
import time

import httpx

logger = logging.getLogger("safestep.route_llm")

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
# A background job, so a slow reply costs the traveller nothing but a wait.
TIMEOUT_SECONDS = 20.0
# Reasoning models (gpt-oss) count their thinking against this limit: with too
# little left for the answer, Groq rejects the reply as invalid JSON.
MAX_COMPLETION_TOKENS = 2_500
# The free tier limits tokens per minute. A short wait usually clears it; a
# longer one is not worth keeping the traveller waiting for.
MAX_RATE_LIMIT_WAIT_SECONDS = 10.0


class RouteLLMError(RuntimeError):
    """The model call failed. Carries no provider details."""

    def __init__(self, message: str = "route_llm_failed", *, rejected_reply: bool = False) -> None:
        super().__init__(message)
        # The provider answered but refused the model's own reply: a function it
        # was not offered, or one written wrongly.
        self.rejected_reply = rejected_reply


def _rate_limit_wait(response: httpx.Response) -> float | None:
    """Seconds to wait before one retry, or None when a retry is not worth it."""
    if response.status_code != 429:
        return None
    try:
        wait = float(response.headers.get("retry-after", ""))
    except ValueError:
        return None
    return wait if 0 <= wait <= MAX_RATE_LIMIT_WAIT_SECONDS else None


_ERROR_CODE = re.compile(r"[a-z0-9_]{1,60}")


def _failure_code(error: Exception) -> str:
    """A short code for the log, such as "http_429 rate_limit_exceeded". Never a message or body."""
    if isinstance(error, httpx.TimeoutException):
        return "timeout"
    if not isinstance(error, httpx.HTTPStatusError):
        return "unreachable" if isinstance(error, httpx.HTTPError) else "bad_reply"
    code = f"http_{error.response.status_code}"
    try:
        provider = error.response.json()["error"]["code"]
    except (KeyError, TypeError, ValueError):
        return code
    return f"{code} {provider}" if isinstance(provider, str) and _ERROR_CODE.fullmatch(provider) else code


class GroqChatClient:
    def __init__(self, api_key: str, model: str, system_prompt: str,
                 transport: httpx.BaseTransport | None = None) -> None:
        self._api_key, self._model, self._system = api_key, model, system_prompt
        self._transport = transport

    def complete(self, prompt: str, functions: list[dict] | None = None) -> str:
        """The model's JSON reply.

        With ``functions`` the model answers by calling one of them (native tool
        calling), returned here as ``{"tool": name, "args": {...}}``.
        """
        body = {
            "model": self._model, "temperature": 0, "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "messages": [{"role": "system", "content": self._system}, {"role": "user", "content": prompt}],
        }
        # The provider does not accept a JSON reply format together with tools.
        if functions:
            body["tools"] = [{"type": "function", "function": function} for function in functions]
            body["tool_choice"] = "required"
        else:
            body["response_format"] = {"type": "json_object"}
        if "gpt-oss" in self._model:
            body["reasoning_effort"] = "low"
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False, transport=self._transport) as client:
                headers = {"Authorization": f"Bearer {self._api_key}"}
                response = client.post(GROQ_CHAT_URL, headers=headers, json=body)
                wait = _rate_limit_wait(response)
                if wait is not None:
                    time.sleep(wait)
                    response = client.post(GROQ_CHAT_URL, headers=headers, json=body)
                response.raise_for_status()
                message = response.json()["choices"][0]["message"]
                if functions and message.get("tool_calls"):
                    called = message["tool_calls"][0]["function"]
                    # The model sometimes writes the name as "functions.<name>".
                    return json.dumps({"tool": str(called["name"]).removeprefix("functions."),
                                       "args": json.loads(called["arguments"] or "{}")}, ensure_ascii=False)
                return str(message["content"])
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
            # In the message itself: the JSON log format drops other fields.
            code = _failure_code(error)
            logger.warning("route model call failed: %s", code, extra={"job_name": "route_advice"})
            raise RouteLLMError(rejected_reply=code.endswith(" tool_use_failed")) from None
