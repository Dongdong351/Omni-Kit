import type { JobStep } from '../../lib/api/domain';

export interface StepCommand {
  type: JobStep['stepType'];
  command: string;
  label: string;
  icon: string;
  description: string;
}

interface StepCommandPaletteProps {
  open: boolean;
  commands: StepCommand[];
  onSelect: (command: StepCommand) => void;
  onClose: () => void;
}

export function StepCommandPalette({ open, commands, onSelect, onClose }: StepCommandPaletteProps) {
  return (
    <div className="step-command-modal" id="stepCommandPalette" hidden={!open}>
      <div className="step-command-dialog" role="dialog" aria-modal="true" aria-labelledby="stepCommandTitle">
        <div className="step-command-head">
          <div>
            <span className="eyebrow">Commands</span>
            <h3 id="stepCommandTitle">추가할 단계 선택</h3>
          </div>
          <button className="step-command-close" type="button" aria-label="단계 선택 닫기" onClick={onClose}>×</button>
        </div>
        <div className="step-command-grid" id="stepCommandGrid">
          {commands.map((command) => (
            <button className="step-command-card" type="button" key={command.label} onClick={() => onSelect(command)}>
              <span className="step-command-icon">{command.icon}</span>
              <strong>{command.label}</strong>
              <small>{command.description}</small>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
