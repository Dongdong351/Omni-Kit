import { useMemo, useState, type ChangeEvent } from 'react';
import { MapPin, Plus, Trash2 } from 'lucide-react';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import { Toast } from '../ui/Toast';
import type { JobRecipe } from '../../lib/api/domain';

export interface QuickActionPreset {
  id: string;
  label: string;
  command: string;
  description: string;
  source?: 'BUILTIN' | 'POSITION' | 'RECIPE';
  recipeId?: string;
}

interface QuickActionGridProps {
  presets: QuickActionPreset[];
  onChange: (presets: QuickActionPreset[]) => void;
  onRun: (preset: QuickActionPreset) => void;
  /** TCP 좌표 — 위치저장 시 백엔드에 보낼 스냅샷 */
  tcpPose?: Record<string, number>;
  /** 현재 TCP pose 와 사용자가 입력한 이름으로 waypoint 저장 콜백. name 미입력 시 호출자가 fallback 처리. */
  onSaveWaypoint?: (pose: Record<string, number>, name: string) => void | Promise<void>;
  /** 레시피 추가 팝업에서 선택할 레시피 목록 */
  recipes?: JobRecipe[];
  /** 레시피를 프리셋에 추가했을 때 backend에 smart_skill=true 로 flag */
  onMarkSmartSkill?: (recipeId: string) => void | Promise<void>;
  /** 점검 모드 비활성 등의 이유로 카드 실행을 막을 때 true */
  disabled?: boolean;
}

