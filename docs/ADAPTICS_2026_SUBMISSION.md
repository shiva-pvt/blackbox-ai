# Adaptics 2026 Open Innovation Hackathon — Project Submission

**Event:** Adaptics Open Innovation Hackathon (20–22 December 2026)  
**Participation:** Individual / Solo  
**Participant:** GNANASHIVA K P  
**Email:** gnanashiva07@gmail.com  
**GitHub:** [github.com/shiva-pvt](https://github.com/shiva-pvt) · Repository: [shiva-pvt/blackbox-ai](https://github.com/shiva-pvt/blackbox-ai)  
**Project Title:** BlackBox AI: Evidence-Gated Autonomous Incident Responder  
**Domain:** Open Innovation (AI-Driven DevOps & Cloud Reliability)  
**Category / Technology Area:** Artificial Intelligence (Agentic AI), Cloud / DevOps, Web Application  

---

## 1. The Problem

Modern production APIs, microservices, and data pipelines fail silently or unpredictably due to code regressions, schema drift, and bad deployments. Engineering teams lose hours manually correlating scattered logs, tracing root causes, and writing emergency hotfixes under high pressure — while existing AI coding assistants frequently hallucinate patches without proving the underlying failure.

- **Who is affected:** Site Reliability Engineers (SREs), DevOps teams, startups & SMB engineering teams lacking 24/7 incident-response squads, and data & platform teams whose downstream analytics and customer APIs break silently.
- **Why it matters:** Average downtime costs range from \$5,600/min (Gartner, 2014) to nearly \$9,000/min (Ponemon, 2016), and roughly 80% of MTTR goes into identifying which change caused the outage (*The Visible Ops Handbook*).
- **Existing gaps:** Observability tools alert on symptoms without diagnosing code; standard LLM coding agents guess fixes from partial context; no lightweight, auditable gate forces an AI agent to prove root-cause evidence and pass sandbox tests before opening a Pull Request.

---

## 2. Proposed Solution

**BlackBox AI** is an autonomous, evidence-gated incident response web platform implementing a five-stage workflow:

1. **Detect** — Ingests structured error signals, symptom reports, and telemetry from a failing service or pipeline.
2. **Diagnose** — Multi-step AI agent correlates runtime signals against metadata, lineage, and contracts to pinpoint the exact file, field, and regression.
3. **Evidence Gate** — Deterministic validator blocks any root-cause claim unless concrete machine-verified proof (lineage/metadata evidence + quantitative profiling naming the blamed asset and field) is attached.
4. **Verify** — Applies the proposed patch inside an isolated workspace/sandbox, rebuilds the pipeline, and executes the full automated invariant suite (`pytest` — 32/32 checks) plus baseline KPI validation.
5. **Remediate** — Commits the verified fix to a `blackbox/fix-*` branch, opens a ready-to-review GitHub Pull Request (when `BLACKBOX_CREATE_PR=true`), and records the full audit trail and incident resolution for 1-click human approval.

---

## 3. Innovation & Differentiation

- **Deterministic Evidence Gate:** Rather than trusting an LLM to blindly edit production code, BlackBox AI forces the agent to submit structured diagnostic proof and pass an automated reproduction-and-fix test cycle before any remediation is surfaced.
- **Beyond passive alerting (vs. Datadog / PagerDuty):** Moves from alerting to verified, end-to-end automated repair.
- **Beyond generic copilots (vs. ChatGPT / Cursor):** Eliminates manual copy-pasting and hallucinated patches through autonomous lineage/telemetry inspection and mandatory sandbox test execution.
- **Human-in-the-loop safety (vs. blind auto-deploy bots):** Keeps engineers in control with human authorization before repair and clean, reviewable GitHub Pull Requests.

---

## 4. Implementation & Architecture in This Repository

- **Frontend & Live Command Center:** Next.js 16 + React 19 + TypeScript + Tailwind CSS + React Flow (`frontend/`), streaming investigation state live via SSE.
- **Backend & Agent Orchestration:** Python 3.11 + FastAPI + Pydantic (`backend/blackbox/`), implementing an explicit forward-only incident state machine and deterministic tool suite.
- **Context & Lineage Graph:** DataHub OSS v1.7 integration (`backend/blackbox/datahub/`) via official MCP Server, embedded Agent Context Kit, GraphQL, and native Incident writeback.
- **Sandbox & Verification:** Deterministic DuckDB warehouse (`pipeline/`), `pytest` 32-invariant verification suite (`pipeline/invariants/`), isolated git worktree diffing (`backend/blackbox/repair.py`), and opt-in GitHub PR creation.
- **Observability:** Optional OpenTelemetry / Arize Phoenix tracing (`BLACKBOX_TRACING=true`, `backend/blackbox/tracing.py`).

---

## 5. Expected Impact & Safeguards

- **Targets:** 60–75% faster MTTR from alert trigger to verified PR; 100% of opened PRs verified against automated sandbox tests; 0 unverified patches permitted past the Evidence Gate.
- **Safeguards:** Mandatory human authorization before code mutation, path allowlisting (`pipeline/transforms/*.sql`), read-only sandboxed SQL (`enable_external_access=false`), automatic rollback of unverified patches, and optional local secret/PII exclusion in traces.

---

## 6. References & Attribution

- Gartner (2014) and Ponemon Institute (2016): cost of downtime
- Behr, Kim & Spafford: *The Visible Ops Handbook*
- Build with DataHub Agent Architecture — Evidence-Gated Autonomous Incident Response Patterns (upstream Apache-2.0 codebase `alejandro-publius/blackbox-datahub`)
- OWASP Top 10 for LLM Applications (2025/2026) — Guidelines for Safe Agentic Tool Execution
- OpenTelemetry Specification & GitHub REST API Documentation
