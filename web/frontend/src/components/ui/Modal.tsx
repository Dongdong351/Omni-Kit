import { useEffect, type ReactNode } from 'react';

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  eyebrow?: string;
  children: ReactNode;
  footer?: ReactNode;
  /** 백드롭/Esc 닫기 차단 (확인 입력 강제 시) */
  dismissible?: boolean;
}

/**
 * 중앙 모달 — 사용자 작업이 필요한 팝업.
 * 로봇 이상 상태 알림 + 사용자 입력값 요구(예: waypoint 이름) 등에 사용.
 * 토스트와 달리 사용자가 명시적으로 닫아야 하며 백드롭이 화면을 가린다.
 */
export function Modal({ open, onClose, title, eyebrow, children, footer, dismissible = true }: ModalProps) {
  useEffect(() => {
    if (!open || !dismissible) return;
    function handler(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [open, dismissible, onClose]);

  if (!open) return null;

  return (
    <div className="app-modal-backdrop" onClick={dismissible ? onClose : undefined}>
      <article
        className="app-modal"
        role="dialog"
        aria-modal="true"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="app-modal-head">
          <div>
            {eyebrow && <span className="eyebrow">{eyebrow}</span>}
            <h3>{title}</h3>
          </div>
          {dismissible && (
            <button className="step-command-close" type="button" aria-label="닫기" onClick={onClose}>×</button>
          )}
        </div>
        <div className="app-modal-body">{children}</div>
        {footer && <div className="button-row app-modal-actions">{footer}</div>}
      </article>
    </div>
  );
}
