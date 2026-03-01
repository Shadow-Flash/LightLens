import {
  SpeakerLayout,
  CallControls,
  StreamTheme,
} from "@stream-io/video-react-sdk";

interface Props {
  onLeave: () => void;
}

export function VideoPanel({ onLeave }: Props) {
  return (
    <StreamTheme>
      <div className="flex flex-col h-full">
        <div className="flex-1 min-h-0">
          <SpeakerLayout />
        </div>
        <div className="py-2">
          <CallControls onLeave={onLeave} />
        </div>
      </div>
    </StreamTheme>
  );
}
