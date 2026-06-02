import type { InputHTMLAttributes, TextareaHTMLAttributes } from 'react';

type BaseProps = {
  label: string;
  hint?: string;
  multiline?: boolean;
};

export function FormField({
  label,
  hint,
  multiline,
  ...props
}: BaseProps & (InputHTMLAttributes<HTMLInputElement> | TextareaHTMLAttributes<HTMLTextAreaElement>)) {
  return (
    <label className="form-field">
      {label}
      {multiline ? (
        <textarea {...(props as TextareaHTMLAttributes<HTMLTextAreaElement>)} />
      ) : (
        <input {...(props as InputHTMLAttributes<HTMLInputElement>)} />
      )}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}
