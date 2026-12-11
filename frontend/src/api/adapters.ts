import type {
  Analysis, FeedEvent, Health, ModelInfo, MonitorStatus, PoseAnalysis, ReviewEvent, Severity,
  Source, SourceType, SystemStatus,
} from './contracts';

export class ResponseError extends Error {}

export function object(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}

export function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value.trim() : null;
}

export function measure(value: unknown): number | null {
  const number = typeof value === 'number' ? value
    : typeof value === 'string' && /^\d+(?:\.\d+)?$/.test(value.trim()) ? Number(value) : NaN;
  return Number.isFinite(number) && number >= 0 ? number : null;
}

export function count(value: unknown): number | null {
  const number = measure(value);
  return number !== null && Number.isSafeInteger(number) ? number : null;
}

function flag(value: unknown): boolean | null {
  return typeof value === 'boolean' ? value : null;
}

export function probability(value: unknown): number | null {
  if (typeof value === 'string' && value.trim().endsWith('%')) {
    const percent = measure(value.trim().slice(0, -1));
    return percent !== null && percent <= 100 ? percent / 100 : null;
  }
  const number = measure(value);
  return number !== null && number <= 1 ? number : null;
}

export function timestamp(value: unknown): string | null {
  const time = text(value);
  return time && Number.isFinite(Date.parse(time)) ? time : null;
}

function words(value: unknown): string[] {
  return Array.isArray(value) ? value.flatMap(item => text(item) ?? []) : [];
}

function required(value: unknown, endpoint: string): Record<string, unknown> {
  const record = object(value);
  if (!record) throw new ResponseError(endpoint + ' returned an unexpected response.');
  return record;
}

function rows<T>(value: unknown, key: string, parse: (row: unknown) => T | null): T[] {
  const items = required(value, key)[key];
  if (!Array.isArray(items)) throw new ResponseError('The ' + key + ' response was incomplete.');
  return items.flatMap(item => parse(item) ?? []);
}

export function adaptHealth(value: unknown): Health {
  const entry = required(value, 'Health check');
  if (entry.status !== 'healthy') throw new ResponseError('The health check did not confirm readiness.');
  return { version: text(entry.version), service: text(entry.service), timestamp: timestamp(entry.timestamp) };
}

export function adaptStatus(value: unknown): SystemStatus {
  const entry = required(value, 'System status');
  if (entry.status !== 'online' && flag(entry.model_loaded) === null)
    throw new ResponseError('The system status response was incomplete.');
  return {
    modelLoaded: flag(entry.model_loaded),
    monitoringActive: flag(entry.monitoring_active),
    classes: words(entry.classes_supported),
    modelMode: text(entry.model_mode),
    dummyMode: flag(entry.dummy_mode),
    liveReady: flag(entry.live_ready),
    convlstmLoaded: flag(entry.convlstm_loaded),
    twoStreamLoaded: flag(entry.two_stream_loaded),
  };
}

export function adaptModel(value: unknown): ModelInfo {
  const entry = required(value, 'Model information');
  const name = text(entry.name);
  if (!name) throw new ResponseError('The backend did not provide a model name.');
  return {
    name, kind: text(entry.type), loaded: flag(entry.loaded), classes: words(entry.class_labels),
    frames: count(entry.sequence_length), size: count(entry.image_size), channels: count(entry.num_channels),
    parameters: count(entry.total_parameters),
  };
}

function readAnalysis(value: unknown): Analysis | null {
  const item = object(value);
  const id = text(item?.id);
  if (!item || !id) return null;
  const info = object(item.video_info);
  const predictions = Array.isArray(item.predictions) ? item.predictions.flatMap(value => {
    const entry = object(value);
    const label = text(entry?.class);
    return label ? [{ label, score: probability(entry?.confidence) }] : [];
  }) : [];
  const positiveScores = predictions.filter(prediction => (prediction.score ?? 0) > 0);
  const status = item.status === 'completed' || item.status === 'failed' ? item.status : 'unknown';
  // Current backend can return a completed envelope even if every score is zero after an inference error.
  const label = positiveScores.length === 0 && predictions.length > 0 ? null : text(item.dominant_class);
  return {
    id, status, label, predictions, filename: text(item.filename), modelLoaded: flag(item.model_loaded),
    score: label ? probability(item.dominant_confidence) : null,
    timestamp: timestamp(item.timestamp), elapsed: measure(item.duration), frames: count(item.frames_analyzed),
    sequences: count(item.sequences_analyzed),
    clip: { duration: measure(info?.duration), fps: measure(info?.fps), width: count(info?.width), height: count(info?.height) },
  };
}

export const adaptResults = (value: unknown) => rows(value, 'results', readAnalysis);

