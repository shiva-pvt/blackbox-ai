"""Unit tests for the Adaption LLM provider integration."""

from __future__ import annotations

import json
from types import SimpleNamespace

from blackbox.agent import investigator
from blackbox.config import Settings
from blackbox.models import IncidentState


def test_active_llm_provider_prefers_adaption_in_auto():
    s = Settings(
        _env_file=None,
        llm_provider="auto",
        adaption_api_key="pt_live_test",
        gemini_api_key="AIzaSyTest",
        anthropic_api_key="sk-ant-test",
    )
    assert s.active_llm_provider == "adaption"
    assert s.has_llm_key is True


def test_active_llm_provider_respects_explicit_override():
    s = Settings(
        _env_file=None,
        llm_provider="gemini",
        adaption_api_key="pt_live_test",
        gemini_api_key="AIzaSyTest",
    )
    assert s.active_llm_provider == "gemini"


def test_adaption_tools_format():
    tools = investigator._adaption_tools()
    assert len(tools) > 0
    for t in tools:
        assert t["type"] == "function"
        assert "name" in t["function"]
        assert "parameters" in t["function"]


def test_run_adaption_turns_tool_loop(monkeypatch):
    calls: list[dict] = []

    class FakeResp:
        def __init__(self, payload: dict):
            self.status_code = 200
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self) -> dict:
            return self._payload

    responses = [
        FakeResp(
            {
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "declare_no_incident",
                                        "arguments": json.dumps({"summary": "ok"}),
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }
        ),
        FakeResp(
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "Done."},
                    }
                ],
                "usage": {"prompt_tokens": 15, "completion_tokens": 3},
            }
        ),
    ]

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json})
        return responses.pop(0)

    monkeypatch.setattr(investigator.httpx, "post", fake_post)
    monkeypatch.setattr(investigator.settings, "adaption_api_key", "pt_live_test")
    monkeypatch.setattr(investigator.settings, "adaption_model", "qwen3.5-397b")
    monkeypatch.setattr(
        investigator.settings, "adaption_base_url", "https://api.prod.adaptionlabs.ai"
    )

    state = IncidentState(report_text="Test")
    dispatched: list[tuple[str, dict]] = []

    class FakeExecutor:
        finished = False

        def dispatch(self, name: str, args: dict) -> str:
            dispatched.append((name, args))
            self.finished = True
            return json.dumps({"ok": True})

    logs: list[dict] = []
    investigator._run_adaption_turns(
        state,
        FakeExecutor(),
        [{"role": "user", "content": "Check"}],
        logs.append,
    )

    assert len(calls) == 1
    assert calls[0]["url"] == "https://api.prod.adaptionlabs.ai/api/v1/chat/completions"
    assert calls[0]["headers"]["Authorization"] == "Bearer pt_live_test"
    assert dispatched == [("declare_no_incident", {"summary": "ok"})]
    assert any(entry.get("provider") == "adaption" for entry in logs)
    assert isinstance(SimpleNamespace(**calls[0]["json"]).tools, list)


def test_run_adaption_retries_on_429_rate_limit(monkeypatch):
    sleeps: list[float] = []

    class FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)
            self.headers = {}

        def json(self) -> dict:
            return self._payload

    responses = [
        FakeResp(
            429,
            {
                "error": {
                    "message": "Inference rate limit reached for this user; retry after 60 seconds",
                    "type": "rate limit error",
                }
            },
        ),
        FakeResp(
            200,
            {
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "declare_no_incident",
                                        "arguments": json.dumps({"summary": "ok"}),
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        ),
    ]

    monkeypatch.setattr(investigator.httpx, "post", lambda *a, **kw: responses.pop(0))
    monkeypatch.setattr(investigator.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(investigator.settings, "adaption_api_key", "pt_live_test")
    monkeypatch.setattr(investigator.settings, "adaption_model", "qwen3.5-397b")
    monkeypatch.setattr(
        investigator.settings, "adaption_base_url", "https://api.prod.adaptionlabs.ai"
    )

    state = IncidentState(report_text="Test")

    class FakeExecutor:
        finished = False

        def dispatch(self, name: str, args: dict) -> str:
            self.finished = True
            return json.dumps({"ok": True})

    logs: list[dict] = []
    ex = FakeExecutor()
    investigator._run_adaption_turns(
        state,
        ex,
        [{"role": "user", "content": "Check"}],
        logs.append,
    )

    assert ex.finished is True
    assert sleeps == [62.0]
    assert any(entry.get("retry") == 1 and entry.get("status") == 429 for entry in logs)