export function QuickActionGrid({
  presets,
  onChange,
  onRun,
  tcpPose,
  onSaveWaypoint,
  recipes = [],
  onMarkSmartSkill,
  disabled = false,
}: QuickActionGridProps) {
  const [editing, setEditing] = useState(false);
  const [recipePickerOpen, setRecipePickerOpen] = useState(false);
  const [savingWaypoint, setSavingWaypoint] = useState(false);
  const [waypointToast, setWaypointToast] = useState<{ kind: 'ok' | 'err'; message: string } | null>(null);
  const [waypointNameDialog, setWaypointNameDialog] = useState<{ suggested: string } | null>(null);

  function update(id: string, patch: Partial<QuickActionPreset>) {
    onChange(presets.map((preset) => (preset.id === id ? { ...preset, ...patch } : preset)));
  }

  function remove(id: string) {
    onChange(presets.filter((preset) => preset.id !== id));
  }

  function handleSaveWaypoint() {
    // 브라우저 native prompt 대신 페이지 스타일 다이얼로그를 띄운다.
    setWaypointNameDialog({ suggested: `위치 ${new Date().toLocaleTimeString('ko-KR')}` });
  }

  async function confirmSaveWaypoint(name: string) {
    setWaypointNameDialog(null);
    if (!tcpPose) {
      setWaypointToast({ kind: 'err', message: '실시간 TCP 위치를 아직 수신하지 못했습니다.' });
      return;
    }
    const snapshot = tcpPose;
    setSavingWaypoint(true);
    setWaypointToast(null);
    try {
      await onSaveWaypoint?.(snapshot, name);
      const summary = ['x', 'y', 'z'].map((key) => `${key.toUpperCase()}:${Number(snapshot[key] ?? 0).toFixed(1)}`).join(' / ');
      // 자동 dismiss 는 Toast 컴포넌트가 처리.
      setWaypointToast({ kind: 'ok', message: `${name} 저장: ${summary}` });
    } catch (error) {
      setWaypointToast({ kind: 'err', message: error instanceof Error ? error.message : '위치 저장 실패' });
    } finally {
      setSavingWaypoint(false);
    }
  }

  function addRecipe(recipe: JobRecipe) {
    onChange([
      ...presets,
      {
        id: `recipe-${recipe.recipeId}-${Date.now()}`,
        label: recipe.name,
        command: `RUN_RECIPE:${recipe.recipeId}`,
        description: recipe.description?.trim() || '레시피 빠른 실행',
        source: 'RECIPE',
        recipeId: recipe.recipeId,
      },
    ]);
    void onMarkSmartSkill?.(recipe.recipeId);
    setRecipePickerOpen(false);
  }

  return (
    <div className="stack quick-action-stack">
      <div className="preset-section-head">
        <div className="preset-section-actions">
          <button
            type="button"
            className="ghost-btn small quick-action-save-waypoint"
            onClick={handleSaveWaypoint}
            disabled={savingWaypoint || !onSaveWaypoint || !tcpPose}
            title={tcpPose ? '현재 TCP 좌표를 DB waypoint로 저장' : '실시간 TCP 위치 수신 후 저장 가능'}
          >
            <MapPin size={14} aria-hidden="true" />
            {savingWaypoint ? '저장 중…' : '현재 위치 저장'}
          </button>
          <Button
            id="quickActionEditToggleBtn"
            variant="ghost"
            className="small"
            onClick={() => setEditing(!editing)}
          >
            {editing ? '✓ 편집 완료' : '✎ 프리셋 변경'}
          </Button>
        </div>
      </div>
      <Toast
        open={!!waypointToast}
        kind={waypointToast?.kind ?? 'info'}
        message={waypointToast?.message ?? ''}
        onDismiss={() => setWaypointToast(null)}
      />
      <div className="quick-action-grid" id="quickActionGrid">
        {presets.map((preset) => {
          const sourceClass = preset.source ? ` is-${preset.source.toLowerCase()}` : '';
          if (editing) {
            return (
              <article className={`quick-action-card${sourceClass}`} key={preset.id}>
                <input
                  className="quick-action-input"
                  value={preset.label}
                  placeholder="제목"
                  onChange={(event: ChangeEvent<HTMLInputElement>) => update(preset.id, { label: event.target.value })}
                />
                <input
                  className="quick-action-input"
                  value={preset.description}
                  placeholder="내용"
                  onChange={(event: ChangeEvent<HTMLInputElement>) => update(preset.id, { description: event.target.value })}
                />
                <input
                  className="quick-action-input quick-action-input--meta"
                  value={preset.command}
                  placeholder="command"
                  onChange={(event: ChangeEvent<HTMLInputElement>) => update(preset.id, { command: event.target.value })}
                />
                <button
                  className="quick-action-delete"
                  type="button"
                  aria-label={`${preset.label} 프리셋 삭제`}
                  title="프리셋 삭제"
                  onClick={() => remove(preset.id)}
                >
                  <Trash2 size={12} aria-hidden="true" />
                </button>
              </article>
            );
          }
          return (
            <button
              key={preset.id}
              type="button"
              className={`quick-action-card quick-action-card--run${sourceClass}`}
              disabled={disabled}
              onClick={() => onRun(preset)}
              aria-label={`${preset.label} — ${preset.description}`}
              title={disabled ? '점검 모드 진입 후 실행 가능' : `${preset.label} 실행 (${preset.command})`}
            >
              <strong>{preset.label}</strong>
              <small>{preset.description}</small>
            </button>
          );
        })}
        {editing && (
          <button
            className="quick-action-add quick-action-add--recipe"
            type="button"
            onClick={() => setRecipePickerOpen(true)}
            title="레시피를 빠른 실행 프리셋으로 추가"
          >
            <Plus size={14} aria-hidden="true" />
            <span>레시피 추가</span>
          </button>
        )}
      </div>
      {recipePickerOpen && (
        <RecipePickerDialog
          recipes={recipes}
          existingRecipeIds={presets.filter((p) => p.recipeId).map((p) => p.recipeId!)}
          onClose={() => setRecipePickerOpen(false)}
          onSelect={addRecipe}
        />
      )}
      <WaypointNameModal
        open={!!waypointNameDialog}
        initialName={waypointNameDialog?.suggested ?? ''}
        onCancel={() => setWaypointNameDialog(null)}
        onConfirm={(name) => { void confirmSaveWaypoint(name); }}
      />
    </div>
  );
}

