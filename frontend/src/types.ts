export interface Detection {
  name: string;
  confidence: number;
  position: string;
  size: string;
}

export interface YoloUpdate {
  summary: string;
  detections: Detection[];
  count: number;
}

export interface DepthRegion {
  label: string;
  depth_category: string;
  distance_m: number;
}

export interface MidasUpdate {
  summary: string;
  path_clearance: string;
  scene_type: string;
  regions: DepthRegion[];
}

export interface NavObject {
  name: string;
  distance_m: number;
  clock_direction: string;
  steps: number;
  grid_label: string;
}

export interface NavigationUpdate {
  summary: string;
  path_clearance: string;
  best_clear_direction: string | null;
  obstacles_in_path: string[];
  objects: NavObject[];
}

export interface ProcessorMessage {
  type: "processor_update";
  processor: "yolo" | "midas" | "navigation";
  data: YoloUpdate | MidasUpdate | NavigationUpdate;
  timestamp: number;
}

export interface TranscriptMessage {
  type: "transcript";
  speaker: "user" | "agent";
  text: string;
  timestamp: number;
}

export interface TranscriptEntry {
  speaker: "user" | "agent";
  text: string;
  timestamp: number;
}

export interface TokenResponse {
  api_key: string;
  token: string;
  user_id: string;
  call_id: string;
}

export interface SessionResponse {
  session_id: string;
  call_id: string;
  session_started_at: string;
}
