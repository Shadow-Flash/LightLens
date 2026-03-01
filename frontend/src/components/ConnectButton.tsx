interface Props {
  status: "idle" | "connecting" | "connected";
  onConnect: () => void;
  onDisconnect: () => void;
}

export function ConnectButton({ status, onConnect, onDisconnect }: Props) {
  if (status === "connecting") {
    return (
      <button
        disabled
        className="px-6 py-2 bg-gray-600 text-white rounded-lg cursor-wait"
      >
        Connecting...
      </button>
    );
  }

  if (status === "connected") {
    return (
      <button
        onClick={onDisconnect}
        className="px-6 py-2 bg-red-600 hover:bg-red-700 text-white rounded-lg transition cursor-pointer"
      >
        End Call
      </button>
    );
  }

  return (
    <button
      onClick={onConnect}
      className="px-6 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg transition cursor-pointer"
    >
      Connect
    </button>
  );
}
