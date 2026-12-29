"""Layer 4: optional LLM verifier (fail-safe, advisory only).

Contract:
  * runs strictly *after* the deterministic score is computed and only receives a summary copy;
  * may produce (a) a short plain-language explanation and (b) mapping suggestions for
    UNMATCHED items, restricted to candidate ids the deterministic matcher already found;
  * never changes score, grade, breakdown or matches. Suggestions are marked `applied: false`;
  * every failure mode (disabled, timeout, HTTP error, malformed output) degrades to a status
    field instead of an exception.
"""
from __future__ import annotations

import json
import os
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Mapping
from urllib.parse import urlparse

DEFAULT_ENDPOINTS = {"ollama": "http://localhost:11434", "openai": "https://api.openai.com/v1"}
DEFAULT_MODELS = {"ollama": "llama3.2"}
MAX_EXPLANATION_CHARS = 700
MAX_REASON_CHARS = 200
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

Transport = Callable[[str, dict, dict, float], dict]


@dataclass(frozen=True)
class LLMConfig:
    provider: str = "none"  # none | ollama | openai (any OpenAI-compatible endpoint)
    endpoint: str | None = None
    model: str | None = None
    timeout_s: float = 8.0
    api_key: str | None = field(default=None, repr=False)

    @property
    def enabled(self) -> bool:
        return self.provider in ("ollama", "openai")

    @classmethod
    def from_dict(cls, data: Mapping | None, env: Mapping[str, str] | None = None) -> "LLMConfig":
        data = data or {}
        env = os.environ if env is None else env
        provider = str(data.get("provider") or env.get("INGREDIENTGUARD_LLM_PROVIDER") or "none").lower()
        endpoint = data.get("endpoint") or env.get("INGREDIENTGUARD_LLM_ENDPOINT") or DEFAULT_ENDPOINTS.get(provider)
        model = data.get("model") or env.get("INGREDIENTGUARD_LLM_MODEL") or DEFAULT_MODELS.get(provider)
        timeout_ms = data.get("timeout_ms") or data.get("timeoutMs") or env.get("INGREDIENTGUARD_LLM_TIMEOUT_MS") or 8000
        try:
            timeout_s = max(0.5, min(float(timeout_ms) / 1000.0, 120.0))
        except (TypeError, ValueError):
            timeout_s = 8.0
        api_key = env.get("INGREDIENTGUARD_LLM_API_KEY") or env.get("OPENAI_API_KEY")
        return cls(provider=provider, endpoint=endpoint, model=model, timeout_s=timeout_s, api_key=api_key)

    def public_dict(self) -> dict:
        return {"provider": self.provider, "endpoint": self.endpoint, "model": self.model,
                "timeout_ms": int(self.timeout_s * 1000)}


class LLMError(Exception):
    pass


def http_json_transport(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        return json.loads(resp.read(1_000_000).decode("utf-8"))


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, (TimeoutError, socket.timeout))


