import type { ReactNode } from 'react';

export function StatusPill({ children, variant }: { children: ReactNode; variant?: 'success' | 'danger' | 'warn' | 'info' }) {
  return <span className={`status-pill ${variant ?? ''}`.trim()}>{children}</span>;
}
