"use client";

import { useStore } from "@/lib/store";

/** Session snapshot above the panel wall: what is loaded and what is queued for comparison. */
export default function RaceOverview() {
  const session = useStore((state) => state.selectedSession);
  const laps = useStore((state) => state.laps);
  const selectedLapIds = useStore((state) => state.selectedLapIds);

  return (
    <section
      className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4 py-6"
      aria-labelledby="race-overview-title"
    >
      <div>
        <p className="data-label">Telemetry, strategy, race intelligence</p>
        <h2
          id="race-overview-title"
          className="mt-2 font-sans text-data-2xl font-normal text-race-text"
        >
          Every lap. <span className="text-race-muted">In context.</span>
        </h2>
      </div>
      <dl className="flex flex-wrap gap-x-8 gap-y-4">
        <div>
          <dt className="data-label">Session</dt>
          <dd className="mt-2 text-data-md text-race-text">
            {session?.circuit_name || "Awaiting selection"}
          </dd>
        </div>
        <div>
          <dt className="data-label">Laps loaded</dt>
          <dd className="data-value mt-2 text-data-lg">
            {laps.length.toString().padStart(2, "0")}
          </dd>
        </div>
        <div>
          <dt className="data-label">For comparison</dt>
          <dd className="data-value mt-2 text-data-lg">
            {selectedLapIds.length.toString().padStart(2, "0")}
          </dd>
        </div>
      </dl>
    </section>
  );
}
