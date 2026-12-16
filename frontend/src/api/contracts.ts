export type Severity = 'low' | 'medium' | 'high';
export type SourceType = 'webcam' | 'rtsp' | 'ip';

export interface Health {
  service: string | null;
  version: string | null;
  timestamp: string | null;
}

export interface SystemStatus {
  modelLoaded: boolean | null;
  monitoringActive: boolean | null;
  classes: string[];
  modelMode?: string | null;
  dummyMode?: boolean | null;
  liveReady?: boolean | null;
  convlstmLoaded?: boolean | null;
  twoStreamLoaded?: boolean | null;
}

export interface PoseAnalysis {
  filename: string | null;
  detectionType: 'Fall' | 'Intrusion';
  detected: boolean;
  framesAnalyzed: number | null;
  events: Array<{ timestampSeconds: number | null }>;
  model: string | null;
  method: string | null;
  experimental: boolean;
  alertsCount: number;
}

export interface TwoStreamDetails {
  name: string;
  framework: string | null;
  loaded: boolean | null;
  rgbLoaded: boolean | null;
  flowLoaded: boolean | null;
  device: string | null;
  classes: string[];
  imageSize: number | null;
  flowChannels: number | null;
  fusionWeights: number[];
  parameters: number | null;
}

export interface ConvlstmDetails {
  name: string;
  loaded: boolean | null;
  status: string | null;
  classes: string[];
  frames: number | null;
  size: number | null;
  channels: number | null;
  parameters: number | null;
}

export interface IntrusionZone {
  x_min: number;
  y_min: number;
  x_max: number;
  y_max: number;
}

export interface ModelInfo {
  name: string;
  kind: string | null;
  loaded: boolean | null;
  classes: string[];
  frames: number | null;
  size: number | null;
  channels: number | null;
  parameters: number | null;
  activeMode?: string | null;
  twoStream?: TwoStreamDetails | null;
  convlstm?: ConvlstmDetails | null;
  intrusionZone?: IntrusionZone | null;
}

export interface Prediction {
  label: string;
  score: number | null;
}

export interface Analysis {
  id: string;
  filename: string | null;
  status: 'completed' | 'failed' | 'unknown';
  modelLoaded: boolean | null;
  label: string | null;
  score: number | null;
  timestamp: string | null;
  elapsed: number | null;
  frames: number | null;
  sequences: number | null;
  predictions: Prediction[];
  clip: { duration: number | null; fps: number | null; width: number | null; height: number | null };
}

export interface ReviewEvent {
  id: string;
  detectionId: string | null;
  filename: string | null;
  label: string | null;
  severity: Severity | null;
  score: number | null;
  timestamp: string | null;
  acknowledged: boolean | null;
  acknowledgedAt: string | null;
}

export interface SourceDraft {
  name: string;
  url: string;
  type: SourceType;
}

export interface Source {
  id: string;
  name: string;
  url: string | null;
  type: SourceType | null;
  status: 'connected' | 'disconnected' | null;
  lastChecked: string | null;
}

export interface SourceProbe {
  status: 'connected' | 'disconnected';
  detail: string | null;
}

export interface FeedEvent {
  label: string;
  score: number | null;
  frame: number | null;
  timestamp: string | null;
  modelLoaded: boolean | null;
  isDummy?: boolean | null;
  modelMode?: string | null;
  detectionStatus?: string | null;
  confirmedAnomaly?: boolean | null;
  consecutiveCount?: number | null;
  consecutiveRequired?: number | null;
  alertStatus?: string | null;
  cameraStatus?: string | null;
  alarmActive?: boolean | null;
}

export interface MonitorStatus {
  active: boolean;
  source: string | null;
  startedAt: string | null;
  frames: number | null;
  latest: FeedEvent | null;
  cameraStatus?: string | null;
  detectionStatus?: string | null;
  alertStatus?: string | null;
  confirmedAnomaly?: boolean | null;
  modelMode?: string | null;
  isDummy?: boolean | null;
  alarmActive?: boolean | null;
}

export interface FeedHandlers {
  open: () => void;
  event: (event: FeedEvent) => void;
  ended: () => void;
  unavailable: () => void;
}

export interface WorkspaceApi {
  status(signal: AbortSignal): Promise<SystemStatus>;
  model(signal: AbortSignal): Promise<ModelInfo>;
  results(signal: AbortSignal): Promise<Analysis[]>;
  analyze(file: File, signal: AbortSignal, progress: (percent: number | null) => void, mode?: 'auto' | 'two_stream' | 'convlstm'): Promise<Analysis>;
  analyzePose?(file: File, kind: 'fall' | 'intrusion', signal: AbortSignal, progress: (percent: number | null) => void): Promise<PoseAnalysis>;
  removeResult(id: string, signal: AbortSignal): Promise<void>;
  events(signal: AbortSignal): Promise<ReviewEvent[]>;
  pendingEvents(signal: AbortSignal): Promise<number | null>;
  acknowledge(id: string, signal: AbortSignal): Promise<ReviewEvent>;
  removeEvent(id: string, signal: AbortSignal): Promise<void>;
  sources(signal: AbortSignal): Promise<Source[]>;
  addSource(draft: SourceDraft, signal: AbortSignal): Promise<void>;
  editSource(id: string, draft: SourceDraft, signal: AbortSignal): Promise<void>;
  probeSource(id: string, signal: AbortSignal): Promise<SourceProbe>;
  removeSource(id: string, signal: AbortSignal): Promise<void>;
  monitoring(signal: AbortSignal): Promise<MonitorStatus>;
  start(source: string, signal: AbortSignal): Promise<void>;
  stop(signal: AbortSignal): Promise<void>;
  stopAlarm?(signal: AbortSignal): Promise<void>;
  subscribe(handlers: FeedHandlers): () => void;
  intrusionZone?(signal: AbortSignal): Promise<IntrusionZone>;
  updateIntrusionZone?(zone: IntrusionZone, signal: AbortSignal): Promise<IntrusionZone>;
  evaluations?(signal: AbortSignal): Promise<unknown[]>;
}
