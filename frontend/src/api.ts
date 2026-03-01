import type { TokenResponse, SessionResponse } from "./types";

export async function getStreamToken(): Promise<TokenResponse> {
  const res = await fetch("/api/token", { method: "POST" });
  if (!res.ok) throw new Error("Failed to get token");
  return res.json();
}

export async function startSession(callId: string): Promise<SessionResponse> {
  const res = await fetch("/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ call_id: callId, call_type: "default" }),
  });
  if (!res.ok) throw new Error("Failed to start session");
  return res.json();
}

export async function closeSession(sessionId: string): Promise<void> {
  await fetch(`/sessions/${sessionId}`, { method: "DELETE" });
}
