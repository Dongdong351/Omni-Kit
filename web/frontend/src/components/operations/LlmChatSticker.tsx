import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from 'react';
import { MessageCircle, X } from 'lucide-react';
import { createRobotWs } from '../../lib/ws';

/**
 * 실시간 제어 페이지의 LLM 대화 뷰어 (2026-05-16, 2026-05-18 백엔드 연동).
 *
 * <p>플로팅 스티커 버튼을 클릭하면 채팅 팝업이 열린다. 로봇이 발행하는
 * {@code evt/conversation} 이 백엔드를 거쳐 WS {@code llm.conversation.appended}
 * 로 도착하면 그대로 표시한다. 사용자 입력 20개 + 어시스턴트 응답 20개까지만
 * 브라우저 localStorage 에 robotId 별로 보존한다. 서버 DB 에는 저장하지 않는다.
 *
 * <p>아키텍처 — 진실원천은 <b>로봇</b>이다. 사용자 발화(STT)·LLM 응답을 모두
 * 로봇이 발행하므로 본 컴포넌트는 <b>수신·표시 전용(passive viewer)</b> 이다.
 * 브라우저에서 직접 STT 하거나 입력을 보내지 않는다.
 *
 * <p>스티커·팝업 모두 드래그로 이동 가능. 스티커 위치는 localStorage 에 영속,
 * 팝업 위치는 매번 스티커 위치 기준으로 "세로 중앙 방향"으로 다시 계산된다(드래그하면 그 세션 동안만 유지).
 */

const STORAGE_PREFIX = 'omni-kit.llm-chat-history';
const POSITION_KEY = 'omni-kit.llm-chat-pos';
const MAX_USER_MESSAGES = 20;
const MAX_ASSISTANT_MESSAGES = 20;
const DRAG_THRESHOLD_PX = 5;
const VIEWPORT_MARGIN = 8;
const STICKER_W = 56;
const STICKER_H = 56;
const POPUP_W = 360;
const POPUP_H = 480;

/** robotId 별 분리 — 로봇마다 독립 대화 이력. */
function storageKey(robotId: string): string {
  return `${STORAGE_PREFIX}:${robotId}`;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  /** 로봇 evt/conversation 의 turnId — user 1 + assistant N 묶음 키. 구버전/미수신 시 null. */
  turnId: number | null;
  timestamp: string;
}