export function adaptUpload(value: unknown): Analysis {
  const result = readAnalysis(value);
  if (!result || result.status !== 'completed')
    throw new ResponseError('The analysis did not return a completed result.');
  return result;
}

export function adaptPoseAnalysis(value: unknown): PoseAnalysis {
  const entry = required(value, 'Pose detection');
  if (entry.status !== 'completed')
    throw new ResponseError('Experimental pose detection did not complete.');
  const result = object(entry.result);
  const rawType = text(entry.detection_type);
  const detectionType = rawType === 'Intrusion' ? 'Intrusion' : 'Fall';
  const detectedKey = detectionType === 'Fall' ? 'fall_detected' : 'intrusion_detected';
  const eventsRaw = Array.isArray(result?.events) ? result.events : [];
  const alertsRaw = Array.isArray(entry.alerts) ? entry.alerts : [];
  return {
    filename: text(entry.filename),
    detectionType,
    detected: Boolean(result?.[detectedKey]),
    framesAnalyzed: count(result?.frames_analyzed),
    events: eventsRaw.map(ev => ({ timestampSeconds: measure(object(ev)?.timestamp_seconds) })),
    model: text(result?.model),
    method: text(result?.method),
    experimental: Boolean(entry.experimental ?? result?.experimental ?? true),
    alertsCount: alertsRaw.length,
  };
}

export function isModelResult(result: Analysis): boolean {
  return result.status === 'completed' && result.modelLoaded === true && result.label !== null;
}

function severity(value: unknown): Severity | null {
  return value === 'high' || value === 'medium' || value === 'low' ? value : null;
}

export function readEvent(value: unknown): ReviewEvent | null {
  const item = object(value);
  const id = text(item?.id);
  if (!item || !id) return null;
  return {
    id, detectionId: text(item.detection_id), label: text(item.type),
    filename: text(item.filename), severity: severity(item.severity), score: probability(item.confidence),
    acknowledged: flag(item.acknowledged), acknowledgedAt: timestamp(item.acknowledged_at),
    timestamp: timestamp(item.timestamp),
  };
}

export const adaptEvents = (value: unknown) => rows(value, 'alerts', readEvent);
export const adaptPending = (value: unknown) => count(required(value, 'Event statistics').unacknowledged);

export function adaptAcknowledgement(value: unknown): ReviewEvent {
  const event = readEvent(required(value, 'Acknowledgement').alert);
  if (!event || event.acknowledged !== true)
    throw new ResponseError('The service did not confirm that the event was acknowledged.');
  return event;
}

function sourceType(value: unknown): SourceType | null {
  return value === 'webcam' || value === 'rtsp' || value === 'ip' ? value : null;
}

export function readSource(value: unknown): Source | null {
  const item = object(value);
  const id = text(item?.id);
  const name = text(item?.name);
  if (!item || !id || !name) return null;
  return { id, name, url: text(item.url), type: sourceType(item.type), lastChecked: timestamp(item.last_checked),
    status: item.status === 'connected' || item.status === 'disconnected' ? item.status : null };
}

export const adaptSources = (value: unknown) => rows(value, 'cameras', readSource);

export function readFeed(value: unknown): FeedEvent | null {
  const entry = object(value);
  const label = text(entry?.class);
  if (!entry || !label) return null;
  return {
    label,
    score: probability(entry.confidence),
    frame: count(entry.frame),
    timestamp: timestamp(entry.timestamp),
    modelLoaded: flag(entry.model_loaded),
    isDummy: flag(entry.is_dummy),
    modelMode: text(entry.model_mode),
    detectionStatus: text(entry.detection_status),
    confirmedAnomaly: flag(entry.confirmed_anomaly),
    consecutiveCount: count(entry.consecutive_count),
    consecutiveRequired: count(entry.consecutive_required),
    alertStatus: text(entry.alert_status),
    cameraStatus: text(entry.camera_status),
    alarmActive: flag(entry.alarm_active),
  };
}

export function adaptMonitor(value: unknown): MonitorStatus {
  const entry = required(value, 'Monitoring status');
  if (typeof entry.active !== 'boolean') throw new ResponseError('The monitoring service did not report session state.');
  return {
    active: entry.active,
    source: text(entry.source),
    frames: count(entry.frame_count),
    startedAt: timestamp(entry.started_at),
    latest: readFeed(entry.latest_result),
    cameraStatus: text(entry.camera_status),
    detectionStatus: text(entry.detection_status),
    alertStatus: text(entry.alert_status),
    confirmedAnomaly: flag(entry.confirmed_anomaly),
    modelMode: text(entry.model_mode),
    isDummy: flag(entry.is_dummy),
    alarmActive: flag(entry.alarm_active),
  };
}
