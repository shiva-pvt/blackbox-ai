"""The investigation loop: Claude drives strategy; deterministic tools produce facts;
the state machine + evidence gates keep it honest."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import httpx
from anthropic import Anthropic

from .. import repair, tracing, warehouse
from ..config import settings
from ..models import IncidentStage, IncidentState
from ..store import IncidentStore
from .prompts import SYSTEM_PROMPT
from .tools import TOOL_SCHEMAS, ToolExecutor

MAX_TURNS = 60
MAX_NUDGES = 2
RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
MAX_HTTP_RETRIES = 6


def _retry_delay_seconds(resp: Any, attempt: int) -> float:
    """Compute wait duration from Retry-After header, message body, or exponential backoff."""
    headers = getattr(resp, "headers", None) or {}
    retry_after = headers.get("retry-after") or headers.get("Retry-After")
    if retry_after:
        try:
            return min(max(float(retry_after), 1.0) + 1.0, 70.0)
        except ValueError:
            pass
    body = getattr(resp, "text", "") or ""
    m = re.search(r"retry\s+after\s+(\d+)\s*seconds?", body, re.IGNORECASE)
    if m:
        return min(max(float(m.group(1)), 1.0) + 2.0, 70.0)
    return min(10.0 * (2**attempt), 65.0)


def _post_with_retry(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_payload: dict[str, Any],
    log: Callable[[dict[str, Any]], None] | None = None,
    provider: str = "",
) -> Any:
    """POST to an LLM endpoint with automatic retry on HTTP 429/5xx and transport errors."""
    kwargs: dict[str, Any] = {"json": json_payload, "timeout": 120.0}
    if headers is not None:
        kwargs["headers"] = headers
    if params is not None:
        kwargs["params"] = params

    last_resp = None
    for attempt in range(MAX_HTTP_RETRIES + 1):
        try:
            resp = httpx.post(url, **kwargs)
        except httpx.HTTPError as exc:
            if attempt >= MAX_HTTP_RETRIES:
                raise RuntimeError(f"{provider or 'LLM'} network error: {exc}") from exc
            wait = min(5.0 * (attempt + 1), 30.0)
            if log:
                log({"retry": attempt + 1, "provider": provider, "reason": type(exc).__name__, "wait_s": wait})
            time.sleep(wait)
            continue

        last_resp = resp
        if resp.status_code not in RETRYABLE_STATUS_CODES or attempt >= MAX_HTTP_RETRIES:
            return resp
        wait = _retry_delay_seconds(resp, attempt)
        if log:
            log({"retry": attempt + 1, "provider": provider, "status": resp.status_code, "wait_s": wait})
        time.sleep(wait)
    return last_resp

TERMINAL_OK = {
    IncidentStage.WRITEBACK_COMPLETE,
    IncidentStage.VERIFIED,
    IncidentStage.NO_INCIDENT,
}


def run_investigation(
    incident_id: str, store: IncidentStore, pause_before_repair: bool = True
) -> IncidentState:
    """Phase 1: investigate up to a confirmed root cause (or NO_INCIDENT).
    With pause_before_repair=False it continues straight through repair+verify."""
    state = store.get(incident_id)
    if state is None:
        raise ValueError(f"unknown incident {incident_id}")

    executor = ToolExecutor(state, store, allow_repair=not pause_before_repair)

    # Pre-flight deterministic context (before/after story needs a 'before')
    try:
        state.metric_before = warehouse.get_metric_snapshot()
    except Exception as e:
        state.error = f"warehouse unavailable: {e}"
        state.stage = IncidentStage.FAILED
        store.save(state)
        return state
    state.tests_before = warehouse.run_invariants()
    store.save(state)

    if pause_before_repair:
        goal = (
            "Investigate until you either confirm the root cause (confirm_root_cause) or conclude "
            "there is no incident. Once confirm_root_cause is ACCEPTED, call finish(...) with your "
            "investigation report — the operator will authorize the repair phase separately."
        )
    else:
        goal = (
            "Investigate, confirm the root cause, repair it, and verify end-to-end. "
            "End with finish(...) only after verification (or declare no incident)."
        )
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": (
                f"INCIDENT REPORT (from on-call): “{state.report_text}”\n\n"
                f"{goal}\n\nStart by locating the affected asset in DataHub and quantifying the symptom."
            ),
        }
    ]
    return _run_loop(state, store, executor, messages, phase="investigation")


def run_repair_phase(incident_id: str, store: IncidentStore) -> IncidentState:
    """Phase 2: operator-authorized repair for an incident with a confirmed root cause."""
    state = store.get(incident_id)
    if state is None:
        raise ValueError(f"unknown incident {incident_id}")
    if state.root_cause is None:
        raise ValueError("no confirmed root cause — cannot start repair phase")

    executor = ToolExecutor(state, store, allow_repair=True)
    rc = state.root_cause
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": (
                "REPAIR PHASE AUTHORIZED by operator.\n\n"
                f"Confirmed root cause: {rc.summary}\nAsset: {rc.asset_urn}\nField: {rc.field}\n"
                f"Detail: {rc.detail}\n\n"
                f"Evidence already collected (ids): {[e.id for e in state.evidence][-20:]}\n\n"
                "Read the relevant transformation source, design the minimal principled fix, and use "
                "propose_repair. The system will rebuild the warehouse and run the full invariant "
                "suite. Iterate until verification passes, then call finish(...) with the resolution "
                "report."
            ),
        }
    ]
    return _run_loop(state, store, executor, messages, phase="repair")


def _dispatch_tool(
    state: IncidentState,
    executor: ToolExecutor,
    turn: int,
    name: str,
    args: dict[str, Any],
    log: Callable[[dict[str, Any]], None],
) -> str:
    """Execute one deterministic tool call inside a tracing span and log it."""
    with tracing.span(
        f"tool.{name}",
        kind=tracing.TOOL,
        **{"tool.name": name, "incident.turn": turn, "incident.stage": state.stage.value},
    ) as sp:
        out = executor.dispatch(name, args)
        sp.set_attribute("tool.result_chars", len(out))
        sp.set_attribute("incident.stage_after", state.stage.value)
        sp.set_attribute("incident.evidence_count", len(state.evidence))
    log({"turn": turn, "tool_result_for": name, "result": out[:1500]})
    return out


def _adaption_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": s["name"],
                "description": s["description"],
                "parameters": s["input_schema"],
            },
        }
        for s in TOOL_SCHEMAS
    ]


def _run_adaption_turns(
    state: IncidentState,
    executor: ToolExecutor,
    messages: list[dict[str, Any]],
    log: Callable[[dict[str, Any]], None],
) -> None:
    if not settings.adaption_api_key:
        raise ValueError("ADAPTION_API_KEY is not configured")

    url = f"{settings.adaption_base_url.rstrip('/')}/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.adaption_api_key}",
        "Content-Type": "application/json",
        "User-Agent": "blackbox-ai/0.1",
    }
    chat_messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *({"role": m["role"], "content": str(m["content"])} for m in messages),
    ]
    tools_payload = _adaption_tools()
    nudges = 0

    for turn in range(MAX_TURNS):
        if executor.finished:
            break
        payload = {
            "model": settings.adaption_model,
            "messages": chat_messages,
            "tools": tools_payload,
            "max_tokens": 8192,
        }
        resp = _post_with_retry(
            url, headers=headers, json_payload=payload, log=log, provider="adaption"
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Adaption API {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"Adaption returned no choices: {str(data)[:400]}")

        choice = choices[0]
        msg = choice.get("message") or {}
        text_out = msg.get("content") or ""
        tool_calls = msg.get("tool_calls") or []
        usage = data.get("usage") or {}

        parsed_tools = []
        for tc in tool_calls:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args_dict = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                args_dict = {}
            parsed_tools.append((tc.get("id", ""), fn.get("name", ""), args_dict))

        log(
            {
                "turn": turn,
                "provider": "adaption",
                "stop_reason": choice.get("finish_reason"),
                "text": text_out[:2000],
                "tools": [
                    {"name": name, "input_keys": sorted(args.keys())} for _, name, args in parsed_tools
                ],
                "usage": {
                    "in": usage.get("prompt_tokens"),
                    "out": usage.get("completion_tokens"),
                },
            }
        )
        chat_messages.append(msg)

        if not parsed_tools:
            if executor.finished:
                break
            nudges += 1
            if nudges > MAX_NUDGES:
                break
            chat_messages.append(
                {
                    "role": "user",
                    "content": (
                        "Continue the investigation with tool calls. "
                        "When fully done, call finish(...)."
                    ),
                }
            )
            continue

        for call_id, name, args in parsed_tools:
            out = _dispatch_tool(state, executor, turn, name, args, log)
            chat_messages.append({"role": "tool", "tool_call_id": call_id, "content": out})


def _gemini_declarations() -> list[dict[str, Any]]:
    return [
        {
            "name": s["name"],
            "description": s["description"],
            "parametersJsonSchema": s["input_schema"],
        }
        for s in TOOL_SCHEMAS
    ]


def _run_gemini_turns(
    state: IncidentState,
    executor: ToolExecutor,
    messages: list[dict[str, Any]],
    log: Callable[[dict[str, Any]], None],
) -> None:
    if not settings.gemini_api_key:
        raise ValueError("GEMINI_API_KEY is not configured")

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    contents: list[dict[str, Any]] = [
        {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": str(m["content"])}]}
        for m in messages
    ]
    tools_payload = [{"functionDeclarations": _gemini_declarations()}]
    nudges = 0

    for turn in range(MAX_TURNS):
        if executor.finished:
            break
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "tools": tools_payload,
            "contents": contents,
            "generationConfig": {"maxOutputTokens": 8192},
        }
        resp = _post_with_retry(
            url,
            params={"key": settings.gemini_api_key},
            json_payload=payload,
            log=log,
            provider="gemini",
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Gemini API {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini returned no candidates: {str(data)[:400]}")

        cand = candidates[0]
        parts: list[dict[str, Any]] = (cand.get("content") or {}).get("parts") or []
        text_out = " ".join(p["text"] for p in parts if "text" in p and not p.get("thought"))
        tool_calls = [p["functionCall"] for p in parts if "functionCall" in p]
        usage = data.get("usageMetadata") or {}
        log(
            {
                "turn": turn,
                "provider": "gemini",
                "stop_reason": cand.get("finishReason"),
                "text": text_out[:2000],
                "tools": [
                    {"name": tc["name"], "input_keys": sorted((tc.get("args") or {}).keys())}
                    for tc in tool_calls
                ],
                "usage": {
                    "in": usage.get("promptTokenCount"),
                    "out": usage.get("candidatesTokenCount"),
                },
            }
        )
        contents.append({"role": "model", "parts": parts})

        if not tool_calls:
            if executor.finished:
                break
            nudges += 1
            if nudges > MAX_NUDGES:
                break
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Continue the investigation with tool calls. "
                                "When fully done, call finish(...)."
                            )
                        }
                    ],
                }
            )
            continue

        fn_responses = []
        for tc in tool_calls:
            name = tc["name"]
            args = dict(tc.get("args") or {})
            out = _dispatch_tool(state, executor, turn, name, args, log)
            fn_responses.append({"functionResponse": {"name": name, "response": {"result": out}}})
        contents.append({"role": "user", "parts": fn_responses})


def _run_anthropic_turns(
    state: IncidentState,
    executor: ToolExecutor,
    messages: list[dict[str, Any]],
    log: Callable[[dict[str, Any]], None],
) -> None:
    client = Anthropic(api_key=settings.anthropic_api_key, max_retries=8)
    nudges = 0

    for turn in range(MAX_TURNS):
        if executor.finished:
            break
        resp = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=8192,
            system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
            tools=TOOL_SCHEMAS,
            messages=messages,
        )
        tool_uses = [b for b in resp.content if b.type == "tool_use"]
        log(
            {
                "turn": turn,
                "provider": "anthropic",
                "stop_reason": resp.stop_reason,
                "text": " ".join(b.text for b in resp.content if b.type == "text")[:2000],
                "tools": [
                    {"name": t.name, "input_keys": sorted((t.input or {}).keys())} for t in tool_uses
                ],
                "usage": {"in": resp.usage.input_tokens, "out": resp.usage.output_tokens},
            }
        )
        messages.append({"role": "assistant", "content": resp.content})

        if not tool_uses:
            if executor.finished:
                break
            nudges += 1
            if nudges > MAX_NUDGES:
                break
            messages.append(
                {
                    "role": "user",
                    "content": "Continue the investigation with tool calls. When fully done, call finish(...).",
                }
            )
            continue

        results = []
        for tu in tool_uses:
            out = _dispatch_tool(state, executor, turn, tu.name, dict(tu.input or {}), log)
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": out})
        messages.append({"role": "user", "content": results})


def _run_loop(
    state: IncidentState,
    store: IncidentStore,
    executor: ToolExecutor,
    messages: list[dict[str, Any]],
    phase: str,
) -> IncidentState:
    transcript_path = store.root / f"{state.id}.transcript.jsonl"

    def log(entry: dict[str, Any]) -> None:
        with transcript_path.open("a") as f:
            f.write(json.dumps({"phase": phase, **entry}, default=str) + "\n")

    try:
        with tracing.span(
            f"blackbox.{phase}",
            kind=tracing.AGENT,
            **{
                "incident.id": state.id,
                "incident.phase": phase,
                "incident.report": state.report_text[:200],
            },
        ):
            if settings.active_llm_provider == "adaption":
                _run_adaption_turns(state, executor, messages, log)
            elif settings.active_llm_provider == "gemini":
                _run_gemini_turns(state, executor, messages, log)
            else:
                _run_anthropic_turns(state, executor, messages, log)
    except Exception as e:
        state.error = f"{type(e).__name__}: {e}"
        state.stage = IncidentStage.FAILED
        _cleanup_unverified_patch(state)
        store.save(state)
        log({"fatal": state.error})
        return state

    allowed = set(TERMINAL_OK)
    if not executor.allow_repair:
        # phase 1 with operator pause: a confirmed root cause is a successful stop
        allowed.add(IncidentStage.ROOT_CAUSE_CONFIRMED)
    if state.stage not in allowed and state.stage != IncidentStage.FAILED:
        state.error = state.error or f"{phase} phase ended without reaching a verified terminal state"
        state.stage = IncidentStage.FAILED
        _cleanup_unverified_patch(state)
    store.save(state)
    _annotate_outcome(state, phase)
    return state


def _annotate_outcome(state: IncidentState, phase: str) -> None:
    """Pin the deterministic outcomes onto the trace: gate result, invariants,
    restored KPI, writeback. These are the facts a reviewer scans for."""
    rc = state.root_cause
    attrs: dict[str, Any] = {
        f"{phase}.final_stage": state.stage.value,
        "incident.root_cause_confirmed": rc is not None,
        "incident.evidence_items": len(state.evidence),
        "incident.hypotheses": len(state.hypotheses),
    }
    if rc is not None:
        attrs["incident.root_cause_asset"] = rc.asset_urn
        attrs["incident.root_cause_field"] = rc.field
    if state.tests_after is not None:
        t = state.tests_after
        attrs["verification.invariants"] = f"{t.passed}/{t.total}"
        attrs["verification.all_passed"] = t.failed == 0
    if state.metric_after is not None:
        attrs["verification.kpi_anomaly_ratio"] = round(state.metric_after.anomaly_ratio, 4)
    if state.metric_before is not None:
        attrs["symptom.kpi_anomaly_ratio"] = round(state.metric_before.anomaly_ratio, 4)
    if state.writeback is not None:
        attrs["writeback.status"] = state.writeback.status
        attrs["writeback.incident_urn"] = state.writeback.incident_urn
    if state.git_artifact is not None:
        attrs["repair.branch"] = state.git_artifact.branch
        attrs["repair.pr_url"] = state.git_artifact.pr_url
    tracing.annotate(**attrs)
    tracing.shutdown()  # flush before the worker thread exits


def _cleanup_unverified_patch(state: IncidentState) -> None:
    if state.patch and state.patch.status in ("applied", "testing"):
        try:
            repair.revert_patch(state.patch)
            warehouse.rebuild_warehouse()
        except Exception:
            pass
