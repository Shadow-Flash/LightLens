import { useState } from "react";
import { StreamVideo, StreamCall } from "@stream-io/video-react-sdk";
import { useStreamCall } from "./hooks/useStreamCall";
import { useProcessorUpdates } from "./hooks/useWebSocket";
import { ConnectButton } from "./components/ConnectButton";
import { VideoPanel } from "./components/VideoPanel";
import { ChatPanel } from "./components/ChatPanel";
import { YoloPanel } from "./components/YoloPanel";
import { MidasPanel } from "./components/MidasPanel";
import { NavigationPanel } from "./components/NavigationPanel";
import { TranscriptPanel } from "./components/TranscriptPanel";

export default function App() {
  const { status, error, client, call, credentials, connect, disconnect } =
    useStreamCall();
  const { yolo, midas, navigation, transcript } = useProcessorUpdates(
    status === "connected",
  );
  const [sensorsOpen, setSensorsOpen] = useState(false);

  return (
    <div className="h-screen bg-gray-950 text-white flex flex-col">
      <header className="border-b border-gray-800 px-6 py-3 flex items-center justify-between shrink-0">
        <h1 className="text-xl font-bold tracking-tight">LightLens</h1>
        {status !== "connected" && (
          <ConnectButton
            status={status}
            onConnect={connect}
            onDisconnect={disconnect}
          />
        )}
      </header>

      {error && (
        <div className="mx-6 mt-3 p-2.5 bg-red-900/50 border border-red-700 rounded text-red-200 text-sm shrink-0">
          {error}
        </div>
      )}

      <main className="flex-1 min-h-0">
        {status === "connected" && client && call && credentials ? (
          <StreamVideo client={client}>
            <StreamCall call={call}>
              <div className="flex h-full">
                {/* Left: Video + Chat */}
                <div className="flex-1 min-w-0 flex flex-col">
                  <div className="flex-1 min-h-0">
                    <VideoPanel onLeave={disconnect} />
                  </div>
                  <div className="h-48 shrink-0 border-t border-gray-800">
                    <ChatPanel
                      apiKey={credentials.apiKey}
                      userId={credentials.userId}
                      token={credentials.token}
                      channelId={credentials.callId}
                    />
                  </div>
                </div>

                {/* Right: Transcript + collapsible Sensors */}
                <div className="shrink-0 border-l border-gray-800 flex flex-col h-full">
                  {/* Transcript — always visible */}
                  <div className="w-72 flex-1 min-h-0 p-3">
                    <TranscriptPanel entries={transcript} />
                  </div>

                  {/* Sensors toggle + panel */}
                  <div className="border-t border-gray-800">
                    <button
                      onClick={() => setSensorsOpen((o) => !o)}
                      className="w-full px-3 py-1.5 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-gray-400 hover:text-gray-200 hover:bg-gray-800/50 transition-colors"
                    >
                      <span>Sensors</span>
                      <span className="text-base leading-none">
                        {sensorsOpen ? "\u25BC" : "\u25B2"}
                      </span>
                    </button>
                    {sensorsOpen && (
                      <div className="w-72 px-3 pb-3 space-y-2 max-h-72 overflow-y-auto">
                        <YoloPanel data={yolo} />
                        <MidasPanel data={midas} />
                        <NavigationPanel data={navigation} />
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </StreamCall>
          </StreamVideo>
        ) : status === "connecting" ? (
          <div className="flex items-center justify-center h-64 text-gray-400">
            <p>Connecting to visual assistance session...</p>
          </div>
        ) : (
          <div className="flex items-center justify-center h-64 text-gray-500">
            <p>Press Connect to start a visual assistance session.</p>
          </div>
        )}
      </main>
    </div>
  );
}
