<!-- index_updated: 2026-05-11 ; spec_files: API명세서_수정본.md ERD명세서.md omni-kit_수정안.sql 화면명세서.md 프론트엔드_개발가이드.md -->

# alerts

> **⚠️ 2026-05-11 정책 변경 (AL-1·AL-2·AL-3)**:
> - NOTIF-001~007 + DELIVERY-001~003 **1차 MVP 폐기** (AL-1). 외부 채널(EMAIL/SLACK/SMS/WEBHOOK/PUSH_FCM/PUSH_APNS) 알림과 배송 이력 API는 2차 MVP 확장 후보.
> - `alert` 테이블: `user_id UUID` → `sender_id VARCHAR` (AL-2). 'SYSTEM' 또는 user.user_id UUID 문자열. 메타는 `log_id`+`log_type` polymorphic 조인.
> - API 응답: `acknowledgedAt`/`acknowledged` → `readAt`/`isRead` (AL-3, SQL 그대로).
> - 종결 카탈로그: `web/docs/완료작업_정리.md §4 Alert · Notification 도메인` 참조.
>
> Domain: system alerts (ERROR/WARNING/MAINTENANCE) + site ANNOUNCEMENT (admin·manager 발송) · `alert_receiver` 펼침 · 인앱 알림 + WS-003 push only (외부 채널 폐기)
>
> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`에만 있다. 라인이 어긋나면 헤더 텍스트로 grep:
> `grep -nE "^### ALERT-[0-9]" spec/API명세서_수정본.md`
>
> ID convention: `EP_ID` = API endpoint ID. spec/기능명세서.md의 동명 prefix(ALERT-001, MAINT-001)는 **개념적 기능 그룹**(별개 체계). See `common/INDEX.md` ID VOCABULARIES.

---

## SPEC SOURCES

```
SPEC      FILE                          PRIMARY_RANGES
api       spec/API명세서.md             §10 Alerts L3898..L4222 (ALERT + NOTIF + DELIVERY)
erd       spec/ERD명세서.md             §4.33 alerts ; §4.33.1 alertRecipients ; §4.44 notificationChannels ; §4.45 notificationDeliveries
ddl       spec/schema_postgres.sql      L547 alerts ; L577 alert_recipients ; L696 notification_channels ; L712 notification_deliveries
screens   spec/화면명세서.md            WS-007 ; WS-012 (NOTIF panel) ; WS-008 (delivery monitor) ; mobile (admin/manager send)
```

---

## API ENDPOINTS — `spec/API명세서_수정본.md` §10 Alerts

GROUP abbreviations: `ALERT`=alerts (system + ANNOUNCEMENT). NOTIF/DELIV 폐기 (정책 AL-1, 2026-05-11).

```
GROUP   EP_ID         METHOD  PATH                                            NOTE
ALERT   ALERT-001     GET     /alerts                                         list (MVP-1, sender_id + log_id polymorphic 응답)
ALERT   ALERT-002     PATCH   /alerts/{alertId}/ack                           ack (alert_receiver.is_read=true, read_at=now())
ALERT   ALERT-003     POST    /sites/{siteId}/announcements                   ★ send announcement (Idempotency Redis/메모리 캐시, MVP-1)
ALERT   ALERT-004     GET     /sites/{siteId}/announcements/sent              sent log (MVP-1)
~~NOTIF   NOTIF-001~007~~                                                     **폐기 (AL-1)** — 외부 채널은 2차 MVP 확장 후보
~~DELIV   DELIVERY-001~003~~                                                  **폐기 (AL-1)** — 배송 이력 미사용
```

`★` = MVP-1 핵심 호출. ALERT-001/002/003/004 모두 MVP-1. WS-003 `alert.created`도 1차 MVP push.

---

## ERD ENTITIES — `spec/ERD명세서.md` (정책 AL-2 정합 필요)

```
ENTITY                 PK/FK_NOTES
alert                  PK alert_id (BIGINT) ; sender_id VARCHAR ('SYSTEM' 또는 user.user_id 문자열, FK 없음)
                       log_id BIGINT + log_type VARCHAR ('USER_LOG' | 'RECIPE_LOG') polymorphic 참조
                       alert_type IN ('ERROR','WARNING','MAINTENANCE','ANNOUNCEMENT')
                       severity IN ('INFO','WARN','ERROR','CRITICAL')
                       메타(siteId/robotId/executionId/jobId/stepOrder/errorCode)는 log_id+log_type 조인으로 펼침 — alert 컬럼 추가 없음
                       ANNOUNCEMENT 대상(targetUserId/targetGroupId)도 alert에 저장 X — alert_receiver 펼침으로 충분
