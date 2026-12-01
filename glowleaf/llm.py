"""Gemini client: tries both key types (AI Studio / Vertex express) and a list of models.

Every call asks for JSON and parses it; callers get a dict or an LLMError.
Tests replace the client with set_llm(FakeLLM(...)) so they never touch the network.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Optional

import logging

from . import config

# google-genai warns on every reply that carries a "thought_signature" part; the text is still complete.
logging.getLogger("google_genai.types").setLevel(logging.ERROR)


class LLMError(RuntimeError):
    pass


def _scrub(msg: str) -> str:
    key = config.secret("LLM_API_KEY")
    return msg.replace(key, "***") if key else msg


def parse_json_text(text: str) -> Any:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    return json.loads(text)


class GeminiLLM:
    """No probe call at start-up (each serverless request would pay for it): the first real call
    walks the key modes x models and remembers the first combination that answers."""

    def __init__(self, api_key: Optional[str] = None, models=None):
        self.api_key = api_key or config.secret("LLM_API_KEY")
        self.models = list(models or config.MODEL_CANDIDATES)
        self.client = None
        self.model = None
        self.mode = None
        self.thinking_off = True

    def _modes(self):
        # AI Studio is pinned to v1beta: the "-latest" model aliases only exist there (newer SDKs default to v1)
        modes = [("AI Studio", {"api_key": self.api_key, "http_options": {"api_version": config.GEMINI_API_VERSION}}),
                 ("Vertex express", {"vertexai": True, "api_key": self.api_key})]
        return modes

    def _call(self, client, model, prompt, temperature):
        from google.genai import types
        kw = dict(temperature=temperature, response_mime_type="application/json")
        if self.thinking_off:
            kw["thinking_config"] = types.ThinkingConfig(thinking_budget=config.THINKING_BUDGET)
        try:
            return client.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(**kw))
        except Exception as e:  # noqa: BLE001 - some models reject a thinking budget; retry without it
            if self.thinking_off and "INVALID_ARGUMENT" in str(e):
                self.thinking_off = False
                return self._call(client, model, prompt, temperature)
            raise

    def connect(self, prompt: str = "Reply with the word OK.", temperature: float = 0.0):
        """Find a working (mode, model). Returns (self, first_response)."""
        if not self.api_key:
            raise LLMError("LLM_API_KEY is missing")
        from google import genai
        errors = []
        for mode_name, kwargs in self._modes():
            for model in self.models:
                try:
                    client = genai.Client(**kwargs)
                    resp = self._call(client, model, prompt, temperature)
                    self.client, self.model, self.mode = client, model, mode_name
                    return self, resp
                except Exception as e:  # noqa: BLE001 - try the next mode/model
                    errors.append(f"{mode_name}/{model}: {type(e).__name__}: {_scrub(str(e))[:160]}")
        raise LLMError("Could not start Gemini with this key.\n  " + "\n  ".join(errors))

    def json(self, prompt: str, temperature: float = config.LLM_TEMPERATURE) -> Any:
        last: Optional[Exception] = None
        for attempt in range(config.LLM_RETRIES + 1):
            try:
                if self.client is None:
                    _, resp = self.connect(prompt, temperature)
                else:
                    resp = self._call(self.client, self.model, prompt, temperature)
                return parse_json_text(resp.text or "")
            except LLMError:
                raise
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(1 + attempt)
        raise LLMError(f"LLM call failed after retries: {type(last).__name__}: {_scrub(str(last))[:200]}")


_LLM: Any = None


def get_llm():
    global _LLM
    if _LLM is None:
        _LLM = GeminiLLM()
    return _LLM


def set_llm(llm) -> None:
    """Inject a client (tests use a fake)."""
    global _LLM
    _LLM = llm


def llm_json(prompt: str, temperature: float = config.LLM_TEMPERATURE) -> Any:
    return get_llm().json(prompt, temperature=temperature)


class FakeLLM:
    """Test double: `responder(prompt) -> dict`. Records every prompt."""

    def __init__(self, responder: Callable[[str], Any]):
        self.responder = responder
        self.prompts: list = []

    def json(self, prompt: str, temperature: float = 0.0) -> Any:
        self.prompts.append(prompt)
        return self.responder(prompt)


def llm_available() -> bool:
    """True when a real key is set or a test client was injected."""
    return _LLM is not None or bool(config.secret("LLM_API_KEY"))
