import { useEffect, useState } from "react";
import { StreamChat, Channel as StreamChannel } from "stream-chat";
import {
  Chat,
  Channel,
  MessageList,
  MessageInput,
  Window,
} from "stream-chat-react";

interface Props {
  apiKey: string;
  userId: string;
  token: string;
  channelId: string;
}

export function ChatPanel({ apiKey, userId, token, channelId }: Props) {
  const [chatClient, setChatClient] = useState<StreamChat | null>(null);
  const [channel, setChannel] = useState<StreamChannel | null>(null);

  useEffect(() => {
    const client = StreamChat.getInstance(apiKey);
    let didCancel = false;

    async function connect() {
      await client.connectUser({ id: userId, name: "LightLens User" }, token);
      if (didCancel) return;

      const ch = client.channel("messaging", channelId);
      await ch.watch();
      if (didCancel) return;

      setChatClient(client);
      setChannel(ch);
    }

    connect();

    return () => {
      didCancel = true;
      client.disconnectUser();
      setChatClient(null);
      setChannel(null);
    };
  }, [apiKey, userId, token, channelId]);

  if (!chatClient || !channel) {
    return null;
  }

  return (
    <Chat client={chatClient} theme="str-chat__theme-dark">
      <Channel channel={channel}>
        <Window>
          <MessageList />
          <MessageInput />
        </Window>
      </Channel>
    </Chat>
  );
}
