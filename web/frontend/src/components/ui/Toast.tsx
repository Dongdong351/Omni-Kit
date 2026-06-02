import { useEffect } from 'react';

export type ToastKind = 'ok' | 'err' | 'info' | 'warn';

interface ToastProps {
  open: boolean;
  kind?: ToastKind;
  message: string;
  /** 자동 dismiss 시간(ms). 0 또는 미설정 시 수동 닫기까지 유지. */
  autoDismissMs?: number;
  onDismiss?: () => void;
}

const KIND_ICON: Record<ToastKind, string> = {
  ok: '✅',
  err: '⚠',
  info: 'ℹ',
  warn: '⚠',
};

/**
 * 우측 하단 토스트 — 중요도 낮은 알림.
 * 사용자 액션 불필요, 자동 dismiss 가 기본. 동시에 여러 개가 떠도 한 곳에 stack 되도록 fixed 위치 사용.
 */
export function Toast({ open, kind = 'info', message, autoDismissMs = 2400, onDismiss }: ToastProps) {
  useEffect(() => {
    if (!open || !autoDismissMs || !onDismiss) return;
    const timer = window.setTimeout(onDismiss, autoDismissMs);
    return () => window.clearTimeout(timer);
  }, [open, autoDismissMs, onDismiss]);

  if (!open) return null;
  return (
    <div className={`app-toast app-toast--${kind}`} role="status">
      <span className="app-toast-icon" aria-hidden="true">{KIND_ICON[kind]}</span>
      <span className="app-toast-message">{message}</span>
      {onDismiss && (
        <button className="app-toast-close" type="button" aria-label="닫기" onClick={onDismiss}>×</button>
      )}
    </div>
  );
}
