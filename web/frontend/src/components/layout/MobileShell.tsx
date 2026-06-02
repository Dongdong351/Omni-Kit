import { Outlet } from 'react-router';

export function MobileShell() {
  return (
    <main className="mobile-shell">
      <Outlet />
    </main>
  );
}
