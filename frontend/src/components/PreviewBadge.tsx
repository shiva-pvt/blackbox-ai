"use client";

import { FlaskConical } from "lucide-react";

const STAGES = [
  { id: "intake", label: "Intake" },
  { id: "investigating", label: "Investigating" },
  { id: "rootcause", label: "Root Cause" },
  { id: "resolved", label: "Resolved" },
] as const;

/**
 * Watermark badge + stage switcher for interactive demo / preview mode.
 * MUST be rendered whenever placeholder fixtures are on screen.
 */
export function PreviewBadge({
  variant,
  onSelectStage,
}: {
  variant?: string;
  onSelectStage?: (stage: "intake" | "investigating" | "rootcause" | "resolved") => void;
}) {
  return (
    <div className="fixed right-4 bottom-4 z-50 flex flex-wrap items-center gap-2 rounded-md border-2 border-dashed border-amber-400/70 bg-zinc-950/95 px-3 py-2 shadow-lg backdrop-blur">
      <FlaskConical className="size-4 text-amber-400" />
      <span className="text-xs font-bold tracking-[0.14em] text-amber-400">
        PREVIEW DATA
      </span>
      {onSelectStage ? (
        <div className="flex items-center gap-1 pl-1">
          {STAGES.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => onSelectStage(s.id)}
              className={`rounded px-1.5 py-0.5 font-mono text-[10px] transition ${
                variant === s.id
                  ? "bg-amber-400/20 font-semibold text-amber-300"
                  : "text-zinc-400 hover:bg-zinc-800 hover:text-zinc-200"
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>
      ) : (
        <>
          {variant && (
            <span className="font-mono text-[10px] text-zinc-500">({variant})</span>
          )}
          <span className="text-[10px] text-zinc-500">— not live</span>
        </>
      )}
    </div>
  );
}
