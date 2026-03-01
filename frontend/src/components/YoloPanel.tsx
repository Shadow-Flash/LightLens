import { ProcessorPanel } from "./ProcessorPanel";
import type { YoloUpdate } from "../types";

export function YoloPanel({ data }: { data: YoloUpdate | null }) {
  if (!data) {
    return (
      <ProcessorPanel title="Objects" color="border-yellow-500">
        <p className="text-gray-500 italic">Waiting...</p>
      </ProcessorPanel>
    );
  }

  return (
    <ProcessorPanel title="Objects" color="border-yellow-500">
      {data.detections.length === 0 ? (
        <p className="text-gray-500">None detected</p>
      ) : (
        <div className="space-y-0.5">
          {data.detections.map((d, i) => (
            <div key={i} className="flex items-center justify-between gap-2">
              <span className="text-gray-100 truncate">{d.name}</span>
              <span className="text-gray-400 text-[11px] whitespace-nowrap">
                {(d.confidence * 100).toFixed(0)}% &middot; {d.position}
              </span>
            </div>
          ))}
        </div>
      )}
    </ProcessorPanel>
  );
}
