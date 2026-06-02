import type { ChangeEvent } from 'react';
import { Button } from '../ui/Button';
import type { JobStep } from '../../lib/api/domain';

const coordKeys = ['x', 'y', 'z', 'rx', 'ry', 'rz'] as const;

interface StepCoordEditorProps {
  step?: JobStep;
  onChange: (step: JobStep) => void;
}

export function StepCoordEditor({ step, onChange }: StepCoordEditorProps) {
  if (!step) {
    return <p className="panel-note">오른쪽 단계 목록에서 편집할 단계를 선택하세요.</p>;
  }
  const currentStep = step;

  function setParam(key: string, value: string | number) {
    onChange({ ...currentStep, paramsJson: { ...currentStep.paramsJson, [key]: value } });
  }

  return (
    <div className="stack">
      <span className="eyebrow">선택 단계 좌표</span>
      <h2 id="selectedStepTitle">{currentStep.name}</h2>
      <div className="coord-grid">
        {coordKeys.map((key) => (
          <label key={key}>{key.toUpperCase()}
            <input
              type="number"
              step="0.1"
              data-coord={key}
              value={String(currentStep.paramsJson[key] ?? 0)}
              onChange={(event: ChangeEvent<HTMLInputElement>) => setParam(key, Number(event.target.value))}
            />
          </label>
        ))}
      </div>
      <p className="panel-note">TCP 좌표 입력 → 서버가 IK로 6축 각도를 계산해 둘 다 NOT NULL로 저장.</p>
      <label className="form-field">그리퍼 동작
        <select data-coord="gripAction" value={String(currentStep.paramsJson.gripAction ?? 'NONE')} onChange={(event) => setParam('gripAction', event.target.value)}>
          <option>NONE</option>
          <option>OPEN</option>
          <option>CLOSE</option>
          <option>HOLD</option>
        </select>
      </label>
      <Button id="saveStepBtn" className="small step-save-btn">선택 단계 저장</Button>
    </div>
  );
}
