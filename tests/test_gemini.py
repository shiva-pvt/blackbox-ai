"""Unit tests for Gemini LLM provider support in the investigation loop."""

from __future__ import annotations

import json
from types import SimpleNamespace

from blackbox.agent import investigator
from blackbox.config import Settings
from blackbox.models import IncidentStage, IncidentState


def test_active_llm_provider_prefers_gemini_when_key_present() -> None:
    s = Settings(
        _env_file=None,
        llm_provider="auto",
        adaption_api_key="",
        gemini_api_key="AIzaSyTestKey123",
        anthropic_api_key="sk-ant-test",
    )
    assert s.active_llm_provider == "gemini"


def test_active_llm_provider_respects_explicit_override() -> None:
    s = Settings(
        _env_file=None,
        llm_provider="anthropic",
        gemini_api_key="AIzaSyTestKey123",
        anthropic_api_key="sk-ant-test",
    )
    assert s.active_llm_provider == "anthropic"


def test_gemini_declarations_map_input_schema() -> None:
    decls = investigator._gemini_declarations()
    assert decls
    for d in decls:
        assert "name" in d and "description" in d and "parametersJsonSchema" in d
        assert "input_schema" not in d


def test_run_gemini_turns_executes_tool_call_and_finishes(tmp_path, monkeypatch) -> None:
    state = IncidentState(id="inc_gem_test", report_text="Revenue jumped 100x")
    calls: list[dict] = []

    class DummyExecutor:
        finished = False

        def dispatch(self, name: str, args: dict) -> str:
            calls.append({"name": name, "args": args})
            if name == "finish":
                self.finished = True
                state.stage = IncidentStage.NO_INCIDENT
            return json.dumps({"ok": True})

    responses = iter(
        [
            SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "role": "model",
                                "parts": [
                                    {"text": "Checking metric history."},
                                    {
                                        "functionCall": {"name": "get_metric_history", "args": {}},
                                        "thoughtSignature": "sig-123",
                                    },
                                ],
                            },
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 25},
                },
            ),
            SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "role": "model",
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "finish",
                                            "args": {"summary": "All clear"},
                                        }
                                    }
                                ],
                            },
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 15},
                },
            ),
        ]
    )

    monkeypatch.setattr(investigator.httpx, "post", lambda *a, **kw: next(responses))
    monkeypatch.setattr(investigator.settings, "gemini_api_key", "AIzaSyTestKey123")

    logs: list[dict] = []
    executor = DummyExecutor()
    investigator._run_gemini_turns(
        state,
        executor,
        [{"role": "user", "content": "Investigate"}],
        logs.append,
    )

    assert executor.finished is True
    assert [c["name"] for c in calls] == ["get_metric_history", "finish"]
    assert any(entry.get("provider") == "gemini" for entry in logs)