function newId(): string {
  return crypto.randomUUID?.() ?? `msg-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function loadHistory(robotId: string): ChatMessage[] {
  try {
    const raw = window.localStorage.getItem(storageKey(robotId));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as ChatMessage[];
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((m): m is ChatMessage => (
      !!m && typeof m.id === 'string'
      && (m.role === 'user' || m.role === 'assistant')
      && typeof m.content === 'string'
    )).map((m) => ({ ...m, turnId: typeof m.turnId === 'number' ? m.turnId : null }));
  } catch {
    return [];
  }
}

function saveHistory(robotId: string, history: ChatMessage[]) {
  try {
    window.localStorage.setItem(storageKey(robotId), JSON.stringify(history));
  } catch { /* quota / SSR */ }
}

interface RootPosition { x: number; y: number; }

function loadPosition(): RootPosition | null {
  try {
    const raw = window.localStorage.getItem(POSITION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as RootPosition;
    if (typeof parsed?.x !== 'number' || typeof parsed?.y !== 'number') return null;
    return parsed;
  } catch {
    return null;
  }
}

function savePosition(pos: RootPosition | null) {
  try {
    if (pos === null) window.localStorage.removeItem(POSITION_KEY);
    else window.localStorage.setItem(POSITION_KEY, JSON.stringify(pos));
  } catch { /* quota / SSR */ }
}

/** 위치를 화면 안으로 제한 — 드래그·리사이즈·열기 시 부분 가림 방지. */
function clampToViewport(pos: RootPosition, size: { w: number; h: number }): RootPosition {
  const maxX = Math.max(VIEWPORT_MARGIN, window.innerWidth - size.w - VIEWPORT_MARGIN);
  const maxY = Math.max(VIEWPORT_MARGIN, window.innerHeight - size.h - VIEWPORT_MARGIN);
  return {
    x: Math.min(Math.max(VIEWPORT_MARGIN, pos.x), maxX),
    y: Math.min(Math.max(VIEWPORT_MARGIN, pos.y), maxY),
  };
}

/**
 * 팝업의 시작 위치 — 스티커 기준으로 "세로 중앙 방향" 으로 펼침.
 *   - 스티커가 화면 상반부에 있으면 팝업은 아래로 자란다 (top = 스티커.top).
 *   - 스티커가 화면 하반부에 있으면 팝업은 위로 자란다 (bottom = 스티커.bottom).
 *
 * 가로는 스티커.left 와 같게 두되, 화면 밖으로 나가면 clampToViewport 가 잡아당긴다.
 */
function computePopupTarget(stickerRect: { left: number; top: number; right: number; bottom: number }): RootPosition {
  const viewportH = window.innerHeight;
  const stickerCenterY = stickerRect.top + (stickerRect.bottom - stickerRect.top) / 2;
  const x = stickerRect.left;
  const y = stickerCenterY < viewportH / 2
    ? stickerRect.top
    : stickerRect.bottom - POPUP_H;
  return clampToViewport({ x, y }, { w: POPUP_W, h: POPUP_H });
}

/** 사용자/어시스턴트 각각 최근 N 개만 유지하되, 순서는 보존. */
function applyCap(history: ChatMessage[]): ChatMessage[] {
  const userIds = new Set(
    history.filter((m) => m.role === 'user').slice(-MAX_USER_MESSAGES).map((m) => m.id),
  );
  const assistantIds = new Set(
    history.filter((m) => m.role === 'assistant').slice(-MAX_ASSISTANT_MESSAGES).map((m) => m.id),
  );
  return history.filter((m) => userIds.has(m.id) || assistantIds.has(m.id));
}

type DragSubject = 'sticker' | 'popup';

export interface LlmChatStickerProps {
  /** 현재 조정 중인 로봇 ID — WS 구독 경로 + localStorage 분리 키. */
  robotId: string;
  /** WS 핸드셰이크용 JWT. 없으면(로컬 시드/미인증) 연결하지 않고 이력만 표시. */
  accessToken: string | null;
}

export function LlmChatSticker({ robotId, accessToken }: LlmChatStickerProps) {
  const [open, setOpen] = useState(false);
  const [history, setHistory] = useState<ChatMessage[]>([]);
  const [stickerPosition, setStickerPosition] = useState<RootPosition | null>(() => loadPosition());
  // 팝업 위치 — 열 때마다 스티커 기준으로 재계산. 드래그하면 그 세션 동안 유지.
  const [popupPosition, setPopupPosition] = useState<RootPosition | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  // 드래그 추적 — sticker / popup 둘 다 한 번에 하나씩만.
  const dragRef = useRef<{
    subject: DragSubject;
    active: boolean;
    moved: boolean;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
  } | null>(null);
  // pointerUp 직후 click 이 따라오므로, 드래그였다면 click 무시 플래그.
  const justDraggedRef = useRef(false);

  // robotId 변경 시 해당 로봇 이력 로드 (로봇 전환 = 대화 컨텍스트 전환).
  useEffect(() => {
    setHistory(loadHistory(robotId));
  }, [robotId]);

  // 다른 탭에서 현재 로봇의 localStorage 가 갱신되면 동기화.
  useEffect(() => {
    function onStorage(event: StorageEvent) {
      if (event.key !== storageKey(robotId)) return;
      setHistory(loadHistory(robotId));
    }
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [robotId]);

  // history 변경 시 저장 + 캡 적용 (한 곳에서 일관 처리, robotId 별 키).
  const append = useCallback((next: ChatMessage) => {
    setHistory((current) => {
      const updated = applyCap([...current, next]);
      saveHistory(robotId, updated);
      return updated;
    });
  }, [robotId]);

  // ── WS 수신 — 로봇 evt/conversation 패스스루 (llm.conversation.appended) ──
  // 상태 WS(/ws/robots/{id}/status) 와 동일 패턴. accessToken/robotId 없으면 미연결.
  useEffect(() => {
    if (!accessToken || !robotId) return undefined;
    const ws = createRobotWs(`/ws/robots/${robotId}/conversation`, accessToken, (eventType, data) => {
      if (eventType !== 'llm.conversation.appended') return;
      const d = data as { role?: string; content?: string; turnId?: number; timestamp?: string };
      if ((d.role !== 'user' && d.role !== 'assistant') || typeof d.content !== 'string') return;
      append({
        id: newId(),
        role: d.role,
        content: d.content,
        turnId: typeof d.turnId === 'number' ? d.turnId : null,
        timestamp: d.timestamp ?? new Date().toISOString(),
      });
    });
    return () => { ws.close(); };
  }, [accessToken, robotId, append]);

  // 채팅창 열림 / 새 메시지 추가 시 가장 아래로 스크롤.
  useEffect(() => {
    if (!open) return;
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [open, history.length]);

  // 윈도우 리사이즈 시 두 위치 모두 화면 안으로 재클램프.
  useEffect(() => {
    function onResize() {
      setStickerPosition((current) => {
        if (!current) return current;
        const next = clampToViewport(current, { w: STICKER_W, h: STICKER_H });
        if (next.x === current.x && next.y === current.y) return current;
        savePosition(next);
        return next;
      });
      setPopupPosition((current) => {
        if (!current) return current;
        const next = clampToViewport(current, { w: POPUP_W, h: POPUP_H });
        return next.x === current.x && next.y === current.y ? current : next;
      });
    }
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  // ── 드래그 핸들러 (Pointer Events — 마우스/터치 통합) ───────────────────────
  function startDrag(event: ReactPointerEvent<HTMLElement>, subject: DragSubject) {
    if (event.button !== 0 && event.pointerType === 'mouse') return; // 왼쪽 클릭만
    const root = rootRef.current;
    if (!root) return;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    const rect = root.getBoundingClientRect();
    dragRef.current = {
      subject,
      active: true,
      moved: false,
      startX: event.clientX,
      startY: event.clientY,
      originX: rect.left,
      originY: rect.top,
    };
  }

  function handleStickerPointerDown(event: ReactPointerEvent<HTMLButtonElement>) {
    startDrag(event, 'sticker');
  }

  function handlePopupHeaderPointerDown(event: ReactPointerEvent<HTMLElement>) {
    // 헤더 내 버튼 (비우기/닫기) 클릭은 드래그 안 함.
    if ((event.target as HTMLElement).closest('button')) return;
    startDrag(event, 'popup');
  }

  function handlePointerMove(event: ReactPointerEvent<HTMLElement>) {
    const drag = dragRef.current;
    if (!drag || !drag.active) return;
    const dx = event.clientX - drag.startX;
    const dy = event.clientY - drag.startY;
    if (!drag.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD_PX) return;
    drag.moved = true;
    const size = drag.subject === 'sticker'
      ? { w: STICKER_W, h: STICKER_H }
      : { w: POPUP_W, h: POPUP_H };
    const next = clampToViewport({ x: drag.originX + dx, y: drag.originY + dy }, size);
    if (drag.subject === 'sticker') setStickerPosition(next);
    else setPopupPosition(next);
  }

  function handlePointerUp(event: ReactPointerEvent<HTMLElement>) {
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag) return;
    if (drag.moved) {
      justDraggedRef.current = true;
      const root = rootRef.current;
      if (root) {
        const rect = root.getBoundingClientRect();
        const final = { x: rect.left, y: rect.top };
        if (drag.subject === 'sticker') {
          setStickerPosition(final);
          savePosition(final);
        } else {
          // 팝업을 드래그하면 스티커 위치도 같이 옮긴다 — 닫을 때 자연스럽게 그 자리에 남도록.
          // 스티커(56x56) 가 팝업(360x480) 보다 훨씬 작아 동일 좌표면 팝업 영역 안에 들어감.
          // 다만 화면 우/하단 가장자리에 너무 붙으면 잘릴 수 있으니 스티커 사이즈로 재클램프.
          const stickerSafe = clampToViewport(final, { w: STICKER_W, h: STICKER_H });
          setPopupPosition(final);
          setStickerPosition(stickerSafe);
          savePosition(stickerSafe);
        }
      }
    }
  }

  // ── 열기 / 닫기 ──────────────────────────────────────────────────────────
  function openPopup() {
    // 스티커 기준 "세로 중앙 방향" 으로 팝업 시작 위치 계산.
    const root = rootRef.current;
    if (root) {
      const rect = root.getBoundingClientRect();
      const target = computePopupTarget({
        left: rect.left,
        top: rect.top,
        right: rect.right,
        bottom: rect.bottom,
      });
      setPopupPosition(target);
    }
    setOpen(true);
  }

  function closePopup() {
    setOpen(false);
    // 팝업 위치는 그대로 둬도 무방하지만 다음 open 시 어차피 재계산되므로 정리.
    setPopupPosition(null);
  }

  function handleStickerClick() {
    if (justDraggedRef.current) {
      justDraggedRef.current = false;
      return;
    }
    openPopup();
  }

  function clearAll() {
    setHistory([]);
    saveHistory(robotId, []);
  }

  const userCount = useMemo(() => history.filter((m) => m.role === 'user').length, [history]);
  const assistantCount = useMemo(() => history.filter((m) => m.role === 'assistant').length, [history]);

  // 루트 컨테이너 위치 — 열려 있으면 popupPosition, 아니면 stickerPosition.
  // 둘 다 null 이면 CSS 기본(우하단).
  const activePosition = open ? popupPosition : stickerPosition;
  const rootStyle: CSSProperties | undefined = activePosition
    ? { left: activePosition.x, top: activePosition.y, right: 'auto', bottom: 'auto' }
    : undefined;

  return (
    <div className="llm-chat-root" ref={rootRef} style={rootStyle}>
      {!open && (
        <button
          type="button"
          className="llm-chat-sticker"
          onClick={handleStickerClick}
          onPointerDown={handleStickerPointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
          aria-label="LLM 대화 열기 (드래그로 이동)"
          title="클릭: 열기 · 드래그: 위치 이동"
        >
          <MessageCircle size={22} aria-hidden="true" />
          {(userCount + assistantCount) > 0 && (
            <span className="llm-chat-badge">{userCount + assistantCount}</span>
          )}
        </button>
      )}

      {open && (
        <section className="llm-chat-popup" role="dialog" aria-modal="false" aria-label="LLM 대화">
          {/* 헤더 = 팝업 드래그 핸들. 내부 버튼 클릭은 startDrag 가 무시. */}
          <header
            className="llm-chat-head"
            onPointerDown={handlePopupHeaderPointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            title="드래그하여 이동"
          >
            <div>
              <strong>LLM 대화</strong>
              <small>최근 {userCount}/{MAX_USER_MESSAGES} 질문 · {assistantCount}/{MAX_ASSISTANT_MESSAGES} 응답</small>
            </div>
            <div className="llm-chat-head-actions">
              <button
                type="button"
                className="llm-chat-clear-btn"
                onClick={clearAll}
                disabled={!history.length}
                title="대화 비우기 (로컬만)"
              >
                비우기
              </button>
              <button
                type="button"
                className="llm-chat-close-btn"
                onClick={closePopup}
                aria-label="닫기"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>
          </header>

          <div className="llm-chat-list" ref={listRef}>
            {history.length === 0 && (
              <p className="llm-chat-empty">대화내용이 없습니다</p>
            )}
            {history.map((message, index) => {
              // turnId 가 바뀌는 경계에 구분선 — user 1 + assistant N 묶음 시각화.
              const prev = history[index - 1];
              const isNewTurn = index > 0
                && message.turnId != null
                && prev?.turnId != null
                && message.turnId !== prev.turnId;
              return (
                <div key={message.id}>
                  {isNewTurn && <hr className="llm-chat-turn-sep" aria-hidden="true" />}
                  <article className={`llm-chat-msg role-${message.role}`}>
                    <div className="llm-chat-msg-body">{message.content}</div>
                    <small className="llm-chat-msg-time">{formatTime(message.timestamp)}</small>
                  </article>
                </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}
