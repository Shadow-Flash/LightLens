import { useState, useCallback, useRef } from "react";
import { StreamVideoClient } from "@stream-io/video-react-sdk";
import { getStreamToken, startSession, closeSession } from "../api";

type CallStatus = "idle" | "connecting" | "connected";

export interface StreamCredentials {
  apiKey: string;
  token: string;
  userId: string;
  callId: string;
}

export function useStreamCall() {
  const [status, setStatus] = useState<CallStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [client, setClient] = useState<StreamVideoClient | null>(null);
  const [call, setCall] = useState<ReturnType<StreamVideoClient["call"]> | null>(null);
  const [credentials, setCredentials] = useState<StreamCredentials | null>(null);
  const sessionIdRef = useRef<string | null>(null);

  const connect = useCallback(async () => {
    try {
      setStatus("connecting");
      setError(null);

      // 1. Get Stream credentials from backend
      const { api_key, token, user_id, call_id } = await getStreamToken();
      setCredentials({ apiKey: api_key, token, userId: user_id, callId: call_id });

      // 2. Create Stream client
      const newClient = new StreamVideoClient({
        apiKey: api_key,
        user: { id: user_id, name: "LightLens User" },
        token,
      });
      setClient(newClient);

      // 3. Create and join call
      const newCall = newClient.call("default", call_id);
      setCall(newCall);
      await newCall.join({ create: false });

      // 4. Tell backend agent to join the same call
      const session = await startSession(call_id);
      sessionIdRef.current = session.session_id;

      setStatus("connected");
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : "Connection failed";
      setError(message);
      setStatus("idle");
    }
  }, []);

  const disconnect = useCallback(async () => {
    try {
      if (sessionIdRef.current) {
        await closeSession(sessionIdRef.current);
        sessionIdRef.current = null;
      }

      if (call) {
        await call.leave();
        setCall(null);
      }

      if (client) {
        await client.disconnectUser();
        setClient(null);
      }

      setCredentials(null);
      setStatus("idle");
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : "Disconnect failed";
      setError(message);
      setStatus("idle");
    }
  }, [call, client]);

  return { status, error, client, call, credentials, connect, disconnect };
}
