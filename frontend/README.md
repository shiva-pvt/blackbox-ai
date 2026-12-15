# BlackBox AI — Command Center Frontend

Next.js 16 + React 19 + TypeScript + Tailwind CSS v4 + React Flow command center for **BlackBox AI: Evidence-Gated Autonomous Incident Responder**.

## Features

- **Live SSE Investigation Stream** (`src/hooks/useIncidentStream.ts`): Streams real-time stage transitions, lineage updates, hypotheses, and evidence items from FastAPI (`GET /api/incidents/{id}/events`).
- **Interactive Lineage Graph** (`src/components/LineagePanel.tsx`): Renders upstream table/column lineage from DataHub with live status indicators (`healthy → suspicious → root_cause → repaired`).
- **Evidence & Hypothesis Inspector** (`src/components/RightPanel.tsx`, `EvidenceList.tsx`, `HypothesisList.tsx`): Displays machine-verified tool evidence and eliminated distractors.
- **Human-in-the-Loop Repair & Verification** (`src/components/RootCauseCard.tsx`, `ResolutionCard.tsx`, `DiffView.tsx`): Enforces operator authorization before executing repairs and presents real `difflib` patches, 32/32 invariant results, before/after KPI metrics, and DataHub writeback status.

## Development

```bash
npm ci
npm run dev       # http://localhost:3000
npm run lint      # ESLint
npm run build     # Production build
```

Set `NEXT_PUBLIC_BLACKBOX_API_URL` if the FastAPI backend is not running on `http://localhost:8400`.
