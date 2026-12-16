import type { Analysis, MonitorStatus, ReviewEvent, Source, SystemStatus, WorkspaceApi } from '../api/contracts';

const at = (daysAgo: number, offset = 0) => {
  const date = new Date();
  date.setUTCDate(date.getUTCDate() - daysAgo);
  date.setUTCHours(8 + offset % 10, (offset * 17) % 60, 0, 0);
  if (date.getTime() > Date.now()) return new Date(Date.now() - offset * 600_000).toISOString();
  return date.toISOString();
};

export function createDemoApi(): WorkspaceApi {
  const classes = ['Normal Activity', 'Fight', 'Fall', 'Intrusion'];
  const status: SystemStatus = { modelLoaded: true, monitoringActive: false, classes };
  const counts = [5, 8, 6, 14, 8, 9, 12, 5, 9, 6, 11, 7, 10, 8];
  const files = ['motion-study', 'lab-walkthrough', 'activity-sample', 'entry-sequence', 'movement-test'];
  let sequence = 0;
  let results: Analysis[] = counts.flatMap((total, days) => Array.from({ length: total }, (_, offset): Analysis => {
    const n = ++sequence;
    const label = n % 17 === 0 ? 'Fall' : n % 13 === 0 ? 'Intrusion' : n % 11 === 0 ? 'Fight' : 'Normal Activity';
    return {
      id: 'fixture-' + n, filename: files[n % files.length] + '-' + String(n).padStart(3, '0') + '.mp4',
      status: 'completed', modelLoaded: true, label, score: (72 + n % 27) / 100,
      timestamp: at(days, offset), elapsed: 0.41 + (n % 8) * 0.09, frames: 96 + n % 60,
      sequences: 11, predictions: [], clip: { duration: 6.1, fps: 24, width: 1280, height: 720 },
    };
  })).sort((a, b) => Date.parse(b.timestamp ?? '') - Date.parse(a.timestamp ?? ''));
  let events: ReviewEvent[] = results.filter(result => result.label !== 'Normal Activity').map((result, index) => ({
    id: 'example-' + index, detectionId: result.id, filename: result.filename, label: result.label,
    score: result.score, severity: index % 4 === 0 ? 'high' : 'medium', timestamp: result.timestamp,
    acknowledged: index % 3 === 2, acknowledgedAt: index % 3 === 2 ? result.timestamp : null,
  }));
  let sources: Source[] = [
    { id: 'demo-source', name: 'Local demo camera', type: 'webcam', url: '0', status: 'disconnected', lastChecked: null },
  ];
  const monitoring: MonitorStatus = { active: false, source: null, startedAt: null, frames: null, latest: null };
  return {
    status: async () => status,
    model: async () => ({ name: 'ConvLSTM2D example', kind: 'Demo fixture', loaded: true, frames: 16,
      size: 64, channels: 3, classes, parameters: null }),
    results: async () => [...results],
    analyze: async (file, signal, progress) => {
      // The file stays in the browser. This response validates the workflow only.
      progress(null);
      await new Promise<void>((resolve, reject) => {
        const timer = window.setTimeout(() => {
          signal.removeEventListener('abort', abort);
          resolve();
        }, 430);
        function abort() { window.clearTimeout(timer); reject(signal.reason); }
        if (signal.aborted) abort();
        else signal.addEventListener('abort', abort, { once: true });
      });
      const result: Analysis = {
        id: 'demo-upload-' + ++sequence, filename: file.name, status: 'completed', modelLoaded: true,
        label: 'Normal Activity', score: 0.91, elapsed: null, frames: null, sequences: null,
        timestamp: new Date().toISOString(), clip: { fps: null, height: null, width: null, duration: null },
        predictions: [{ label: 'Normal Activity', score: 0.91 }, { label: 'Fight', score: 0.05 },
          { label: 'Fall', score: 0.03 }, { label: 'Intrusion', score: 0.01 }],
      };
      results = [result, ...results];
      return result;
    },
    removeResult: async id => { results = results.filter(result => result.id !== id); },
    events: async () => [...events],
    pendingEvents: async () => events.filter(item => !item.acknowledged).length,
    acknowledge: async id => {
      const record = events.find(event => event.id === id);
      if (!record) throw new Error('Event could not be found.');
      const reviewed = { ...record, acknowledged: true, acknowledgedAt: new Date().toISOString() };
      events = events.map(event => event.id === id ? reviewed : event);
      return reviewed;
    },
    removeEvent: async id => { events = events.filter(event => event.id !== id); },
    sources: async () => [...sources],
    addSource: async draft => {
      sources = [...sources, { ...draft, id: 'demo-source-' + ++sequence, status: 'disconnected', lastChecked: null }];
    },
    editSource: async (id, draft) => {
      sources = sources.map(source => source.id === id ? { ...source, ...draft } : source);
    },
    probeSource: async () => { throw new Error('Source checks require a connected backend.'); },
    removeSource: async id => { sources = sources.filter(source => source.id !== id); },
    monitoring: async () => monitoring,
    start: async () => { throw new Error('Live monitoring is unavailable in demo mode.'); },
    stop: async () => {},
    subscribe: () => () => {},
  };
}