class LLMClient:
    def __init__(self, config: LLMConfig, transport: Transport | None = None) -> None:
        self.config = config
        self.transport = transport or http_json_transport

    def validate(self) -> None:
        parsed = urlparse(self.config.endpoint or "")
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise LLMError(f"Invalid LLM endpoint '{self.config.endpoint}' (must be http/https).")
        if not self.config.model:
            raise LLMError("No LLM model configured (set ingredientGuard.llm.model or INGREDIENTGUARD_LLM_MODEL).")

    def chat(self, system: str, user: str, *, json_mode: bool = False) -> str:
        """Round-trip a chat exchange against the configured endpoint.

        ``json_mode`` asks the provider to constrain output to a JSON
        object. Ollama uses ``format: "json"``; OpenAI-compatible
        endpoints use ``response_format: {"type": "json_object"}``.
        Providers that don't honour the flag still receive the prompt
        intact — the caller should still parse defensively via
        ``_extract_json`` since the engine must never trust LLM output.
        """
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        base = self.config.endpoint.rstrip("/")
        if self.config.provider == "ollama":
            payload: dict = {
                "model": self.config.model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0},
            }
            if json_mode:
                payload["format"] = "json"
            data = self.transport(f"{base}/api/chat", payload, {}, self.config.timeout_s)
            content = data["message"]["content"]
        else:
            headers = {"Authorization": f"Bearer {self.config.api_key}"} if self.config.api_key else {}
            payload = {
                "model": self.config.model,
                "messages": messages,
                "temperature": 0,
                "max_tokens": 400,
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            data = self.transport(f"{base}/chat/completions", payload, headers, self.config.timeout_s)
            content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise LLMError("LLM response content is not text.")
        return content


EXPLAIN_SYSTEM = (
    "You explain the output of a deterministic food-ingredient scoring engine. "
    "The score and grade are final: never recompute, change, or contradict them, and never state a different number. "
    "Be neutral and factual, make no medical claims, and answer in at most 80 words of plain text."
)
SUGGEST_SYSTEM = (
    "You help map unrecognized ingredient label text to entries of a food dataset. "
    "For each item choose ONE candidate id from that item's own candidate list, or null if none fits. "
    "Never invent ids. Respond with JSON only, shaped as "
    '{"suggestions": [{"raw": "<item raw text>", "candidate_id": "<id or null>", "reason": "<short reason>"}]}'
)


def _clean(text: str, limit: int) -> str:
    text = _CONTROL_RE.sub("", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _extract_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("LLM did not return JSON.")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"LLM returned malformed JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise LLMError("LLM JSON is not an object.")
    return data


def run_verifier(summary: dict, unmatched: list[dict], config: LLMConfig, transport: Transport | None = None) -> dict:
    """`summary` and `unmatched` are plain data copies; nothing returned here feeds back into scoring."""
    result = {
        "status": "disabled", "advisory": True, **config.public_dict(),
        "explanation": None, "suggestions": [], "errors": [],
    }
    if not config.enabled:
        return result
    client = LLMClient(config, transport)
    try:
        client.validate()
    except LLMError as exc:
        result.update(status="error", errors=[str(exc)])
        return result

    successes = 0
    tasks = [("explanation", lambda: _explain(client, summary))]
    if any(item.get("candidates") for item in unmatched):
        tasks.append(("suggestions", lambda: _suggest(client, unmatched)))
    for name, task in tasks:
        try:
            result[name] = task()
            successes += 1
        except Exception as exc:  # fail-safe boundary: the LLM layer must never break analysis
            if _is_timeout(exc):
                result["errors"].append(f"{name}: timed out after {config.timeout_s:g}s")
                result["status"] = "timeout"
                break
            if isinstance(exc, urllib.error.HTTPError):
                message = f"HTTP {exc.code}"
            elif isinstance(exc, urllib.error.URLError):
                message = f"connection failed ({exc.reason})"
            else:
                message = str(exc) or type(exc).__name__
            result["errors"].append(f"{name}: {message}")
    if result["status"] != "timeout":
        if successes == len(tasks):
            result["status"] = "ok"
        elif successes:
            result["status"] = "partial"
        else:
            result["status"] = "error"
    return result


def _explain(client: LLMClient, summary: dict) -> str:
    prompt = "Explain this result for a shopper:\n" + json.dumps(summary, ensure_ascii=False, sort_keys=True)
    text = _clean(client.chat(EXPLAIN_SYSTEM, prompt), MAX_EXPLANATION_CHARS)
    if not text:
        raise LLMError("empty explanation")
    return text


def _suggest(client: LLMClient, unmatched: list[dict]) -> list[dict]:
    items = [
        {"raw": u["raw"], "normalized": u["normalized"],
         "candidates": [{"id": c["id"], "name": c["name"]} for c in u.get("candidates", [])]}
        for u in unmatched if u.get("candidates")
    ]
    data = _extract_json(client.chat(SUGGEST_SYSTEM, json.dumps({"items": items}, ensure_ascii=False), json_mode=True))
    allowed = {item["raw"]: {c["id"]: c["name"] for c in item["candidates"]} for item in items}
    out = []
    for s in data.get("suggestions", []) if isinstance(data.get("suggestions"), list) else []:
        if not isinstance(s, dict) or s.get("raw") not in allowed:
            continue
        cid = s.get("candidate_id")
        if cid is not None and cid not in allowed[s["raw"]]:
            continue  # hallucinated id: discarded
        out.append({
            "raw": s["raw"], "candidate_id": cid, "candidate_name": allowed[s["raw"]].get(cid) if cid else None,
            "reason": _clean(str(s.get("reason", "")), MAX_REASON_CHARS), "applied": False,
        })
    return out
