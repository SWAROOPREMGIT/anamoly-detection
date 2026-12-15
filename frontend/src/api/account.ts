import axios from 'axios';
import { apiOrigin } from './client';

const transport = axios.create({ baseURL: apiOrigin || undefined, timeout: 10_000, withCredentials: true });

export interface AccountUser {
  id: number;
  username: string;
  displayName: string | null;
  createdAt: string | null;
}

export interface AccountSession {
  authenticated: boolean;
  user: AccountUser | null;
}

export interface AssociatedCamera {
  cameraId: string;
  cameraName: string;
  createdAt: string | null;
}

export interface AccountNotification {
  id: number;
  alertId: string | null;
  alertType: string;
  cameraId: string | null;
  cameraName: string | null;
  confidence: number | null;
  message: string | null;
  createdAt: string | null;
  readAt: string | null;
  read: boolean;
}

function object(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}
function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value.trim() : null;
}
function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}
function probability(value: unknown): number | null {
  const number = count(value);
  return number !== null && number >= 0 && number <= 1 ? number : null;
}

export function readUser(value: unknown): AccountUser | null {
  const item = object(value);
  const id = count(item?.id);
  const username = text(item?.username);
  if (!item || id === null || !username) return null;
  return { id, username, displayName: text(item.displayName), createdAt: text(item.createdAt) };
}

export function readSession(value: unknown): AccountSession {
  const entry = object(value);
  return { authenticated: entry?.authenticated === true, user: readUser(entry?.user) };
}

export function readAssociatedCamera(value: unknown): AssociatedCamera | null {
  const item = object(value);
  const cameraId = text(item?.cameraId);
  if (!item || !cameraId) return null;
  return { cameraId, cameraName: text(item?.cameraName) ?? cameraId, createdAt: text(item?.createdAt) };
}

export const readAssociatedCameras = (value: unknown): AssociatedCamera[] => {
  const list = object(value)?.cameras;
  return Array.isArray(list) ? list.flatMap(item => readAssociatedCamera(item) ?? []) : [];
};

export function readNotification(value: unknown): AccountNotification | null {
  const item = object(value);
  const id = count(item?.id);
  const alertType = text(item?.alertType);
  if (!item || id === null || !alertType) return null;
  return {
    id,
    alertId: text(item.alertId),
    alertType,
    cameraId: text(item.cameraId),
    cameraName: text(item.cameraName),
    confidence: probability(item.confidence),
    message: text(item.message),
    createdAt: text(item.createdAt),
    readAt: text(item.readAt),
    read: item.read === true || text(item.readAt) !== null,
  };
}

export function readNotifications(value: unknown): { notifications: AccountNotification[]; unread: number } {
  const entry = object(value);
  const list = entry?.notifications;
  return {
    notifications: Array.isArray(list) ? list.flatMap(item => readNotification(item) ?? []) : [],
    unread: count(entry?.unread) ?? 0,
  };
}

export function readUnread(value: unknown): number {
  return count(object(value)?.unread) ?? 0;
}

async function call<T>(operation: () => Promise<{ data: unknown }>, adapt: (value: unknown) => T): Promise<T> {
  try {
    const { data } = await operation();
    return adapt(data);
  } catch (error) {
    if (axios.isAxiosError(error)) {
      const message = text(object(error.response?.data)?.error);
      if (message) throw new Error(message);
      if (!error.response) throw new Error('Unable to reach the backend. Check the connection and try again.');
      throw new Error('The account service rejected this request.');
    }
    throw error;
  }
}

const done = () => undefined;

export const accountApi = {
  me: (signal: AbortSignal) => call(() => transport.get('/api/account/me', { signal }), readSession),
  register: (username: string, password: string, displayName: string, signal: AbortSignal) =>
    call(() => transport.post('/api/account/register', { username, password, displayName: displayName || undefined }, { signal }), readSession),
  login: (username: string, password: string, signal: AbortSignal) =>
    call(() => transport.post('/api/account/login', { username, password }, { signal }), readSession),
  logout: (signal: AbortSignal) => call(() => transport.post('/api/account/logout', undefined, { signal }), done),
  cameras: (signal: AbortSignal) => call(() => transport.get('/api/account/cameras', { signal }), readAssociatedCameras),
  addCamera: (cameraId: string, cameraName: string, signal: AbortSignal) =>
    call(() => transport.post('/api/account/cameras', { cameraId, cameraName }, { signal }), readAssociatedCamera),
  removeCamera: (cameraId: string, signal: AbortSignal) =>
    call(() => transport.delete('/api/account/cameras/' + encodeURIComponent(cameraId), { signal }), done),
  notifications: (signal: AbortSignal) => call(() => transport.get('/api/account/notifications', { signal }), readNotifications),
  unread: (signal: AbortSignal) => call(() => transport.get('/api/account/notifications/unread-count', { signal }), readUnread),
  markRead: (id: number, signal: AbortSignal) =>
    call(() => transport.post('/api/account/notifications/' + id + '/read', undefined, { signal }),
      value => ({ notification: readNotification(object(value)?.notification), unread: count(object(value)?.unread) ?? 0 })),
  markAllRead: (signal: AbortSignal) =>
    call(() => transport.post('/api/account/notifications/read-all', undefined, { signal }), done),
  streamUrl: () => apiOrigin + '/api/account/notifications/stream',
};
