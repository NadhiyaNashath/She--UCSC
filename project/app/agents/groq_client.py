"""Owner A: minimal Groq chat client for the route graph (implements agents.base.LLMClient).

Used by Route Risk drafts and the Integrity route audit. Background-worker only.
Inputs are aggregate route tool output and the draft, never report text,
coordinates or identity. Fixed endpoint, no tools, no retries, no redirects, and
errors carry no provider body. Enabled only with ROUTE_ADVICE_LLM_ENABLED=true.
"""

import httpx

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
# A background job, so a slow reply costs the traveller nothing but a wait.
TIMEOUT_SECONDS = 20.0
# Reasoning models (gpt-oss) count their thinking against this limit: with too
# little left for the answer, Groq rejects the reply as invalid JSON.
MAX_COMPLETION_TOKENS = 1_500


class RouteLLMError(RuntimeError):
    """The model call failed. Carries no provider details."""


class GroqChatClient:
    def __init__(self, api_key: str, model: str, system_prompt: str,
                 transport: httpx.BaseTransport | None = None) -> None:
        self._api_key, self._model, self._system = api_key, model, system_prompt
        self._transport = transport

    def complete(self, prompt: str) -> str:
        body = {
            "model": self._model, "temperature": 0, "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": self._system}, {"role": "user", "content": prompt}],
        }
        if "gpt-oss" in self._model:
            body["reasoning_effort"] = "low"
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False, transport=self._transport) as client:
                response = client.post(GROQ_CHAT_URL, headers={"Authorization": f"Bearer {self._api_key}"},
                                       json=body)
                response.raise_for_status()
                return str(response.json()["choices"][0]["message"]["content"])
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            raise RouteLLMError("route_llm_failed") from None
