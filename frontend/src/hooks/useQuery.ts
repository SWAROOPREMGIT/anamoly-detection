import { useCallback, useEffect, useRef, useState } from 'react';

interface Query<T> {
  source: (signal: AbortSignal) => Promise<T>;
  data: T | null;
  error: string | null;
  cause?: unknown;
  loading: boolean;
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'This request could not be completed.';
}

export function useQuery<T>(load: (signal: AbortSignal) => Promise<T>, interval = 0) {
  const [state, setState] = useState<Query<T>>({ source: load, data: null, error: null, loading: true });
  const active = useRef<AbortController | null>(null);
  const reload = useCallback((showLoading = true) => {
    if (active.current && !showLoading) return;
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    if (showLoading) setState(previous => ({ source: load, data: previous.source === load ? previous.data : null, error: null, loading: true }));
    void load(controller.signal).then(data => {
      if (!controller.signal.aborted) setState({ source: load, data, error: null, loading: false });
    }, cause => {
      if (!controller.signal.aborted) setState({ source: load, data: null, error: errorMessage(cause), cause, loading: false });
    }).finally(() => {
      if (active.current === controller) active.current = null;
    });
  }, [load]);

  useEffect(() => {
    reload();
    const timer = interval > 0 ? window.setInterval(() => reload(false), interval) : undefined;
    return () => {
      active.current?.abort();
      active.current = null;
      window.clearInterval(timer);
    };
  }, [reload, interval]);

  return state.source === load ? { ...state, reload } : { data: null, error: null, cause: undefined, loading: true, reload };
}

export function useAction() {
  const active = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  const run = async (operation: (signal: AbortSignal) => Promise<void>) => {
    if (active.current) return false;
    const controller = new AbortController();
    active.current = controller;
    setError(null);
    setBusy(true);
    try {
      await operation(controller.signal);
      return !controller.signal.aborted;
    } catch (cause) {
      if (!controller.signal.aborted) setError(errorMessage(cause));
      return false;
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  };
  return { run, busy, error, clearError: () => setError(null) };
}
