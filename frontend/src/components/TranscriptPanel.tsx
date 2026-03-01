import { useEffect, useRef } from "react";
import type { TranscriptEntry } from "../types";

interface Props {
  entries: TranscriptEntry[];
}

export function TranscriptPanel({ entries }: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);

  const lastText = entries.length > 0 ? entries[entries.length - 1].text : "";

  useEffect(() => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [entries.length, lastText]);

  return (
    <div className="h-full flex flex-col border-l-2 border-violet-500 bg-gray-900/80 rounded p-3">
      <h2 className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider mb-2 shrink-0">
        Transcript
      </h2>
      {entries.length === 0 ? (
        <p className="text-gray-600 italic text-xs">Waiting for speech...</p>
      ) : (
        <div
          ref={scrollRef}
          className="flex-1 min-h-0 overflow-y-auto space-y-1.5 text-xs leading-relaxed text-gray-200"
        >
          {entries.map((e, i) => (
            <div key={i}>
              <span
                className={
                  e.speaker === "user"
                    ? "text-violet-400 font-semibold"
                    : "text-emerald-400 font-semibold"
                }
              >
                {e.speaker === "user" ? "You" : "Agent"}:
              </span>{" "}
              <span>{e.text}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
