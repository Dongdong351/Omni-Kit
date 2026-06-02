import { useEffect, useState } from 'react';

export function useAsyncData<T>(loader: () => Promise<T>, fallback: T, deps: unknown[] = []) {
  const [data, setData] = useState<T>(fallback);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    if (shouldUseLocalSeedData()) {
      setData(fallback);
      setLoading(false);
      setError('');
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    setError('');
    loader()
      .then((next) => {
        if (!cancelled) setData(next);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '데이터를 불러오지 못했습니다.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, deps);

  return { data, setData, loading, error, setError };
}

/**
 * 시드 데이터 사용 토글 (2026-05-19 이후 항상 false).
 *
 * <p>옛 dev 자동 시드 분기 잔재. 분기 전체를 제거하는 대신 false 로 고정해 호출처는
 * 그대로 두었다 — 후속 cleanup 에서 호출부와 함께 제거 가능.
 */
export function shouldUseLocalSeedData() {
  return false;
}

/**
 * 백엔드는 UTC ISO 8601 (예: "2026-05-19T04:45:23Z") 로 시간을 전달한다.
 * 화면 표시는 항상 한국 시간(Asia/Seoul) 기준, 24시간제 — 사용자 브라우저 TZ 와 무관하게 일관.
 * hourCycle h23: ko-KR 기본 12시간제(오전/오후)가 "오후 1시" 를 "01:45" 로 보여 12시간 오차로 오인되는 문제 차단.
 */
export function formatDate(value?: string) {
  if (!value) return '-';
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    hourCycle: 'h23',
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value));
}

export function idempotencyKey() {
  return crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