alert_receiver         PK alert_receiver_id ; UNIQUE (alert_id, user_id) ; is_read BOOLEAN + read_at TIMESTAMPTZ
                       → ack 상태는 per-user (한 명 ack해도 다른 수신자는 unread 유지)
~~notificationChannels~~   **폐기 (AL-1)**
~~notificationDeliveries~~ **폐기 (AL-1)**
```

---

## DDL TABLES — `spec/omni-kit_수정안.sql`

```
TABLE             NOTES
alert             sender_id VARCHAR (변경 12, AL-2). FK 제거
alert_receiver    is_read/read_at 그대로 (AL-3은 API 응답만 정정)
~~notification_channels~~  폐기 (AL-1) — SQL에 처음부터 없음
~~notification_deliveries~~ 폐기 (AL-1) — SQL에 처음부터 없음
```

---

## FRONTEND SCREENS — `spec/화면명세서.md`

```
SCREEN_ID  TITLE                          LINE   ROLE                       WS_EVENTS
WS-007     알림/이벤트                    239    all (own + ANNOUNCEMENT)   alert.created
WS-012     회원정보 — NOTIF 패널          383    self                       -
WS-008     운영 모니터링 — 배송 패널      251    manager+                   -
mobile     알림 발송 + 확인               470    admin (site) / mgr (group) alert.created
```

WS-007 핵심 UX: severity 필터 / 알림 카드 / ack 처리 / ANNOUNCEMENT 강조 (severity=HIGH 또는 type=ANNOUNCEMENT는 desktop·tablet에서 강한 팝업)
mobile 발송: admin = 사이트 전체/그룹/단일, manager = 본인 그룹 worker 한정 (ALERT-003)

---

## POLICIES (treat as rules, not suggestions)

```
P-ALR-01  alert is unified table for system alerts (ERROR/WARNING/MAINTENANCE) + ANNOUNCEMENT
          → no separate announcement table ; alert_type column distinguishes
P-ALR-02  alert.sender_id (정책 AL-2): 'SYSTEM' literal for auto-generated system alerts ;
          user.user_id UUID string for admin/manager ANNOUNCEMENT ; FK 없음
          ANNOUNCEMENT row: sender_id = JWT.sub UUID 문자열 ; log_id/log_type = NULL (근거 로그 없음)
          system row:       sender_id = 'SYSTEM' ; log_id+log_type → user_log 또는 recipe_log 참조
P-ALR-03  Recipient targeting (alert 테이블에 저장 X, alert_receiver 펼침으로만 처리):
          - targetUserId set    → single-recipient announcement (alert_receiver 1행 펼침)
          - targetGroupId set   → group announcement (alert_receiver N행 펼침)
          - both NULL           → whole-site announcement (alert_receiver 사이트 ACTIVE 멤버 전부)
          - both set            → 어플리케이션 가드 (ANNOUNCEMENT_005)
P-ALR-04  Send permission: admin = site/group/user any target ; manager = own-group operators only
          → manager violation returns ANNOUNCEMENT_005
P-ALR-05  Content limits enforced server-side: title 1..200 chars ; content 1..2000 chars (DB TEXT unbounded)
          + sanitization for XSS-risk patterns (rejected with ANNOUNCEMENT_004) ; client renders as text node only
