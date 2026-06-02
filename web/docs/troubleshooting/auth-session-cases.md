# Omni-Kit 인증·세션 도메인 트러블슈팅 사례집

> 작성일: 2026-05-19
> 대상 도메인: 인증(AUTH-002/018/022), 단일 세션 정책, JWT/Redis denylist, 블루-그린 배포
> 스택: Spring Boot 3.5 / Java 21 / PostgreSQL / Redis / Mosquitto / React 19 + TanStack Query

---

## 사례 1. 단일 세션이 안 먹힘 — 다중 로그인 미차단 (원인 3겹)

### 증상
계정당 1세션(후입선출: 새 로그인 시 기존 세션 무효)이어야 하는데, 다른 브라우저/기기로
로그인해도 **기존 세션이 만료되지 않고** 두 세션이 동시에 살아 있었다.

### 핵심 교훈
원인이 **3겹**으로 쌓여 있었고, **앞의 2개를 고쳐도 증상이 그대로**여서 진짜 원인이
가려져 있었다. 추측이 아니라 **서버측 증거(백엔드 로그·Redis·Postgres)**로 가려냈다.

---

### 원인 1 — 인메모리 denylist ↔ 블루-그린 토폴로지 불일치

단일 세션 로직 자체는 존재했다. `WebAuthnService.authenticationVerify`(AUTH-022)에서:

1. `loginSessionRepository.revokeAllByUserId(...)` — 기존 세션 DB revoke
2. `accessTokenDenylist.revokeUserBefore(userId, epoch)` — 그 시점 이전 발급 토큰 거부 등록
3. `sessionKicker.kick(userId)` — 활성 WS 강제 종료

`JwtAuthFilter`도 매 요청 `isUserRevokedAt(userId, iat)`로 정상 검사했다. **로직은 맞았다.**

문제는 `AccessTokenDenylist`가 **단일 JVM 인메모리 `ConcurrentHashMap`**(1차 MVP,
주석에 "JVM 재시작 시 휘발 / 2차 MVP Redis 전환 검토" 명시)이었다는 점이다. 그런데 운영은
**블루-그린 = `spring-blue` + `spring-green` 두 JVM 동시 가동**(Nginx upstream 한 줄
교체로 전환). 한 인스턴스에 등록한 takeover epoch가 다른 색·재기동·재배포에 전파되지
않아, 옛 access token이 epoch 없는 인스턴스에서 계속 통과했다.

> 보조 사실: DB 세션 revoke는 공유 Postgres라 refresh 경로는 정상 차단됐다.
> 무력화된 건 **무상태 access token(15분)** 의 즉시 무효화뿐이었다.

**해결 1 (`40161cc`)**: `AccessTokenDenylist`를 **Redis 백킹**으로 이전. 두 색이 동일
거부 상태를 공유하고 재기동에도 생존. 공개 시그니처를 유지해 호출처 4곳 무변경.

→ 옳은 수정이었으나 **증상은 그대로**. 더 깊은 원인이 있었다.

---

### 원인 2 — 초 단위 epoch + `-1`초 안전 마진 (잠재 결함)

takeover epoch 계산이 `epoch = min(token.issuedAt(), now) - 1` 이고 JWT `iat`는
**epoch 초** 단위, 필터는 `iat < epoch`로 거부했다.

```
A 로그인(iat=T) → B 로그인(now=T, 같은 1초) → epoch = T - 1
isUserRevokedAt(A): A_iat(T) < epoch(T-1)  →  false  →  A 안 끊김
```

즉 A·B 로그인이 **같은(또는 인접) 1초** 안이면 A가 무효화되지 않는다. "테스트 시 5초
대기" 같은 우회가 필요했고, 이는 "즉시 로그아웃"이 아니라는 뜻이었다.

---

### 원인 3 — (결정적) 단일 세션 코드가 실제 로그인 경로에 아예 없음

Redis 이전 후에도 다중 로그인이 계속되자, 라이브 워처와 백엔드 로그로 증거를 수집했다.

| 증거 | 관측 |
|------|------|
| `spring-<active>` 로그 | `AUTH-002 login ok`(비밀번호 로그인)만 다수. **WebAuthn `authentication/verify`(AUTH-022) 0건** |
| `login_session` 테이블 | 1행 고정, 추가·revoke 0 |
| Redis `denylist:takeover:*` | 키 0개 (takeover 한 번도 실행 안 됨) |

원인: **단일 세션 takeover는 `WebAuthnService.authenticationVerify`(AUTH-022)에만**
구현돼 있었다. 그러나 실제 로그인 경로는 **`AuthService.login`(AUTH-002, 비밀번호)** —
이 메서드는 `jwtTokenProvider.issueAccessToken(...)`으로 토큰을 바로 발급·반환하면서
`login_session` INSERT도, 세션 revoke도, denylist 등록도 **전혀 하지 않는다**
(`@Transactional(readOnly = true)`).

