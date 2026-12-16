import axios from 'axios';
import { parseEvaluation, type Evaluation } from '../research/artifacts';
import { object } from './adapters';
import { apiOrigin } from './client';

/**
 * Load measured evaluation reports saved by the backend.
 * Returns only reports that satisfy the existing evaluation schema.
 */
export async function loadEvaluations(signal: AbortSignal): Promise<Evaluation[]> {
  const { data } = await axios.get<unknown>(apiOrigin + '/api/analytics/evaluations', { signal, timeout: 5000 });
  const reports = object(data)?.evaluations;
  if (!Array.isArray(reports)) return [];
  const parsed: Evaluation[] = [];
  for (const report of reports) {
    try {
      parsed.push(parseEvaluation(report));
    } catch {
      // Ignore malformed or incomplete reports instead of inventing evidence.
    }
  }
  return parsed;
}
