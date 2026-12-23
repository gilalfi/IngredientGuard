import json
import socket
import urllib.error

from ingredientguard.llm import LLMConfig, run_verifier

TEXT = "oats, honey, zorbitol, sunflowr oil, salt"


def deterministic_view(report):
    return {k: report[k] for k in ("score", "grade", "breakdown", "ingredients", "summary")}


def ollama(**kw):
    return LLMConfig(provider="ollama", endpoint="http://localhost:11434", model="llama3.2", timeout_s=1.0, **kw)


def test_disabled_by_default(analyze):
    report = analyze(TEXT)
    assert report["llm"]["status"] == "disabled"
    assert report["llm"]["explanation"] is None


def test_ok_response_is_advisory_and_never_changes_score(analyze):
    calls = []

    def transport(url, payload, headers, timeout):
        calls.append(url)
        system = payload["messages"][0]["content"]
        if "JSON only" in system:
            items = json.loads(payload["messages"][1]["content"])["items"]
            return {"message": {"content": json.dumps({"suggestions": [
                {"raw": items[0]["raw"], "candidate_id": items[0]["candidates"][0]["id"], "reason": "close spelling"},
                {"raw": items[0]["raw"], "candidate_id": "ig:invented", "reason": "hallucinated"},
                {"raw": "not an item", "candidate_id": None, "reason": "unknown item"},
            ]})}}
        return {"message": {"content": "The score is 100/100 and this is perfect!"}}

    baseline = analyze(TEXT)
    report = analyze(TEXT, llm=ollama(), llm_transport=transport)
    assert report["llm"]["status"] == "ok"
    assert report["llm"]["advisory"] is True
    assert deterministic_view(report) == deterministic_view(baseline)
    suggestions = report["llm"]["suggestions"]
    assert len(suggestions) == 1 and suggestions[0]["applied"] is False
    assert all(url.endswith("/api/chat") for url in calls)


def test_timeout_is_reported_and_score_unchanged(analyze):
    def transport(url, payload, headers, timeout):
        raise urllib.error.URLError(socket.timeout("timed out"))

    baseline = analyze(TEXT)
    report = analyze(TEXT, llm=ollama(), llm_transport=transport)
    assert report["llm"]["status"] == "timeout"
    assert deterministic_view(report) == deterministic_view(baseline)


def test_connection_errors_and_garbage_degrade_gracefully(analyze):
    def refused(url, payload, headers, timeout):
        raise urllib.error.URLError(ConnectionRefusedError("refused"))

    report = analyze(TEXT, llm=ollama(), llm_transport=refused)
    assert report["llm"]["status"] == "error" and report["llm"]["errors"]

    def garbage(url, payload, headers, timeout):
        return {"unexpected": True}

    report = analyze(TEXT, llm=ollama(), llm_transport=garbage)
    assert report["llm"]["status"] == "error"


def test_partial_success(analyze):
    def transport(url, payload, headers, timeout):
        if "JSON only" in payload["messages"][0]["content"]:
            return {"message": {"content": "sorry, no json here"}}
        return {"message": {"content": "Mostly whole foods with one unknown item."}}

    report = analyze(TEXT, llm=ollama(), llm_transport=transport)
    assert report["llm"]["status"] == "partial"
    assert report["llm"]["explanation"].startswith("Mostly")


def test_openai_compatible_request_shape(analyze):
    seen = {}

    def transport(url, payload, headers, timeout):
        seen.update(url=url, headers=headers, payload=payload)
        return {"choices": [{"message": {"content": "Short explanation."}}]}

    cfg = LLMConfig(provider="openai", endpoint="https://llm.example.test/v1", model="any-model", api_key="sk-test")
    report = analyze("oats, honey", llm=cfg, llm_transport=transport)
    assert report["llm"]["status"] == "ok"
    assert seen["url"] == "https://llm.example.test/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer sk-test"
    assert seen["payload"]["temperature"] == 0
    assert "sk-test" not in json.dumps(report)


def test_invalid_endpoint_and_missing_model(analyze):
    bad = LLMConfig(provider="ollama", endpoint="file:///etc/passwd", model="m")
    assert analyze("oats", llm=bad)["llm"]["status"] == "error"
    no_model = LLMConfig(provider="openai", endpoint="https://x.test/v1", model=None)
    assert analyze("oats", llm=no_model)["llm"]["status"] == "error"


def test_config_from_env_and_timeout_clamp():
    cfg = LLMConfig.from_dict({"provider": "ollama", "timeout_ms": 10}, env={"INGREDIENTGUARD_LLM_API_KEY": "k"})
    assert cfg.endpoint == "http://localhost:11434" and cfg.model == "llama3.2"
    assert cfg.timeout_s == 0.5 and cfg.api_key == "k"
    assert "k" not in repr(cfg)
    assert not LLMConfig.from_dict({}, env={}).enabled


def test_run_verifier_direct_disabled():
    out = run_verifier({"score": 1}, [], LLMConfig())
    assert out["status"] == "disabled" and out["suggestions"] == []
