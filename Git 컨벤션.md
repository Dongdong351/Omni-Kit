# Git 컨벤션

## 작업 흐름 한눈에

- **처음으로 개발할 때**: 1번 → 2번 → 4번
- **평상시 개발할 때**: 2번 → 6-2번까지
- **하나의 기능 개발이 다 끝났을 때**: 2번 → 8번까지

---

## 1. 처음 레포 받을 때 (한 번만)

```bash
git clone <원격주소>

# 작업할 폴더로 이동하는 습관 들이기!
cd <프로젝트 폴더>
```

---

## 2. 매번 작업할 때 develop 브랜치로 이동

```bash
git switch develop
```

만약 에러 나면 → develop이 아직 로컬에 없을 수 있음

```bash
git fetch origin
git switch develop
```

---

## 3. 작업 시작 시 / 작업 중 develop 최신화

> "지금 기준 최신 develop을 내 브랜치에 반영"

```bash
git pull origin develop
```

작업 중간에 누군가 merge를 했으면 위 명령어로 최신화하세요.

---

## 4. 브랜치 전략

```
main        : 배포용 (직접 작업 ❌)
develop     : 통합 개발 브랜치
feature/*   : 기능 단위 작업 브랜치
```

### 브랜치 네이밍

`feature/(영역)-(기능)` 형식.

| 예시 | 영역 |
|------|------|
| `feature/web-monitor` | 프론트엔드 화면 |
| `feature/server-recipe` | Spring Boot API |
| `feature/ai-stt` | FastAPI AI 서버 |
| `feature/infra-docker` | 인프라 |
| `feature/control-jog` | 풀스택 기능 |

### 브랜치 생성 & 이동

```bash
# 현재 브랜치 확인
git branch

# 새 브랜치 만들면서 이동 (-c는 create)
git switch -c feature/(기능 이름)

# 이미 있는 브랜치로 이동
git switch (브랜치 이름)
```

---

## 5. 코딩하세요

---

## 6-1. 코딩 중간 or 끝나고 작업 흐름 남기기 ⭐

```bash
# 어떤 파일을 수정했는지 확인
git status

# 전체 변경 파일 스테이징
git add .
# 또는 특정 파일·폴더만
git add (파일명 또는 디렉토리명)

# 커밋 메시지는 6-2번 컨벤션에 맞춰서
git commit -m "메시지"

# 푸시
git push origin (브랜치명)
```

> 💡 git graph 깔고 자주 확인하면서 브랜치 최신화 맞추기!

---

## 6-2. 커밋 메시지 컨벤션

### 타입 4가지

| 타입 | 용도 |
|------|------|
| `chore` | 프로젝트가 돌아가게 하기 위한 준비 작업 (의존성 추가·설정 변경·Docker 등) |
| `feat` | 새로운 기능 추가 |
| `fix` | 버그 수정 |
| `docs` | `.md` 파일 수정 |

### 형식

```
type: 기능명 - 상세 설명
```

### 예시

```
feat: 모니터링 - 시뮬레이터 iframe 임베드 어댑터 추가
feat: 제어 - 방향 버튼 press/release 모델 적용
fix: E-Stop - WS 끊김 시 비활성화되는 문제 수정
fix: STT - Whisper 응답 빈 문자열 시 UNKNOWN 반환 처리
chore: docker-compose에 postgres healthcheck 추가
chore: prettier·eslint 의존성 추가
docs: README 환경 변수 표 갱신
```

### 규칙

- 한 커밋 = 한 가지 변경 (여러 작업 섞지 말기)
- 제목 줄은 50자 이내
- 마침표 ❌
- 현재형으로 작성 ("추가" ✅, "추가했음" ❌)

---

## 자주 쓰는 명령어 모음

```bash
git log --oneline        # 커밋 로그 요약
git branch               # 브랜치 목록 확인
git switch 브랜치명       # 브랜치 이동
git fetch --prune        # 원격에서 삭제된 브랜치를 로컬에서도 정리

# 고수들은 잘 씀
git stash                # 임시 저장
git stash pop            # 다시 적용
```

---

## 7. 기능 구현이 다 되면 MR 올리고 Merge하기

- **GitLab은 Merge Request**, GitHub은 Pull Request
- **맡은 기능이 완전히 다 구현되었을 때 MR 올리기**
  - 오늘 일 다 끝났다거나 잠깐 쉬기 전엔 6-1번으로 push만!
- ⚠️ **MR 올릴 때 무조건 `develop` 브랜치 대상으로** (`main` 절대 금지!)
- 팀원들이 approve 하면 merge 버튼 활성화
- merge 후 팀 전원에게 연락 남기기 (MM·카톡방 등)

### Merge 후 브랜치 정리

원격은 자동 삭제 설정 가능, **로컬은 수동으로** 정리해야 합니다.

**로컬 브랜치 삭제**

```bash
git branch -d (브랜치명)
# 예시
git branch -d feature/web-monitor
```

**원격 브랜치 삭제** (자동 삭제 설정 안 했을 때)

```bash
git push origin --delete (브랜치명)
# 예시
git push origin --delete feature/web-monitor
```

---

## 8. MR(=PR) 양식

```markdown
## 📌 작업 개요
* **기능:** (예: 방향 버튼 컨트롤러)
* **영역:** [ ] web  [ ] server  [ ] ai  [ ] infra
* **관련 이슈:** #(번호)

## 🛠 변경 사항
* **추가:** (새로 만든 화면·API·컴포넌트)
* **수정:** (기존 동작 변경분)
* **삭제:** (제거한 코드·파일)

## 🗄 DB 스키마 변경 여부
- [ ] 변경 없음
- [ ] 변경 있음 → `db/init.sql` 수정분 같이 포함

## 🔑 환경 변수 변경 여부
- [ ] 변경 없음
- [ ] 변경 있음 → `.env.example` 갱신, README 반영

## ✅ 테스트
- [ ] 로컬에서 직접 동작 확인
- [ ] 다른 기능 회귀 영향 확인
- [ ] (해당 시) 실로봇 또는 Mock으로 시나리오 검증

## 📢 리뷰어에게
* (특별히 봐줬으면 하는 부분, 결정이 모호했던 지점, 알려진 한계)
```
