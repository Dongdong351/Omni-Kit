import type { Alert, AlertSeverity } from './auth/types';
import { setAccessToken } from './auth/tokenStore';

/** 단일 세션 정책 — 백엔드 SessionKicker.SUPERSEDED 와 동일. */
const WS_SUPERSEDED = 4401;

export function createRobotWs(
  path: string,
  jwt: string,
  onMessage: (eventType: string, data: unknown) => void,
): { close: () => void } {
  const url = buildWsUrl(path, jwt);
  const ws = new WebSocket(url);
  let closeRequested = false;
  ws.onmessage = (e) => {
    try {
      const msg = JSON.parse(e.data as string) as { eventType: string; data: unknown };
      onMessage(msg.eventType, msg.data);
    } catch { /* ignore malformed */ }
  };
  ws.onopen = () => {
    if (closeRequested) ws.close();
  };
  ws.onclose = (event) => {
    if (event.code !== WS_SUPERSEDED || closeRequested) return;
    setAccessToken(null);
    try { sessionStorage.setItem('omni-kit.takeover', '1'); } catch { /* ignore quota */ }
    if (!window.location.pathname.startsWith('/login')) {
      window.location.href = '/login?takeover=1';
    }
  };
  return {
    close() {
      closeRequested = true;
      if (ws.readyState === WebSocket.OPEN) ws.close();
    },
  };
}

export function alertFromWsPayload(data: unknown): Alert | null {
  if (!data || typeof data !== 'object') return null;
  const payload = data as {
    alertId?: string | number;
    senderId?: string | number;
    senderName?: string;
    alertType?: string;
    severity?: string;
    title?: string;
    content?: string;
    logId?: string | number;
    logType?: string;
    createdAt?: string;
  };
  if (payload.alertId == null || !payload.title) return null;
  return {
    alertId: String(payload.alertId),
    senderId: payload.senderId == null ? 'SYSTEM' : String(payload.senderId),
    senderName: payload.senderName,
    alertType: payload.alertType ?? 'SYSTEM',
    severity: normalizeAlertSeverity(payload.severity),
    title: payload.title,
    content: payload.content ?? '',
    logId: payload.logId == null ? undefined : String(payload.logId),
    logType: normalizeLogType(payload.logType),
    isRead: false,
    createdAt: payload.createdAt ?? new Date().toISOString(),
  };
}

function buildWsUrl(path: string, jwt: string) {
  const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
  const rawBase = (import.meta.env.VITE_WS_URL ?? `${protocol}://${window.location.host}`).replace(/\/+$/, '');
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const endpoint = rawBase.endsWith('/ws') && normalizedPath.startsWith('/ws/')
    ? `${rawBase}${normalizedPath.slice('/ws'.length)}`
    : `${rawBase}${normalizedPath}`;
  const sep = endpoint.includes('?') ? '&' : '?';
  return `${endpoint}${sep}ticket=${encodeURIComponent(jwt)}`;
}

function normalizeAlertSeverity(value?: string): AlertSeverity {
  if (value === 'CRITICAL' || value === 'ERROR' || value === 'WARN' || value === 'INFO') return value;
  return 'INFO';
}

function normalizeLogType(value?: string): Alert['logType'] {
  if (value === 'USER_LOG' || value === 'RECIPE_LOG') return value;
  return undefined;
}
