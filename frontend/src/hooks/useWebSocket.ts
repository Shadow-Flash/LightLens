import { useEffect, useRef, useCallback, useState } from "react";
import type {
  YoloUpdate,
  MidasUpdate,
  NavigationUpdate,
  ProcessorMessage,
  TranscriptMessage,
  TranscriptEntry,
} from "../types";

export function useProcessorUpdates(connected: boolean) {
  const [yolo, setYolo] = useState<YoloUpdate | null>(null);
  const [midas, setMidas] = useState<MidasUpdate | null>(null);
  const [navigation, setNavigation] = useState<NavigationUpdate | null>(null);
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);
  const wsRef = useRef<WebSocket | null>(null);

  const clear = useCallback(() => {
    setYolo(null);
    setMidas(null);
    setNavigation(null);
    setTranscript([]);
  }, []);

  useEffect(() => {
    if (!connected) {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      return;
    }

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${protocol}//${window.location.host}/ws`);
    wsRef.current = ws;

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);

        if (msg.type === "transcript") {
          const t = msg as TranscriptMessage;
          setTranscript((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.speaker === t.speaker) {
              const updated = [...prev];
              updated[updated.length - 1] = {
                ...last,
                text: last.text + " " + t.text,
                timestamp: t.timestamp,
              };
              return updated;
            }
            return [
              ...prev,
              { speaker: t.speaker, text: t.text, timestamp: t.timestamp },
            ];
          });
          return;
        }

        if (msg.type !== "processor_update") return;
        const pm = msg as ProcessorMessage;

        switch (pm.processor) {
          case "yolo":
            setYolo(pm.data as YoloUpdate);
            break;
          case "midas":
            setMidas(pm.data as MidasUpdate);
            break;
          case "navigation":
            setNavigation(pm.data as NavigationUpdate);
            break;
        }
      } catch {
        /* ignore malformed messages */
      }
    };

    const interval = setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send("ping");
      }
    }, 30000);

    return () => {
      clearInterval(interval);
      ws.close();
    };
  }, [connected]);

  return { yolo, midas, navigation, transcript, clear };
}
