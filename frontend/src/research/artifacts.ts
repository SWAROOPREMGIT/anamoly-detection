import { count, measure, object, probability, text } from '../api/adapters';

export const modelIds = ['two-stream', 'fall-pose', 'intrusion-pose', 'r3d-18', 'convlstm'] as const;
export type ModelId = typeof modelIds[number];
export const metricNames = { accuracy: 'Accuracy', precision: 'Precision', recall: 'Recall', f1: 'F1', auc: 'ROC AUC' };
export type MetricName = keyof typeof metricNames;

export interface HistoryPoint {
  epoch: number;
  trainLoss: number | null;
  validationLoss: number | null;
  trainAccuracy: number | null;
  validationAccuracy: number | null;
}

export interface Evaluation {
  model: ModelId;
  kind: 'validation' | 'synthetic';
  dataset: string;
  split: string;
  protocol: string | null;
  splitFingerprint: string | null;
  samples: number | null;
  checkpoint: string | null;
  metrics: Partial<Record<MetricName, number>>;
  history: HistoryPoint[];
  confusion: { labels: string[]; counts: number[][] } | null;
  roc: { fpr: number; tpr: number }[];
  latency: { medianMs: number; hardware: string; batchSize: number; precision: string } | null;
}

function short(value: unknown): string | null {
  return text(value)?.slice(0, 100) ?? null;
}

function fingerprint(value: unknown): string | null {
  const hash = text(value)?.toLowerCase();
  return hash && /^[a-f0-9]{64}$/.test(hash) ? hash : null;
}

function parseMetrics(value: unknown): Evaluation['metrics'] {
  const data = object(value);
  const metrics: Evaluation['metrics'] = {};
  for (const key of Object.keys(metricNames) as MetricName[]) {
    const score = probability(data?.[key]);
    if (score !== null) metrics[key] = score;
  }
  return metrics;
}

function parseHistory(value: unknown): HistoryPoint[] {
  if (!Array.isArray(value)) return [];
  return value.slice(0, 500).flatMap(item => {
    const point = object(item);
    const epoch = count(point?.epoch);
    return epoch === null || epoch === 0 ? [] : [{
      epoch, trainLoss: measure(point?.trainLoss), validationLoss: measure(point?.validationLoss),
      trainAccuracy: probability(point?.trainAccuracy), validationAccuracy: probability(point?.validationAccuracy),
    }];
  }).sort((a, b) => a.epoch - b.epoch);
}

function parseConfusion(value: unknown): Evaluation['confusion'] {
  const data = object(value);
  const labels = Array.isArray(data?.labels) ? data.labels.flatMap(label => short(label) ?? []) : [];
  if (labels.length < 2 || labels.length > 8 || new Set(labels).size !== labels.length
      || !Array.isArray(data?.counts) || data.counts.length !== labels.length) return null;
  const counts: number[][] = [];
  for (const entry of data.counts) {
    if (!Array.isArray(entry) || entry.length !== labels.length) return null;
    const row = entry.flatMap(value => count(value) ?? []);
    if (row.length !== labels.length) return null;
    counts.push(row);
  }
  return { labels, counts };
}

function parseLatency(value: unknown): Evaluation['latency'] {
  const item = object(value);
  const medianMs = measure(item?.medianMs);
  const hardware = short(item?.hardware);
  const batchSize = count(item?.batchSize);
  const precision = short(item?.precision);
  return medianMs !== null && hardware && batchSize && precision ? { medianMs, hardware, batchSize, precision } : null;
}

export function parseEvaluation(value: unknown): Evaluation {
  const data = object(value);
  if (!data) throw new Error('Choose a JSON object containing an evaluation report.');
  if (data.source === 'rwf2000_validation' || data.source === 'synthetic_smoke') {
    const mapping = object(data.class_to_idx);
    const hash = fingerprint(object(data.validation_audit)?.sha256);
    if (mapping?.NonFight !== 0 || mapping.Fight !== 1 || data.split !== 'validation'
      || !short(data.checkpoint_id) || (data.source === 'rwf2000_validation' && !hash))
      throw new Error('This R3D-18 report is missing its class mapping, checkpoint, or validation manifest.');
    const synthetic = data.source === 'synthetic_smoke';
    return {
      model: 'r3d-18', kind: synthetic ? 'synthetic' : 'validation',
      dataset: synthetic ? 'Generated tensors' : 'RWF-2000', split: 'validation',
      protocol: synthetic ? null : 'Fight positive at 0.5', splitFingerprint: hash,
      samples: count(data.samples), checkpoint: short(data.checkpoint_id), metrics: parseMetrics(data.metrics),
      history: [], confusion: null, roc: [], latency: null,
    };
  }
  const model = modelIds.find(id => id === data.model);
  const kind = data.kind;
  const dataset = short(data.dataset);
  const split = short(data.split);
  if (data.version !== 1 || !model || (kind !== 'validation' && kind !== 'synthetic') || !dataset || !split)
    throw new Error('Use the v1 evaluation schema or an R3D-18 evaluation.json export.');
  const metrics = parseMetrics(data.metrics);
  const history = parseHistory(data.history);
  const confusion = parseConfusion(data.confusion);
  const roc = Array.isArray(data.roc) ? data.roc.slice(0, 1500).flatMap(item => {
    const row = object(item);
    const fpr = probability(row?.fpr);
    const tpr = probability(row?.tpr);
    return fpr !== null && tpr !== null ? [{ fpr, tpr }] : [];
  }).sort((a, b) => a.fpr - b.fpr) : [];
  const latency = parseLatency(data.latency);
  if (!Object.keys(metrics).length && !history.length && !confusion && !roc.length && !latency)
    throw new Error('The report does not contain any supported measured values.');
  return { model, kind, dataset, split, metrics, history, confusion, roc, latency,
    protocol: short(data.protocol), splitFingerprint: fingerprint(data.splitFingerprint),
    samples: count(data.samples), checkpoint: short(data.checkpoint) };
}

export function areComparable(first: Evaluation, second: Evaluation): boolean {
  return first.kind === 'validation' && second.kind === 'validation'
    && first.dataset.toLowerCase() === second.dataset.toLowerCase() && first.split === second.split
    && !!first.protocol && first.protocol === second.protocol
    && !!first.splitFingerprint && first.splitFingerprint === second.splitFingerprint
    && !!first.samples && first.samples === second.samples;
}
