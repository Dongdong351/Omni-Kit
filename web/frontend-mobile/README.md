# Omni-Kit Mobile Frontend (operator)

operator(현장 작업자) 전용 모바일 웹 프런트엔드.
기존 데스크톱·태블릿 통합 프런트(`web/frontend`)와 별개 빌드이며,
동일 백엔드(`localhost:8080`) 를 `/api`, `/auth`, `/ws` 프록시로 공유한다.

## 화면 범위 (모바일 와이어프레임 기준)

- 로그인 (siteCode + employeeNumber + password)
- 메인 한 화면(operator 우선):
  - **정지** — 본인 그룹 로봇 일괄/단건 E-Stop
  - **작업 선택 및 시작** — 사이트에서 노출된 작업 선택 후 시작
  - **마이크 토글** — 음성 명령 on/off (현재 UI 토글만)
  - **알림 확인** — 미확인/긴급/공지 필터 + 개별 ack
- admin / manager 로그인 시 동일 화면 상단에 **로봇 선택** 패널이 추가로 노출됨.

데이터 편집·로봇 상세 제어 등 admin/manager 전용 기능은 데스크톱 프런트엔드에서 수행한다.

## 실행

```bash
npm install
npm run dev      # http://localhost:5174
npm run build    # dist/
npm run preview  # 빌드 결과 미리보기
```

백엔드는 `localhost:8080` 에서 떠 있어야 한다. `vite.config.ts` 프록시 설정 참조.

## 자산 출처

- `src/styles/wireframe.css` — `web/docs/spec/모바일_와이어프레임/styles.css` 원본 복사 + 폰트 경로만 `/fonts/...` 절대경로로 변환.
- `public/fonts/GmarketSans-*.woff2` — 와이어프레임 폰트 파일 그대로.

## 의도된 의존성 정리

- WebAuthn / Three.js / React Query / Lucide 등 데스크톱 의존성은 모바일에서 필요 없으므로 제외.
- 의도적으로 `axios + react-router + react` 만으로 동작하도록 최소 구성.
- 향후 셰어드 패키지가 필요해지면 pnpm workspace 도입 검토.
