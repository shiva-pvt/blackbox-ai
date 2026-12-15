# Changelog

All notable changes to **BlackBox AI** are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - 2026-12-15

### Added
- **Adaptics 2026 Open Innovation Edition:** Branded and packaged as **BlackBox AI: Evidence-Gated Autonomous Incident Responder** by **GNANASHIVA K P** (`github.com/shiva-pvt/blackbox-ai`, `gnanashiva07@gmail.com`).
- `docs/ADAPTICS_2026_SUBMISSION.md`: Complete Adaptics 2026 Open Innovation Hackathon submission brief, problem statement, 5-stage workflow, impact targets, and safeguards.
- Frontend branding updates in `frontend/src/app/layout.tsx` and `frontend/src/components/TopBar.tsx`.

## [0.1.0] - 2026-12-01

### Added
- Core engine: deterministic incident fixture, evidence-gated investigation state machine, DataHub integration, FastAPI backend, and Next.js command-center frontend.
- Dual DataHub read transports — official MCP Server and embedded Agent Context Kit — alongside GraphQL, with per-fact transport provenance (`EvidenceItem.transport`).
- DataHub writeback: `raiseIncident` at confirmed root cause, `updateIncidentStatus` to `RESOLVED/FIXED` after verified repair, plus durable remediation note and `blackbox-remediated` tag.
- Autonomous repair path: isolated git worktree + `difflib` patch, warehouse rebuild, full 32-invariant re-run, and opt-in (`BLACKBOX_CREATE_PR`, default off) GitHub PR publication isolated after verification.
- Deterministic eval harness: seeded incident, no-incident control, bad-repair rejection, and DataHub ablation.
- Evidence-gate enforcement: machine-validated asset/field citations, ratio agreement checks, target-transform lineage binding, and full-suite pass requirement (`verify_repair`).
- Read-only SQL sandboxing: `run_sql` denylist plus DuckDB-level `enable_external_access=false`.
- Optional Arize Phoenix / OpenTelemetry tracing (`BLACKBOX_TRACING`, default off) with regression tests.
- `make judge-check`: deterministic, keyless verification script mirroring CI (unit tests, healthy 32/32 invariants, frontend lint/build, tracked-secret scan).
