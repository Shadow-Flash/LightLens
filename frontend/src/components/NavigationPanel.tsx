import { ProcessorPanel } from "./ProcessorPanel";
import type { NavigationUpdate } from "../types";

const CLEARANCE_STYLES: Record<string, string> = {
  clear: "text-green-400",
  caution: "text-yellow-400",
  blocked: "text-red-400",
};

export function NavigationPanel({ data }: { data: NavigationUpdate | null }) {
  if (!data) {
    return (
      <ProcessorPanel title="Navigation" color="border-green-500">
        <p className="text-gray-500 italic">Waiting...</p>
      </ProcessorPanel>
    );
  }

  return (
    <ProcessorPanel title="Navigation" color="border-green-500">
      <p
        className={`font-bold text-xs mb-1 ${CLEARANCE_STYLES[data.path_clearance] ?? "text-gray-300"}`}
      >
        Path: {data.path_clearance.toUpperCase()}
      </p>
      {data.objects.length > 0 && (
        <div className="space-y-0.5">
          {data.objects.map((o, i) => (
            <div key={i} className="text-gray-300">
              {o.name}{" "}
              <span className="text-gray-500">
                {o.distance_m}m &middot; {o.clock_direction} &middot; {o.steps}
                {o.steps === 1 ? " step" : " steps"}
              </span>
            </div>
          ))}
        </div>
      )}
    </ProcessorPanel>
  );
}