악화 요인 (인프라 설정): 운영 컨테이너 env `OMNIKIT_SECURITY_DEV_SKIP_DEVICE_CHECK=true`
가 `application.yml` prod 프로필의 `false`를 **덮어쓴다**. Spring에서 환경변수가
프로파일 yaml보다 우선순위가 높기 때문(application.yml의 "prod가 덮어쓴다" 주석은
틀림). 그래서 WebAuthn/device 단계가 운영에서 스킵되고, 로그인이 takeover가 있는
경로를 절대 지나지 않았다.

→ 원인 1·2 수정은 옳았지만 **그 코드에 도달하는 경로가 없어** 효과가 없었던 것.

---

### 최종 해결 (`5f64a60`) — 시간 비교 폐기 + 모든 발급 지점 적용

시간(epoch) 비교 방식을 버리고 **사용자별 "현재 토큰 jti" 화이트리스트**로 교체했다.

- Redis 키 `denylist:current:<userId>` = 그 사용자의 최신 발급 access token `jti`.
- 토큰 발급 시 `AccessTokenDenylist.setCurrentToken(userId, jti, ttl)`로 덮어씀.
- `JwtAuthFilter` / `JwtHandshakeInterceptor`: `!isCurrent(userId, jti)` → `AUTH_031`.
- admin 강제 만료: `revokeUser(userId)` — sentinel로 어떤 실제 jti와도 불일치시킴.
- 키 부재 시 `isCurrent`=true (fail-open) — Redis 손실/도입 전 토큰을 잠그지 않음.

jti **동치 비교**라 시간 무관 → **대기 0초·순서 무관·같은-초 충돌 없음**(원인 2 제거).
그리고 **토큰 발급 4지점 모두**에 `setCurrentToken`을 넣어 경로 누락(원인 3)을 제거:

| 발급 지점 | 경로 |
|-----------|------|
| `AuthService.login` | 비밀번호 로그인 (AUTH-002) — **빠져 있던 핵심** |
| `WebAuthnService.authenticationVerify` | WebAuthn 인증 (AUTH-022) |
| `AuthSessionService.refresh` | refresh 토큰 회전 |
| `MfaChallengeService` | admin MFA 로그인 (AUTH-018) |

기존 epoch API(`revokeUserBefore`/`isUserRevokedAt`)는 제거. jti 단건 거부
(`revoke`/`isRevoked`, 명시적 로그아웃용)는 유지.

### 검증 (운영 PASS)
배포: Jenkins 빌드 #197 = `5f64a60` SUCCESS, active=blue
`omnikit/spring:20260519-124730-5f64a60`, health UP, Redis PONG.

라이브 증거(2회 로그인 테스트, 대기 없음):

```
denylist:current:<user> 값: 2835f2be → 894f9091 → 62108d82   (새 로그인마다 jti 교체)
spring-<active> 로그: "AUTH_031 takeover-denied ... jti=..."  (옛 토큰 요청 즉시 거부)
```

새 로그인이 현재 jti를 덮어쓰고, 직전 토큰은 다음 요청에서 `AUTH_031`로 즉시 거부됨을
확인. **다중 로그인 차단 정상 동작.**

### 남은 사항 (이번 범위에서 분리)
- 운영 env `OMNIKIT_SECURITY_DEV_SKIP_DEVICE_CHECK=true`(WebAuthn/device 스킵)는
  별개 보안·인프라 결정이라 미해결로 분리. WebAuthn 강제 여부는 추후 결정 필요.
- 프론트가 `AUTH_031`/401 응답에서 실제 로그인 화면으로 리다이렉트하는지(인터셉터
  반영) UX 확인 권장. 서버측 거부는 검증 완료.

### 교훈
1. **"코드가 맞다"와 "동작이 맞다"는 다르다.** 로직이 정확해도 배포 토폴로지
   (블루-그린=다중 JVM)·실제 호출 경로(비번 vs WebAuthn)·운영 설정(env가 yaml override)
   과 안 맞으면 무력화된다.
2. **추측 대신 서버측 증거.** 백엔드 로그·Redis 키·DB 행으로 "takeover 0건"을
   확인하고서야 진짜 원인(경로 누락)이 드러났다.
3. **단일 세션은 토큰 발급의 단일 지점/공통 처리에 둬야 한다.** 한 경로(WebAuthn)에만
   두면 다른 경로(비번)가 통째로 우회한다.
4. **시간 비교보다 동치(jti) 비교.** 초 단위·마진은 경계 충돌을 낳는다.
