import type { Analysis } from '../api/contracts';
import { isModelResult } from '../api/adapters';

export const unavailable = '—';
const numbers = new Intl.NumberFormat();
const datetime = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });

export const formatNumber = (value: number | null | undefined) => value == null ? unavailable : numbers.format(value);
export const formatScore = (value: number | null | undefined) => value == null ? unavailable : (value * 100).toFixed(1) + '%';
export const formatTime = (value: string | null | undefined) => value && Number.isFinite(Date.parse(value)) ? datetime.format(new Date(value)) : unavailable;
export const formatSeconds = (value: number | null | undefined) => value == null ? unavailable : value < 1
  ? Math.round(value * 1000) + ' ms' : value.toFixed(2) + ' s';
export function formatBytes(bytes: number) {
  return bytes < 1024 ** 2 ? (bytes / 1024).toFixed(1) + ' KB' : (bytes / 1024 ** 2).toFixed(1) + ' MB';
}
export function formatClipDuration(duration: number | null) {
  if (duration === null) return unavailable;
  const total = Math.round(duration);
  const seconds = String(total % 60).padStart(2, '0');
  return Math.floor(total / 60) + ':' + seconds;
}

export function isFlagged(label: string | null) {
  return label !== null && ['fight', 'fall', 'intrusion'].includes(label.toLowerCase());
}

export function classTone(label: string | null) {
  if (label === 'Normal Activity' || label === 'NonFight') return 'success';
  if (isFlagged(label)) return label === 'Fall' ? 'warning' : 'danger';
  return 'neutral';
}

export function orderedResults(results: Analysis[]) {
  return [...results].sort((a, b) => (Date.parse(b.timestamp ?? '') || 0) - (Date.parse(a.timestamp ?? '') || 0));
}

export function activitySummary(results: Analysis[]) {
  const analyzed = orderedResults(results.filter(isModelResult));
  const scores = analyzed.flatMap(result => result.score ?? []);
  return {
    analyzed, flagged: analyzed.filter(result => isFlagged(result.label)).length,
    confidence: scores.length ? scores.reduce((sum, score) => sum + score, 0) / scores.length : null,
  };
}

export function dailyActivity(results: Analysis[], days: number) {
  const today = new Date();
  const cutoff = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - days + 1));
  const timeline = new Map<string, { date: string; count: number; flagged: number }>();
  for (const result of results) {
    if (!result.timestamp) continue;
    const date = new Date(result.timestamp).toISOString().slice(0, 10);
    if (new Date(date) < cutoff) continue;
    const row = timeline.get(date) ?? { date, count: 0, flagged: 0 };
    row.count += 1;
    if (isFlagged(result.label)) row.flagged += 1;
    timeline.set(date, row);
  }
  if (!timeline.size) return [];
  return Array.from({ length: days }, (_, offset) => {
    const date = new Date(cutoff.getTime() + offset * 86_400_000).toISOString().slice(0, 10);
    return timeline.get(date) ?? { date, count: 0, flagged: 0 };
  });
}
