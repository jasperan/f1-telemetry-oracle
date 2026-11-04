"use client";

import clsx from "clsx";
import { useStore } from "@/lib/store";

/** Header connection chip, driven by the same WebSocket state the panels use. */
export default function ConnectionStatus() {
  const connected = useStore((s) => s.wsConnected);

  return (
    <div className="flex items-center gap-2 status-pill" role="status">
      <span
        className={clsx(
          "w-1.5 h-1.5 rounded-full",
          connected ? "bg-accent-positive" : "bg-race-muted/60"
        )}
        aria-hidden="true"
      />
      <span className="text-data-xs font-sans text-race-muted">
        {connected ? "Live" : "Offline"}
      </span>
    </div>
  );
}
