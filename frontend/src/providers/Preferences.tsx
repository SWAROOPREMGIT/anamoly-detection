import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, checkHealth, realApi } from '../api/client';
import { loadEvaluations } from '../api/evaluations';
import { createDemoApi } from '../fixtures/demo';
import { useQuery } from '../hooks/useQuery';
import { parseEvaluation, type Evaluation, type ModelId } from '../research/artifacts';

type Theme = 'obsidian' | 'porcelain';
type Motion = 'system' | 'reduce';

function preference(key: string) {
  try { return localStorage.getItem('anomalyguard.' + key); } catch { return null; }
}
function savePreference(key: string, value: string) {
  try { localStorage.setItem('anomalyguard.' + key, value); } catch { /* Preferences still apply for this session. */ }
}

function usePreferenceState() {
  const [theme, setTheme] = useState<Theme>(() => preference('theme') === 'porcelain' ? 'porcelain' : 'obsidian');
  const [motion, setMotion] = useState<Motion>(() => preference('motion') === 'reduce' ? 'reduce' : 'system');
  const [demo, setDemoState] = useState(() => {
    const query = new URLSearchParams(window.location.search).get('demo');
    return query === '1' || (query !== '0' && import.meta.env.VITE_DEMO_MODE === 'true');
  });
  function setDemo(value: boolean) {
    setDemoState(value);
    const url = new URL(window.location.href);
    if (url.searchParams.has('demo')) {
      url.searchParams.set('demo', value ? '1' : '0');
      window.history.replaceState(window.history.state, '', url);
    }
  }
  const [evaluations, setEvaluations] = useState<Evaluation[]>([]);
  const api = useMemo(() => demo ? createDemoApi() : realApi, [demo]);
  const health = useQuery(checkHealth, 30_000);
  const status = useQuery(api.status, 30_000);
  const unreachable = health.cause instanceof ApiError && (health.cause.kind === 'offline' || health.cause.kind === 'timeout');
  const healthLabel = health.data ? 'Online' : health.loading ? 'Checking' : unreachable ? 'Offline' : 'Unavailable';

  // Load measured evaluation evidence saved by the backend (never synthesized).
  const backendOnline = health.data !== null;
  useEffect(() => {
    if (demo || !backendOnline) return;
    const controller = new AbortController();
    void loadEvaluations(controller.signal).then(reports => {
      if (controller.signal.aborted || !reports.length) return;
      setEvaluations(previous => {
        const merged = [...previous];
        for (const report of reports) {
          if (!merged.some(value => value.model === report.model && value.kind === report.kind)) merged.push(report);
        }
        return merged;
      });
    }).catch(() => { /* Evaluation evidence is optional; the dashboard shows Pending without it. */ });
    return () => controller.abort();
  }, [demo, backendOnline]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'obsidian' ? '#000000' : '#ffffff');
    savePreference('theme', theme);
  }, [theme]);

  useEffect(() => {
    document.documentElement.dataset.motion = motion;
    savePreference('motion', motion);
  }, [motion]);

  useEffect(() => {
    if (demo || !health.data || !api.evaluations) return;
    const controller = new AbortController();
    void api.evaluations(controller.signal).then(rawList => {
      if (controller.signal.aborted) return;
      const loaded: Evaluation[] = [];
      for (const item of rawList) {
        try {
          loaded.push(parseEvaluation(item));
        } catch {
          // Skip invalid entries
        }
      }
      if (!loaded.length) return;
      setEvaluations(previous => {
        const merged = [...previous];
        for (const item of loaded) {
          if (!merged.some(existing => existing.model === item.model && existing.kind === item.kind)) {
            merged.push(item);
          }
        }
        return merged;
      });
    }).catch(() => {});
    return () => controller.abort();
  }, [api, demo, health.data]);

  return {
    theme, setTheme, motion, setMotion, demo, setDemo, api, health, healthLabel, status, evaluations,
    addEvaluation: (evaluation: Evaluation) => setEvaluations(previous => [
      ...previous.filter(value => value.model !== evaluation.model || value.kind !== evaluation.kind), evaluation,
    ]),
    removeEvaluation: (model: ModelId, kind: Evaluation['kind']) =>
      setEvaluations(previous => previous.filter(value => value.model !== model || value.kind !== kind)),
  };
}

const PreferencesContext = createContext<ReturnType<typeof usePreferenceState> | null>(null);

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const preferences = usePreferenceState();
  return <PreferencesContext.Provider value={preferences}>{children}</PreferencesContext.Provider>;
}

export function usePreferences() {
  const value = useContext(PreferencesContext);
  if (!value) throw new Error('PreferencesProvider is required.');
  return value;
}
