const tokenKey = 'omni-kit-mobile.access-token';

let accessToken: string | null = window.localStorage.getItem(tokenKey);
const listeners = new Set<(token: string | null) => void>();

export function getAccessToken() {
  return accessToken;
}

export function setAccessToken(token: string | null) {
  accessToken = token;
  if (token) {
    window.localStorage.setItem(tokenKey, token);
  } else {
    window.localStorage.removeItem(tokenKey);
  }
  for (const cb of listeners) cb(token);
}

export function onAccessTokenChange(cb: (token: string | null) => void) {
  listeners.add(cb);
  return () => { listeners.delete(cb); };
}
