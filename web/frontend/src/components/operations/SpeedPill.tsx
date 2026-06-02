import { useState, type ChangeEvent } from 'react';

interface SpeedPillProps {
  value: number;
  onChange: (value: number) => void;
  label?: string;
  idPrefix?: string;
}

export function SpeedPill({ value, onChange, label = 'Speed', idPrefix }: SpeedPillProps) {
  const [editing, setEditing] = useState(false);

  function clamp(next: number) {
    return Math.max(1, Math.min(100, Math.round(next || 1)));
  }

  function setSpeed(next: number) {
    onChange(clamp(next));
  }

  return (
    <span className="status-speed-pill top-speed-pill" role="group" aria-label="속도 조절">
      <button id={idPrefix ? `${idPrefix}SpeedDown` : undefined} className="status-speed-btn" type="button" aria-label="속도 -5%" onClick={() => setSpeed(value - 5)}>−</button>
      <button id={idPrefix ? `${idPrefix}SpeedDisplay` : undefined} className="status-speed-meta" type="button" title="클릭하여 직접 입력" hidden={editing} onClick={() => setEditing(true)}>
        <small>{label}</small>
        <strong>{value} %</strong>
      </button>
      <input
        id={idPrefix ? `${idPrefix}SpeedInput` : undefined}
        className="status-speed-input"
        type="number"
        min={1}
        max={100}
        value={value}
        hidden={!editing}
        autoFocus={editing}
        onBlur={() => setEditing(false)}
        onChange={(event: ChangeEvent<HTMLInputElement>) => setSpeed(Number(event.target.value))}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === 'Escape') setEditing(false);
        }}
      />
      <button id={idPrefix ? `${idPrefix}SpeedUp` : undefined} className="status-speed-btn" type="button" aria-label="속도 +5%" onClick={() => setSpeed(value + 5)}>+</button>
    </span>
  );
}
