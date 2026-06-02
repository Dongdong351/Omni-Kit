import { Fragment, useCallback, useEffect, useRef, type PointerEvent } from 'react';

export interface AxisJogItem {
  key: string;
  label: string;
  value: string | number;
  delta: number;
  unit: string;
}

interface AxisJogStackProps {
  id?: string;
  axes: AxisJogItem[];
  /** multiplier: 누름 즉시 1, 누른 시간이 길수록 1→3→10→30→100로 증가 */
  onJog: (axis: AxisJogItem, direction: -1 | 1, multiplier?: number) => void;
  /** 점검 모드 비활성 등의 이유로 조작을 막을 때 true */
  disabled?: boolean;
  /** disabled 사유 — title/aria-label에 노출 */
  disabledReason?: string;
}

const HOLD_INITIAL_DELAY_MS = 350;
const HOLD_REPEAT_INTERVAL_MS = 80;

// 가속 제거 — 누르고 있는 동안 80ms 간격으로 항상 동일한 고정폭(multiplier=1)만 증감.
// (정책: jog 는 "일정 수치로 계속 증감". hold-repeat 자체는 연속성 위해 유지)

function useHoldRepeat(callback: () => void) {
  const callbackRef = useRef(callback);
  const timeoutRef = useRef<number | null>(null);
  const intervalRef = useRef<number | null>(null);

  useEffect(() => {
    callbackRef.current = callback;
  }, [callback]);

  const stop = useCallback(() => {
    if (timeoutRef.current !== null) {
      window.clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
    if (intervalRef.current !== null) {
      window.clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
  }, []);

  const start = useCallback(() => {
    stop();
    callbackRef.current();
    timeoutRef.current = window.setTimeout(() => {
      intervalRef.current = window.setInterval(() => {
        callbackRef.current();
      }, HOLD_REPEAT_INTERVAL_MS);
    }, HOLD_INITIAL_DELAY_MS);
  }, [stop]);

  useEffect(() => stop, [stop]);

  return { start, stop };
}

interface AxisJogButtonProps {
  axis: AxisJogItem;
  direction: -1 | 1;
  onJog: (axis: AxisJogItem, direction: -1 | 1, multiplier?: number) => void;
  ariaLabel: string;
  symbol: string;
  disabled?: boolean;
  title?: string;
}

function AxisJogButton({ axis, direction, onJog, ariaLabel, symbol, disabled, title }: AxisJogButtonProps) {
  const { start, stop } = useHoldRepeat(() => {
    onJog(axis, direction, 1);
  });

  function handlePointerDown(event: PointerEvent<HTMLButtonElement>) {
    if (disabled) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture?.(event.pointerId);
    start();
  }

  function handlePointerEnd(event: PointerEvent<HTMLButtonElement>) {
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    stop();
  }

  return (
    <button
      className="axis-btn"
      type="button"
      data-axis-jog={`${axis.label}${direction > 0 ? '+' : '-'}`}
      aria-label={ariaLabel}
      disabled={disabled}
      title={title}
      onPointerDown={handlePointerDown}
      onPointerUp={handlePointerEnd}
      onPointerLeave={handlePointerEnd}
      onPointerCancel={handlePointerEnd}
      onBlur={stop}
    >
      {symbol}
    </button>
  );
}

export function AxisJogStack({ id, axes, onJog, disabled, disabledReason }: AxisJogStackProps) {
  return (
    <div className={`axis-control-stack${disabled ? ' is-disabled' : ''}`} id={id} aria-disabled={disabled || undefined}>
      {axes.map((axis, index) => (
        <Fragment key={axis.key}>
          <div className="axis-row">
            <AxisJogButton
              axis={axis}
              direction={-1}
              onJog={onJog}
              ariaLabel={`${axis.label} -${axis.delta}${axis.unit} (누르고 있으면 가속)`}
              symbol="−"
              disabled={disabled}
              title={disabled ? disabledReason : undefined}
            />
            <div className="axis-circle">
              <div className="axis-circle-value">{axis.value}</div>
              <div className="axis-circle-label">{axis.label}</div>
            </div>
            <AxisJogButton
              axis={axis}
              direction={1}
              onJog={onJog}
              ariaLabel={`${axis.label} +${axis.delta}${axis.unit} (누르고 있으면 가속)`}
              symbol="+"
              disabled={disabled}
              title={disabled ? disabledReason : undefined}
            />
          </div>
          {index === 2 && <div className="axis-divider" aria-hidden="true" />}
        </Fragment>
      ))}
    </div>
  );
}
