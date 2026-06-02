import type { ButtonHTMLAttributes, ReactNode } from 'react';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'ghost' | 'link' | 'danger';
  children: ReactNode;
}

export function Button({ variant = 'primary', children, className = '', ...props }: ButtonProps) {
  const base = variant === 'link' ? 'link-btn' : variant === 'ghost' ? 'ghost-btn' : variant === 'danger' ? 'primary-btn danger' : 'primary-btn';
  return (
    <button className={`${base} ${className}`.trim()} type={props.type ?? 'button'} {...props}>
      {children}
    </button>
  );
}
