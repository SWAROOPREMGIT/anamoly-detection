import { expect, test } from '@playwright/test';
import { adaptEvents, adaptHealth, adaptModel, adaptMonitor, adaptResults, adaptStatus, adaptUpload, isModelResult,
  probability } from '../src/api/adapters';
import { areComparable, parseEvaluation } from '../src/research/artifacts';
import { maxVideoBytes, validateVideo } from '../src/features/videoUpload';

const base = { id: 'run-1', status: 'completed', model_loaded: true, dominant_class: 'Fight' };

test('confidence preserves fractions and explicit percent values', () => {
  for (const [input, expected] of [[0, 0], [1, 1], [0.72, 0.72], ['72%', 0.72], ['0.72', 0.72], [72, null],
    [-1, null], [NaN, null], [null, null], ['102%', null], [Infinity, null]] as const)
    expect(probability(input)).toBe(expected);
});

test('app health and required response fields are checked', () => {
  expect(() => adaptHealth({ status: 'pending' })).toThrow();
  expect(() => adaptResults({ items: [] })).toThrow();
  expect(() => adaptMonitor({ active: 'true' })).toThrow();
  expect(adaptStatus({ status: 'online' }).modelLoaded).toBeNull();
  expect(adaptStatus({ status: 'online', model_loaded: false }).modelLoaded).toBe(false);
});

test('results normalize real fields and ignore unrelated training JSON', () => {
  const [item] = adaptResults({ results: [
    { loss: 0.3, accuracy: 0.8 },
    { ...base, filename: 'example.mp4', dominant_confidence: 0.87, frames_analyzed: 30, duration: 0.4,
      video_info: { duration: 2, width: 128, height: 72 }, video_url: '/uploads/private-url.mp4' },
  ] });
  expect(item).toMatchObject({ filename: 'example.mp4', label: 'Fight', score: 0.87, frames: 30, elapsed: 0.4,
    clip: { duration: 2, width: 128, height: 72, fps: null } });
  expect(item).not.toHaveProperty('video_url');
  expect(isModelResult(item)).toBe(true);
});

test('fallback, failed, and all-zero inference are excluded from model activity', () => {
  const [fallback, failed, zero] = adaptResults({ results: [
    { ...base, model_loaded: false }, { ...base, status: 'failed' },
    { ...base, dominant_confidence: 0, predictions: [{ class: 'Fight', confidence: 0 }] },
  ] });
  expect([fallback, failed, zero].map(isModelResult)).toEqual([false, false, false]);
  expect(() => adaptUpload({ id: 'failed', status: 'failed' })).toThrow('completed result');
});

test('actual event, model and monitoring field names are adapted', () => {
  const [record] = adaptEvents({ alerts: [{ id: 'one', type: 'Fall', acknowledged: false, filename: 'clip.webm', confidence: 0.82 }] });
  expect(record).toMatchObject({ label: 'Fall', filename: 'clip.webm', acknowledged: false, score: 0.82, severity: null });
  expect(adaptModel({ name: 'ConvLSTM_AnomalyDetector', loaded: false, num_channels: 3 })).toMatchObject(
    { loaded: false, channels: 3, parameters: null });
  expect(adaptMonitor({ active: true, latest_result: { class: 'Fall', frame: 8, model_loaded: false } }).latest?.modelLoaded).toBe(false);
});

test('video filename and Flask size cap are validated', () => {
  expect(validateVideo({ name: 'CLIP.MKV', size: 100 })).toBeNull();
  expect(validateVideo({ name: 'clip.wmv', size: maxVideoBytes })).toBeNull();
  expect(validateVideo({ name: 'clip.WMV', size: maxVideoBytes + 1 })).toMatch(/500 MB/);
  expect(validateVideo({ name: '.mp4', size: 1 })).toMatch(/MP4/);
  expect(validateVideo({ name: 'clip.mp4', size: 0 })).toMatch(/contains data/);
  expect(validateVideo({ name: 'clip.mp4.txt', size: 1 })).toMatch(/MP4/);
});

test('artifact comparison requires genuine matching protocol and fingerprint', () => {
  const payload = { version: 1, model: 'r3d-18', kind: 'validation', dataset: 'Example benchmark', split: 'validation',
    protocol: 'Fight positive at 0.5', splitFingerprint: 'a'.repeat(64), samples: 20, metrics: { f1: 0.5, recall: 500 } };
  const first = parseEvaluation(payload);
  expect(first.metrics).toEqual({ f1: 0.5 });
  expect(areComparable(first, parseEvaluation({ ...payload, model: 'two-stream' }))).toBe(true);
  expect(areComparable(first, parseEvaluation({ ...payload, kind: 'synthetic' }))).toBe(false);
  expect(areComparable(first, parseEvaluation({ ...payload, splitFingerprint: 'b'.repeat(64) }))).toBe(false);
  expect(areComparable(first, parseEvaluation({ ...payload, samples: 21 }))).toBe(false);
  expect(() => parseEvaluation({ script: 'window.location = "example"' })).toThrow();
});

test('R3D JSON import distinguishes smoke from validation evidence', () => {
  const payload = { source: 'synthetic_smoke', class_to_idx: { NonFight: 0, Fight: 1 },
    split: 'validation', checkpoint_id: 'checkpoint', samples: 2, metrics: { f1: 0 } };
  expect(parseEvaluation(payload)).toMatchObject({ model: 'r3d-18', kind: 'synthetic' });
  expect(() => parseEvaluation({ ...payload, source: 'rwf2000_validation' })).toThrow('validation manifest');
  expect(parseEvaluation({ ...payload, source: 'rwf2000_validation', validation_audit: { sha256: '9'.repeat(64) } }).kind)
    .toBe('validation');
});
