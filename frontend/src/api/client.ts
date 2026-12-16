import axios from 'axios';
import {
  adaptAcknowledgement, adaptEvaluations, adaptEvents, adaptHealth, adaptIntrusionZone, adaptModel, adaptMonitor, adaptPending, adaptPoseAnalysis,
  adaptResults, adaptSources, adaptStatus, adaptUpload, object, readFeed, text,
} from './adapters';
import type { SourceProbe, WorkspaceApi } from './contracts';

export const apiOrigin = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '');
const transport = axios.create({ baseURL: apiOrigin || undefined, timeout: 5000 });

export class ApiError extends Error {
  constructor(message: string, readonly kind: 'offline' | 'timeout' | 'server' | 'request') {
    super(message);
  }
}

function transportError(error: unknown): Error {
  if (!axios.isAxiosError(error)) return error instanceof Error ? error : new Error('Request did not complete.');
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT')
    return new ApiError('The request timed out. Check the backend and try again.', 'timeout');
  const status = error.response?.status;
  if (!status) return new ApiError('Unable to reach the backend. Check the connection and try again.', 'offline');
  if (status === 413) return new ApiError('The upload exceeds the server’s 500 MB request limit.', 'request');
  if (status === 400) return new ApiError('The backend rejected the request. Check the file or form values.', 'request');
  if (status === 404) return new ApiError('This endpoint or record is unavailable.', 'request');
  if (status === 409) return new ApiError('The current system state changed. Refresh and try again.', 'request');
  if (status >= 500) return new ApiError('The backend could not complete this request.', 'server');
  return new ApiError('The backend denied this request.', 'request');
}

async function request<T>(operation: () => Promise<{ data: unknown }>, adapt: (value: unknown) => T): Promise<T> {
  try {
    const { data } = await operation();
    return adapt(data);
  } catch (error) {
    throw transportError(error);
  }
}

function pause(signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    function abort() {
      window.clearTimeout(timer);
      reject(signal.reason);
    }
    const timer = window.setTimeout(() => {
      signal.removeEventListener('abort', abort);
      resolve();
    }, 320);
    signal.addEventListener('abort', abort, { once: true });
    if (signal.aborted) abort();
  });
}

async function read<T>(path: string, signal: AbortSignal, adapt: (value: unknown) => T, retry = true): Promise<T> {
  const attempt = () => request(() => transport.get<unknown>(path, { signal }), adapt);
  try {
    return await attempt();
  } catch (error) {
    if (!retry || signal.aborted || !(error instanceof ApiError) || error.kind === 'request') throw error;
    await pause(signal);
    return attempt();
  }
}

const noBody = () => undefined;
const recordId = encodeURIComponent;

function readProbe(value: unknown): SourceProbe {
  const entry = object(value);
  return {
    status: entry?.status === 'connected' ? 'connected' : 'disconnected',
    detail: text(entry?.detail),
  };
}

export const checkHealth = (signal: AbortSignal) => read('/api/system/health', signal, adaptHealth);

export const realApi: WorkspaceApi = {
  status: signal => read('/api/system/status', signal, adaptStatus),
  model: signal => read('/api/analytics/model-info', signal, adaptModel),
  results: signal => read('/api/detection/results', signal, adaptResults),
  async analyze(file, signal, progress, mode) {
    const status = await realApi.status(signal);
    if (status.modelLoaded !== true) throw new Error('A loaded backend checkpoint is required before analyzing a clip.');
    const body = new FormData();
    body.append('video', file, file.name);
    if (mode === 'two_stream' || mode === 'convlstm') {
      body.append('model_mode', mode);
    }
    return request(() => transport.post<unknown>('/api/detection/upload', body, {
      signal, timeout: 300_000,
      onUploadProgress: event => progress(event.total && event.lengthComputable
        ? Math.min(100, Math.round(event.loaded * 100 / event.total)) : null),
    }), adaptUpload);
  },
  async analyzePose(file, kind, signal, progress) {
    const body = new FormData();
    body.append('video', file, file.name);
    const endpoint = kind === 'fall' ? '/api/detection/fall' : '/api/detection/intrusion';
    return request(() => transport.post<unknown>(endpoint, body, {
      signal, timeout: 300_000,
      onUploadProgress: event => progress(event.total && event.lengthComputable
        ? Math.min(100, Math.round(event.loaded * 100 / event.total)) : null),
    }), adaptPoseAnalysis);
  },
  removeResult: (id, signal) => request(() => transport.delete('/api/detection/results/' + recordId(id), { signal }), noBody),
  events: signal => read('/api/alerts/', signal, adaptEvents),
  pendingEvents: signal => read('/api/alerts/stats', signal, adaptPending),
  acknowledge: (id, signal) => request(() => transport.put('/api/alerts/' + recordId(id) + '/acknowledge', undefined, { signal }), adaptAcknowledgement),
  removeEvent: (id, signal) => request(() => transport.delete('/api/alerts/' + recordId(id), { signal }), noBody),
  sources: signal => read('/api/cameras/', signal, adaptSources),
  addSource: (draft, signal) => request(() => transport.post('/api/cameras/', draft, { signal }), noBody),
  editSource: (id, draft, signal) => request(() => transport.put('/api/cameras/' + recordId(id), draft, { signal }), noBody),
  probeSource: (id, signal) => read('/api/cameras/' + recordId(id) + '/status', signal, readProbe, false),
  removeSource: (id, signal) => request(() => transport.delete('/api/cameras/' + recordId(id), { signal }), noBody),
  monitoring: signal => read('/api/live/status', signal, adaptMonitor),
  start: async (source, signal) => {
    const status = await realApi.status(signal);
    if (status.modelLoaded !== true && status.liveReady !== true) {
      throw new Error('Load a backend checkpoint or enable dummy mode before starting live monitoring.');
    }
    return request(() => transport.post('/api/live/start', { source }, { signal }), noBody);
  },
  stop: signal => request(() => transport.post('/api/live/stop', undefined, { signal }), noBody),
  stopAlarm: signal => request(() => transport.post('/api/live/alarm/stop', undefined, { signal }), noBody),
  intrusionZone: signal => read('/api/detection/intrusion/zone', signal, adaptIntrusionZone),
  updateIntrusionZone: (zone, signal) => request(() => transport.put('/api/detection/intrusion/zone', { zone }, { signal }), adaptIntrusionZone),
  evaluations: signal => read('/api/analytics/evaluations', signal, adaptEvaluations),
  subscribe(handlers) {
    const stream = new EventSource(apiOrigin + '/api/live/feed');
    stream.onopen = handlers.open;
    stream.onmessage = event => {
      let message: unknown;
      try { message = JSON.parse(event.data); } catch { return; }
      if (object(message)?.status === 'stopped') {
        stream.close();
        handlers.ended();
      } else {
        const result = readFeed(message);
        if (result) handlers.event(result);
      }
    };
    stream.onerror = () => {
      stream.close();
      handlers.unavailable();
    };
    return () => stream.close();
  },
};
