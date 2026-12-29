"""`json_mode=True` must add the provider-correct flag to the request payload.

Ollama expects ``format: "json"``; OpenAI-compatible endpoints expect
``response_format: {"type": "json_object"}``. The engine still parses
defensively via `_extract_json`, so these tests only pin the payload
shape the client sends.
"""
from __future__ import annotations

from ingredientguard.llm import LLMClient, LLMConfig


class _Recorder:
    def __init__(self, response_text: str) -> None:
        self.calls: list[tuple[str, dict, dict, float]] = []
        self.response_text = response_text

    def __call__(self, url: str, payload: dict, headers: dict, timeout: float) -> dict:
        self.calls.append((url, payload, headers, timeout))
        # Shape differs per provider; return both branches' expected envelope.
        return {
            "message": {"content": self.response_text},
            "choices": [{"message": {"content": self.response_text}}],
        }


# ---------- Ollama ----------


def test_ollama_json_mode_sets_format_json():
    recorder = _Recorder('{"ok": true}')
    client = LLMClient(
        LLMConfig(provider="ollama", endpoint="http://localhost:11434", model="llama3.2"),
        transport=recorder,
    )
    client.chat("sys", "user", json_mode=True)
    assert len(recorder.calls) == 1
    _url, payload, _headers, _timeout = recorder.calls[0]
    assert payload["format"] == "json"
    assert payload["options"] == {"temperature": 0}
    assert payload["stream"] is False


def test_ollama_default_omits_format_key():
    recorder = _Recorder("hello")
    client = LLMClient(
        LLMConfig(provider="ollama", endpoint="http://localhost:11434", model="llama3.2"),
        transport=recorder,
    )
    client.chat("sys", "user")
    _url, payload, _headers, _timeout = recorder.calls[0]
    assert "format" not in payload


# ---------- OpenAI-compatible ----------


def test_openai_json_mode_sets_response_format():
    recorder = _Recorder('{"ok": true}')
    client = LLMClient(
        LLMConfig(provider="openai", endpoint="https://api.example/v1", model="gpt-4o", api_key="sk-test"),
        transport=recorder,
    )
    client.chat("sys", "user", json_mode=True)
    _url, payload, headers, _timeout = recorder.calls[0]
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["temperature"] == 0
    assert headers["Authorization"] == "Bearer sk-test"


def test_openai_default_omits_response_format():
    recorder = _Recorder("hello")
    client = LLMClient(
        LLMConfig(provider="openai", endpoint="https://api.example/v1", model="gpt-4o", api_key="sk-test"),
        transport=recorder,
    )
    client.chat("sys", "user")
    _url, payload, _headers, _timeout = recorder.calls[0]
    assert "response_format" not in payload


# ---------- integration via run_verifier ----------


def test_run_verifier_uses_json_mode_for_the_suggest_path():
    """`_suggest` must pass json_mode=True (explanation stays plain)."""
    recorder = _Recorder('{"suggestions": []}')
    from ingredientguard.llm import run_verifier

    config = LLMConfig(provider="ollama", endpoint="http://localhost:11434", model="llama3.2")
    summary = {"score": 50, "grade": "C", "alerts": [], "summary": {}, "notes": []}
    unmatched = [{"raw": "zorblax", "normalized": "zorblax", "candidates": [{"id": "ig:x", "name": "x"}]}]
    result = run_verifier(summary, unmatched, config, transport=recorder)
    # Explanation call is first (no json_mode); suggest is second (json_mode).
    assert len(recorder.calls) == 2
    explain_payload = recorder.calls[0][1]
    suggest_payload = recorder.calls[1][1]
    assert "format" not in explain_payload  # plain text
    assert suggest_payload.get("format") == "json"
    assert result["status"] in {"ok", "partial", "error"}  # we don't care which; wiring works
