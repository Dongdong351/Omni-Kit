import { useState, type ChangeEvent } from 'react';
import type { ReactNode } from 'react';
import { Button } from './Button';
import { FormField } from './FormField';

export interface ActionDialogProps {
  open: boolean;
  title: string;
  description?: ReactNode;
  confirmLabel?: string;
  confirmText?: string;
  reasonLabel?: string;
  pending?: boolean;
  danger?: boolean;
  onCancel: () => void;
  onConfirm: (values: { confirmText?: string; reason?: string }) => Promise<void> | void;
}

export function ActionDialog({
  open,
  title,
  description,
  confirmLabel = '확인',
  confirmText,
  reasonLabel,
  pending,
  danger,
  onCancel,
  onConfirm,
}: ActionDialogProps) {
  const [typed, setTyped] = useState('');
  const [reason, setReason] = useState('');
  const disabled = pending || Boolean(confirmText && typed !== confirmText);
  if (!open) {
    return null;
  }
  return (
    <div className="dialog-backdrop" role="presentation">
      <section className="dialog" role="dialog" aria-modal="true" aria-label={title}>
        <div>
          <p className="eyebrow">확인</p>
          <h2>{title}</h2>
        </div>
        {description && <div className="panel-note">{description}</div>}
        {confirmText && (
          <FormField label={`확인 문구: ${confirmText}`} value={typed} onChange={(event: ChangeEvent<HTMLInputElement>) => setTyped(event.target.value)} />
        )}
        {reasonLabel && (
          <FormField label={reasonLabel} value={reason} onChange={(event: ChangeEvent<HTMLTextAreaElement>) => setReason(event.target.value)} multiline rows={3} />
        )}
        <div className="button-row">
          <Button variant="ghost" onClick={onCancel} disabled={pending}>취소</Button>
          <Button variant={danger ? 'danger' : 'primary'} disabled={disabled} onClick={() => onConfirm({ confirmText: typed, reason })}>
            {pending ? '처리 중' : confirmLabel}
          </Button>
        </div>
      </section>
    </div>
  );
}
