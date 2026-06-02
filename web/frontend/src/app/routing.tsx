import { Navigate, Outlet, useLocation } from 'react-router';
import { useAuth } from '../lib/auth/AuthContext';
import { isLinuxDesktopClient, tokenHasWebAuthn } from '../lib/auth/tokenStore';
import { isAdmin, isDeviceUsable, type SiteRole } from '../lib/auth/types';
import { useIsPhone } from '../lib/auth/useIsPhone';

// ⚠ 시현용 우회 — Linux 데스크톱은 OS platform authenticator 부재로 WebAuthn 가 동작 안 함.
// 시현 종료 후 제거 또는 ENV 게이팅 권장. 실 서비스는 USB 보안키 사용 필수.
function webAuthnGatePassed(accessToken: string | null): boolean {
  return tokenHasWebAuthn(accessToken) || isLinuxDesktopClient();
}

// ⚠ 시현용 우회 — device 게이트도 Linux 데스크톱 한정 통과. 실 서비스 사용자는 모두 device 등록 필수.
function deviceGatePassed(device: Parameters<typeof isDeviceUsable>[0]): boolean {
  return isDeviceUsable(device) || isLinuxDesktopClient();
}

/**
 * 권한별 device 검사 분기 (정책 2026-05-20 — 모든 role 하드웨어 락 강제):
 *   admin/manager/operator 모두 APPROVED device + WebAuthn 어설션 필수.
 *   첫 admin device 는 등록 시 자동 승인 (부트스트랩). operator/manager 는 admin 승인 대기.
 *
 * 기기×역할 라우팅:
 *   operator           → /mobile (역할 기반)
 *   manager/admin + 폰 → /use-desktop 안내
 *   manager/admin + 태블릿/PC → /dashboard
 */
function deviceGateBypassed(_authority?: SiteRole) {
  // 더 이상 어떤 role 도 device 게이트를 우회하지 않는다. 함수는 시그니처 유지를 위해 남겨둠.
  return false;
}

export function PublicOnlyRoute() {
  const { isAuthenticated, user, device, accessToken, booting } = useAuth();
  const phone = useIsPhone();
  if (booting) {
    return null;
  }
  if (!isAuthenticated) {
    return <Outlet />;
  }
  if (!deviceGateBypassed(user?.authority) && !deviceGatePassed(device)) {
    return <Navigate to="/pending-approval" replace />;
  }
  // admin/manager 는 현재 토큰에 webauthnCredentialId 가 있어야 dashboard 진입.
  // 없으면 (=비밀번호 단계까지만 통과) /pending-approval 로 보내 WebAuthn 어설션 강제.
  // (Linux 데스크톱은 시현용 우회 — 위 webAuthnGatePassed 참조)
  if (!deviceGateBypassed(user?.authority) && !webAuthnGatePassed(accessToken)) {
    return <Navigate to="/pending-approval" replace />;
  }
  if (user?.authority === 'operator') {
    return <Navigate to="/mobile" replace />;
  }
  return <Navigate to={phone ? '/use-desktop' : '/dashboard'} replace />;
}

export function ProtectedRoute({ roles, adminOnly, desktopOnly }: { roles?: SiteRole[]; adminOnly?: boolean; desktopOnly?: boolean }) {
  const { isAuthenticated, user, device, accessToken, booting } = useAuth();
  const phone = useIsPhone();
  const location = useLocation();
  if (booting) {
    return null;
  }
  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  if (!deviceGateBypassed(user.authority) && !deviceGatePassed(device)) {
    return <Navigate to="/pending-approval" replace />;
  }
  // admin/manager — 토큰에 webauthnCredentialId 가 없으면 WebAuthn 어설션 미통과 → /pending-approval 로.
  // (Linux 데스크톱은 시현용 우회 — webAuthnGatePassed 참조. 실 서비스는 USB 키 필수)
  if (!deviceGateBypassed(user.authority) && !webAuthnGatePassed(accessToken)) {
    return <Navigate to="/pending-approval" replace />;
  }
  if (adminOnly && !isAdmin(user)) {
    return <Navigate to={defaultRouteFor(user.authority)} replace />;
  }
  if (roles?.length && !roles.includes(user.authority)) {
    return <Navigate to={defaultRouteFor(user.authority)} replace />;
  }
  // operator 는 역할 가드(roles/adminOnly)에서 이미 /mobile 로 분기됨.
  // 데스크톱 영역에 manager/admin 이 폰으로 들어오면 안내 화면으로.
  if (desktopOnly && phone && user.authority !== 'operator') {
    return <Navigate to="/use-desktop" replace />;
  }
  return <Outlet />;
}

/**
 * /use-desktop 게이트 — manager/admin 이 폰으로 접근했을 때만 안내 페이지를 보여준다.
 * operator → /mobile, 태블릿/PC → /dashboard, 미인증 → /login (막다른 길·루프 방지).
 */
export function DesktopOnlyRoute() {
  const { isAuthenticated, user, booting } = useAuth();
  const phone = useIsPhone();
  if (booting) {
    return null;
  }
  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }
  if (user.authority === 'operator') {
    return <Navigate to="/mobile" replace />;
  }
  if (!phone) {
    return <Navigate to="/dashboard" replace />;
  }
  return <Outlet />;
}

export function PendingApprovalRoute() {
  const { isAuthenticated, device, accessToken, booting } = useAuth();
  if (booting) {
    return null;
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  // device 가 APPROVED 라도 토큰에 webauthnCredentialId 가 없으면 여전히 WebAuthn 단계 필요.
  // 폴링이 device 를 APPROVED 로 갱신해도 라우트가 곧장 /dashboard 로 보내버려 WebAuthn
  // 어설션이 trigger 되지 않던 race 를 차단.
  // (Linux 데스크톱은 시현용 우회 — webAuthnGatePassed / deviceGatePassed 참조. 실 서비스는 USB 키 필수)
  if (deviceGatePassed(device) && webAuthnGatePassed(accessToken)) {
    return <Navigate to="/dashboard" replace />;
  }
  return <Outlet />;
}

function defaultRouteFor(authority: SiteRole) {
  return authority === 'operator' ? '/mobile' : '/dashboard';
}
