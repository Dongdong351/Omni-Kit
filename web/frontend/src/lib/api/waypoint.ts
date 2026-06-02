import { http, unwrap } from '../http';
import type { Waypoint } from './domain';
import { shouldUseLocalSeedData } from '../../pages/pageData';

interface BackendWaypoint {
  // backend 가 Snowflake Long ID 를 String 으로 직렬화 (JS Number 정밀도 손실 방지).
  waypointId: string;
  siteId: string;
  name: string;
  posX: number;
  posY: number;
  posZ: number;
  rotX: number;
  rotY: number;
  rotZ: number;
  createdBy?: string;
  createdByName?: string;
  createdAt?: string;
}

function mapWaypoint(w: BackendWaypoint): Waypoint {
  return {
    waypointId: w.waypointId,
    siteId: w.siteId,
    name: w.name,
    posX: Number(w.posX),
    posY: Number(w.posY),
    posZ: Number(w.posZ),
    rotX: Number(w.rotX),
    rotY: Number(w.rotY),
    rotZ: Number(w.rotZ),
    createdBy: w.createdBy,
    createdByName: w.createdByName,
    createdAt: w.createdAt,
  };
}

export interface WaypointPayload {
  name: string;
  posX: number;
  posY: number;
  posZ: number;
  rotX: number;
  rotY: number;
  rotZ: number;
}

// dev seed 모드 (localhost + DEV) 에서는 백엔드 미적용/미인증이라도 흐름 검증이 가능하도록
// localStorage 로 waypoint 풀을 영속화한다 (새로고침해도 유지). VITE_USE_BACKEND_DATA=true 면 실 API 사용.
const LS_WAYPOINTS_KEY = 'omni-kit.dev.waypoints';

function loadLocalWaypoints(): Waypoint[] {
  try {
    const raw = window.localStorage.getItem(LS_WAYPOINTS_KEY);
    return raw ? (JSON.parse(raw) as Waypoint[]) : [];
  } catch {
    return [];
  }
}

function saveLocalWaypoints(items: Waypoint[]) {
  try { window.localStorage.setItem(LS_WAYPOINTS_KEY, JSON.stringify(items)); } catch { /* quota */ }
}

export function getWaypoints(): Promise<Waypoint[]> {
  if (shouldUseLocalSeedData()) return Promise.resolve(loadLocalWaypoints());
  return unwrap<BackendWaypoint[]>(http.get('/waypoints')).then((items) => items.map(mapWaypoint));
}

export function createWaypoint(payload: WaypointPayload): Promise<Waypoint> {
  if (shouldUseLocalSeedData()) {
    const wp: Waypoint = {
      waypointId: `local-wp-${Date.now()}`,
      siteId: '1',
      name: payload.name,
      posX: payload.posX,
      posY: payload.posY,
      posZ: payload.posZ,
      rotX: payload.rotX,
      rotY: payload.rotY,
      rotZ: payload.rotZ,
      createdByName: '로컬 사용자',
      createdAt: new Date().toISOString(),
    };
    const current = loadLocalWaypoints();
    saveLocalWaypoints([wp, ...current]);
    return Promise.resolve(wp);
  }
  return unwrap<BackendWaypoint>(http.post('/waypoints', payload)).then(mapWaypoint);
}

export function updateWaypoint(waypointId: string, payload: Partial<WaypointPayload>): Promise<Waypoint> {
  if (shouldUseLocalSeedData()) {
    const current = loadLocalWaypoints();
    const idx = current.findIndex((w) => w.waypointId === waypointId);
    if (idx < 0) return Promise.reject(new Error('waypoint not found'));
    const merged = { ...current[idx], ...payload };
    const updated = current.map((w, i) => (i === idx ? merged : w));
    saveLocalWaypoints(updated);
    return Promise.resolve(merged);
  }
  return unwrap<BackendWaypoint>(http.put(`/waypoints/${waypointId}`, payload)).then(mapWaypoint);
}

export function deleteWaypoint(waypointId: string): Promise<unknown> {
  if (shouldUseLocalSeedData()) {
    const current = loadLocalWaypoints();
    saveLocalWaypoints(current.filter((w) => w.waypointId !== waypointId));
    return Promise.resolve(undefined);
  }
  return unwrap(http.delete(`/waypoints/${waypointId}`));
}
