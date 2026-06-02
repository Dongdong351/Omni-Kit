import { useState } from 'react';

/**
 * "모바일 폰" 판별 — User-Agent 기반. 태블릿/PC 는 false (정책: 태블릿=데스크톱 취급).
 *
 * <p>operator 는 역할 기반으로 기기와 무관하게 /mobile 이라 이 훅이 필요 없고,
 * manager/admin 이 폰으로 접근했을 때만 안내 화면으로 보내는 데 쓰인다.
 * 폭(matchMedia)은 좁힌 데스크톱 창을 오판하므로 UA 로 판별. UA 는 세션 불변 → 1회 평가.
 *
 * <p>태블릿 제외: iPad / iPadOS(데스크톱 Mac 위장 + 터치) / Android 태블릿(Mobile 토큰
 * 없음) / 기타 Tablet·Silk·Kindle·PlayBook.
 */
function detectPhone(): boolean {
  if (typeof navigator === 'undefined') return false;
  const nav = navigator as Navigator & { vendor?: string; maxTouchPoints?: number };
  const ua = nav.userAgent || nav.vendor || '';

  const isTablet =
    /iPad/i.test(ua) ||
    (/Macintosh/.test(ua) && (nav.maxTouchPoints ?? 0) > 1) ||
    (/Android/i.test(ua) && !/Mobile/i.test(ua)) ||
    /Tablet|Silk|Kindle|PlayBook/i.test(ua);
  if (isTablet) return false;

  return /iPhone|iPod|Windows Phone|webOS|BlackBerry|IEMobile|Opera Mini/i.test(ua)
    || (/Android/i.test(ua) && /Mobile/i.test(ua))
    || /Mobile/i.test(ua);
}

export function useIsPhone() {
  const [phone] = useState(detectPhone);
  return phone;
}
