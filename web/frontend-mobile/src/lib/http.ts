import axios, { AxiosError, type AxiosInstance } from 'axios';
import type { ApiResponse } from './types/api';
import { getAccessToken, setAccessToken } from './auth/tokenStore';

declare module 'axios' {
  export interface InternalAxiosRequestConfig {
    _retried?: boolean;
  }
}

export const http: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '/api/v1',
  withCredentials: true,
});

http.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshing: Promise<string | null> | null = null;

http.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<ApiResponse<unknown>>) => {
    const original = error.config;
    const isRefreshCall = original?.url?.endsWith('/auth/refresh');
    const errorCode = error.response?.data?.error?.code;
    // 단일 세션 takeover (AUTH_031) — 다른 기기에서 같은 계정 로그인이 발생.
    if (errorCode === 'AUTH_031') {
      setAccessToken(null);
      try { sessionStorage.setItem('omni-kit-mobile.takeover', '1'); } catch { /* ignore */ }
      window.location.href = '/login?takeover=1';
      return Promise.reject(error);
    }
    if (error.response?.status === 401 && original && !original._retried && !isRefreshCall) {
      original._retried = true;
      refreshing ??= refreshAccessToken();
      const next = await refreshing;
      refreshing = null;
      if (next) {
        original.headers.Authorization = `Bearer ${next}`;
        return http(original);
      }
      window.location.href = '/login';
    }
    return Promise.reject(error);
  },
);

export async function unwrap<T>(request: Promise<{ data: ApiResponse<T> }>): Promise<T> {
  const response = await request;
  if (!response.data.success) {
    throw new Error(response.data.error?.message ?? '요청 처리에 실패했습니다.');
  }
  return response.data.data;
}

async function refreshAccessToken() {
  try {
    const data = await unwrap<{ accessToken: string | null }>(http.post('/auth/refresh'));
    setAccessToken(data.accessToken);
    return data.accessToken;
  } catch {
    setAccessToken(null);
    return null;
  }
}

export function idempotencyKey(): string {
  return crypto.randomUUID?.() ?? `key-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
