import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  accountApi, readNotification, type AccountNotification, type AccountUser,
} from '../api/account';
import { errorMessage } from '../hooks/useQuery';

interface AccountContextValue {
  user: AccountUser | null;
  notifications: AccountNotification[];
  unread: number;
  loading: boolean;
  error: string | null;
  signIn: (username: string, password: string) => Promise<boolean>;
  register: (username: string, password: string, displayName: string) => Promise<boolean>;
  signOut: () => Promise<void>;
  markRead: (id: number) => Promise<void>;
  markAllRead: () => Promise<void>;
  refreshNotifications: () => void;
  clearError: () => void;
}

const AccountContext = createContext<AccountContextValue | null>(null);

function signal() {
  return new AbortController().signal;
}

export function AccountProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AccountUser | null>(null);
  const [notifications, setNotifications] = useState<AccountNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadNotifications = useCallback(async (abort: AbortSignal) => {
    const data = await accountApi.notifications(abort);
    if (abort.aborted) return;
    setNotifications(data.notifications);
    setUnread(data.unread);
  }, []);

  const applySession = useCallback(async (nextUser: AccountUser | null) => {
    setUser(nextUser);
    if (!nextUser) {
      setNotifications([]);
      setUnread(0);
      return;
    }
    await loadNotifications(signal());
  }, [loadNotifications]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    accountApi.me(controller.signal)
      .then(session => {
        if (controller.signal.aborted) return;
        return applySession(session.user);
      })
      .catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [applySession]);

  // Real-time personal notifications over server-sent events.
  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    const source = new EventSource(accountApi.streamUrl());
    // Refresh history after (re)connect so events missed while offline are recovered.
    source.onopen = () => { void loadNotifications(controller.signal).catch(() => undefined); };
    const onNotification = (event: MessageEvent) => {
      try {
        const item = readNotification(JSON.parse(event.data));
        if (!item) return;
        setNotifications(previous => previous.some(value => value.id === item.id)
          ? previous : [item, ...previous].slice(0, 100));
        setUnread(previous => previous + (item.read ? 0 : 1));
      } catch { /* Ignore malformed stream events. */ }
    };
    source.addEventListener('notification', onNotification as EventListener);
    return () => { controller.abort(); source.close(); };
  }, [user, loadNotifications]);

  const signIn = useCallback(async (username: string, password: string) => {
    setError(null);
    try {
      const session = await accountApi.login(username, password, signal());
      await applySession(session.user);
      return true;
    } catch (cause) {
      setError(errorMessage(cause));
      return false;
    }
  }, [applySession]);

  const register = useCallback(async (username: string, password: string, displayName: string) => {
    setError(null);
    try {
      const session = await accountApi.register(username, password, displayName, signal());
      await applySession(session.user);
      return true;
    } catch (cause) {
      setError(errorMessage(cause));
      return false;
    }
  }, [applySession]);

  const signOut = useCallback(async () => {
    setError(null);
    try {
      await accountApi.logout(signal());
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      await applySession(null);
    }
  }, [applySession]);

  const markRead = useCallback(async (id: number) => {
    try {
      const result = await accountApi.markRead(id, signal());
      setNotifications(previous => previous.map(item => item.id === id
        ? result.notification ?? { ...item, read: true } : item));
      setUnread(result.unread);
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }, []);

  const markAllRead = useCallback(async () => {
    try {
      await accountApi.markAllRead(signal());
      setNotifications(previous => previous.map(item => ({ ...item, read: true })));
      setUnread(0);
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }, []);

  const refreshNotifications = useCallback(() => {
    if (!user) return;
    void loadNotifications(signal()).catch(cause => setError(errorMessage(cause)));
  }, [loadNotifications, user]);

  const value = useMemo<AccountContextValue>(() => ({
    user, notifications, unread, loading, error,
    signIn, register, signOut, markRead, markAllRead, refreshNotifications,
    clearError: () => setError(null),
  }), [user, notifications, unread, loading, error, signIn, register, signOut, markRead, markAllRead, refreshNotifications]);

  return <AccountContext.Provider value={value}>{children}</AccountContext.Provider>;
}

export function useAccount() {
  const value = useContext(AccountContext);
  if (!value) throw new Error('AccountProvider is required.');
  return value;
}
