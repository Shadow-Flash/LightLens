import { ProcessorPanel } from "./ProcessorPanel";
import type { MidasUpdate } from "../types";

const DEPTH_COLORS: Record<string, string> = {
  "very close": "bg-red-900/70 text-red-200",
  near: "bg-orange-900/70 text-orange-200",
  "mid-range": "bg-yellow-900/60 text-yellow-200",
  far: "bg-green-900/60 text-green-200",
};

export function MidasPanel({ data }: { data: MidasUpdate | null }) {
  if (!data) {
    return (
      <ProcessorPanel title="Depth" color="border-blue-500">
        <p className="text-gray-500 italic">Waiting...</p>
      </ProcessorPanel>
    );
  }

  return (
    <ProcessorPanel title="Depth" color="border-blue-500">
      <div className="grid grid-cols-3 gap-0.5">
        {data.regions.map((r) => (
          <div
            key={r.label}
            className={`text-center rounded px-1 py-1 ${DEPTH_COLORS[r.depth_category] ?? "bg-gray-800 text-gray-300"}`}
          >
            <div className="text-[10px] opacity-70 truncate">{r.label}</div>
            <div className="text-xs font-semibold">{r.distance_m}m</div>
          </div>
        ))}
      </div>
    </ProcessorPanel>
  );
}