function WaypointNameModal({ open, initialName, onCancel, onConfirm }: { open: boolean; initialName: string; onCancel: () => void; onConfirm: (name: string) => void }) {
  const [name, setName] = useState(initialName);
  // open 이 변할 때마다 input 을 suggested 로 재설정 (이전 입력 잔존 방지).
  useMemo(() => {
    if (open) setName(initialName);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const trimmed = name.trim();
  function submit() {
    if (!trimmed) return;
    onConfirm(trimmed);
  }
  return (
    <Modal
      open={open}
      onClose={onCancel}
      eyebrow="웨이포인트 저장"
      title="이름 지정"
      footer={(
        <>
          <button className="ghost-btn small" type="button" onClick={onCancel}>취소</button>
          <button className="primary-btn small" type="button" disabled={!trimmed} onClick={submit}>저장</button>
        </>
      )}
    >
      <label className="form-field">
        <span>웨이포인트 이름</span>
        <input
          type="text"
          value={name}
          autoFocus
          placeholder="예: 픽업 위치 A"
          onChange={(event: ChangeEvent<HTMLInputElement>) => setName(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              submit();
            }
          }}
        />
      </label>
    </Modal>
  );
}

function RecipePickerDialog({
  recipes,
  existingRecipeIds,
  onClose,
  onSelect,
}: {
  recipes: JobRecipe[];
  existingRecipeIds: string[];
  onClose: () => void;
  onSelect: (recipe: JobRecipe) => void;
}) {
  const [query, setQuery] = useState('');
  const existingSet = useMemo(() => new Set(existingRecipeIds), [existingRecipeIds]);
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return recipes
      .filter((recipe) => recipe.status !== 'ARCHIVED')
      .filter((recipe) => !q || recipe.name.toLowerCase().includes(q) || (recipe.description ?? '').toLowerCase().includes(q));
  }, [recipes, query]);

  return (
    <div className="dialog-backdrop" onClick={onClose}>
      <article className="dialog recipe-picker-dialog" role="dialog" aria-modal="true" onClick={(event) => event.stopPropagation()}>
        <div className="panel-head">
          <div>
            <span className="eyebrow">Quick Action · 레시피 추가</span>
            <h3>프리셋으로 추가할 레시피 선택</h3>
          </div>
          <button className="step-command-close" type="button" aria-label="닫기" onClick={onClose}>×</button>
        </div>
        <label className="form-field recipe-picker-search">
          <input
            type="search"
            placeholder="레시피 이름·설명 검색"
            value={query}
            onChange={(event: ChangeEvent<HTMLInputElement>) => setQuery(event.target.value)}
          />
        </label>
        <div className="recipe-picker-list">
          {filtered.length === 0 && <p className="panel-note">조회된 레시피가 없습니다.</p>}
          {filtered.map((recipe) => {
            const alreadyAdded = existingSet.has(recipe.recipeId);
            return (
              <button
                key={recipe.recipeId}
                className={`recipe-picker-row ${alreadyAdded ? 'is-added' : ''}`}
                type="button"
                disabled={alreadyAdded}
                onClick={() => onSelect(recipe)}
              >
                <span>
                  <strong>{recipe.name}</strong>
                  <small>{recipe.steps.length} step · {recipe.status}{recipe.smartSkill ? ' · ★ smart' : ''}</small>
                </span>
                <span className="recipe-picker-action">{alreadyAdded ? '이미 추가됨' : '+ 추가'}</span>
              </button>
            );
          })}
        </div>
        <div className="button-row dialog-actions">
          <button className="ghost-btn small" type="button" onClick={onClose}>닫기</button>
        </div>
      </article>
    </div>
  );
}
