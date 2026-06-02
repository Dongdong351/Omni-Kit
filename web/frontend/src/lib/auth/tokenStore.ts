const tokenKey = 'omni-kit.access-token';

let accessToken: string | null = window.localStorage.getItem(tokenKey);
const listeners = new Set<(token: string | null) => void>();

export function getAccessToken() {
  return accessToken;
}

/**
 * ⚠ 시현용 우회 — Linux 데스크톱(Ubuntu 등) 클라이언트 감지.
 *
 * Linux 는 OS 차원의 platform authenticator(Windows Hello / Touch ID 류)가 없어
 * Chrome 에서 WebAuthn PIN 흐름이 동작하지 않는다. 시현 환경에서 우분투 접속이 필요해
 * 임시로 WebAuthn 검증을 우회한다.
 *
 * 실 서비스에서는 우분투 사용자도 반드시 USB 보안키(YubiKey 등) 또는 휴대폰 hybrid
 * 인증을 거쳐야 한다. 이 우회는 시현 종료 후 제거 또는 환경 변수로 게이팅 권장.
 *
 * Android 의 User-Agent 도 "Linux" 토큰을 포함하므로 명시적으로 제외한다 (operator
 * 모바일 정책 영향 방지).
 */
export function isLinuxDesktopClient(): boolean {
  if (typeof navigator === 'undefined') return false;
  const ua = navigator.userAgent;
  return /Linux/i.test(ua) && !/Android/i.test(ua);
}

/**
 * JWT payload 의 webauthnCredentialId claim 존재 여부.
 * 비밀번호만으로 발급된 임시 토큰엔 null, WebAuthn 어설션 후 발급된 토큰엔 채워진다.
 * 라우팅 가드가 "이번 세션에서 WebAuthn 통과했는가" 를 판정할 때 사용.
 */
export function tokenHasWebAuthn(token: string | null): boolean {
  if (!token) return false;
  try {
    const payloadB64 = token.split('.')[1];
    if (!payloadB64) return false;
    // base64url → base64 보정
    const padded = payloadB64.replace(/-/g, '+').replace(/_/g, '/').padEnd(payloadB64.length + (4 - payloadB64.length % 4) % 4, '=');
    const payload = JSON.parse(atob(padded));
    return typeof payload.webauthnCredentialId === 'string' && payload.webauthnCredentialId.length > 0;
  } catch {
    return false;
  }
}

export function setAccessToken(token: string | null) {
  accessToken = token;
  if (token) {
    window.localStorage.setItem(tokenKey, token);
  } else {
    window.localStorage.removeItem(tokenKey);
  }
  // 토큰 갱신을 React state 로 전파 — interceptor 가 refresh 한 새 토큰이
  // AuthContext 의 state.accessToken 에 반영돼야 WS effect 가 재연결됨.
  for (const cb of listeners) cb(token);
}

export function onAccessTokenChange(cb: (token: string | null) => void) {
  listeners.add(cb);
  return () => { listeners.delete(cb); };
}