P-ALR-06  Rate limit per-admin: 10/min default + daily cap (mobile external network attack surface)
          → exceed returns ANNOUNCEMENT_003 (HTTP 429)
P-ALR-07  ALERT-003 requires Idempotency-Key (scope=ANNOUNCEMENT_SEND) — Redis sliding window 또는 메모리 캐시
          + user_log audit (log_type='AUDIT', title='ANNOUNCEMENT_SEND', content JSON, 정책 9-a)
~~P-ALR-08  Channel verification~~          폐기 (AL-1) — 외부 채널 없음
~~P-ALR-09  Delivery filtering per channel~~ 폐기 (AL-1)
P-ALR-10  Real-time push to desktop/tablet: severity=CRITICAL OR alertType=ANNOUNCEMENT → strong popup, persists until user ack
P-ALR-11  Mobile (MOBILE) external network: shorter Refresh expiration + abnormal-send anomaly alert (token theft mitigation)
P-ALR-12  errorCode 2-system separation:
          - HTTP API error.code (ALERT_001, ANNOUNCEMENT_001..005) - request-level
          - 도메인 에러 코드 (RB-*, GR-*, MQ-*, SY-*, SA-*, JB-*) - domain-level
            → 저장 위치: user_log.content 또는 recipe_log.content JSON 내부 errorCode 키 (정책 AL-2)
            → alert는 log_id+log_type으로 polymorphic 참조 ; ALERT-001 응답에서 백엔드가 조인 후 펼침
          NO mapping between them ; treated as independent vocabularies
P-ALR-13  alert_receiver.is_read=true 시 read_at=now() 동시 갱신 (DB CHECK ck_alert_read_consistency)
          API 응답: isRead/readAt (SQL 동일 컬럼, 정책 AL-3)
```

---

## ERROR CODES

```
ALERT_001          alert not found
ANNOUNCEMENT_001   sender not active admin/manager of the site                     (HTTP 403)
ANNOUNCEMENT_002   target user/operator not in same site                           (HTTP 422)
ANNOUNCEMENT_003   rate limit exceeded                                             (HTTP 429)
ANNOUNCEMENT_004   invalid content (empty / over length / sanitization rejected)   (HTTP 400)
ANNOUNCEMENT_005   manager attempted out-of-group target                           (HTTP 403)
~~CHANNEL_001~~    제거 (NOTIF 폐기 후속, AL-1)
audit              user_log (log_type='AUDIT', title='ANNOUNCEMENT_SEND') on ALERT-003 success/failure
```

---

## STATUS (2026-04-29)

```
BE                  ALERT-003/004 not started     ~6..10h (MVP-1 critical for mobile send)
                    ALERT-001/002 + NOTIF + DELIVERY  ~25..40h (MVP-2)
FE                  wireframe only                WS-007 ~6..8h ; mobile send/ack ~included in mobile 10..14h
owner               손지유
```

---

## CROSS-REFS

```
robots          alert.log_id+log_type='RECIPE_LOG' → recipe_log + robot 조인 ; system alerts source RB-* / GR-* in recipe_log.content.errorCode
executions      alert.log_id+log_type='RECIPE_LOG' → recipe_log JOIN robot_recipe ; executionId/jobId 메타는 조인 펼침
sites           alert site scope: log_id+log_type=USER_LOG → user_log.group_id → group.site_id 조인. ANNOUNCEMENT 대상은 alert_receiver 펼침
clients         MOBILE whitelist violation auto-creates admin warning alert (user_log.content.errorCode='MOBILE_FORBIDDEN_ACCESS' + alert log_id 참조)
monitoring      ~~DELIVERY-001 / WS-008 배송 패널~~ 폐기 (AL-1)
common          idempotency scope ANNOUNCEMENT_SEND (Redis/메모리 캐시) ; sanitization ; rate limit policy
websocket       alert.created event subscribed by WS-007 + mobile (1차 MVP push, AL-10)
```
