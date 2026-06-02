import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { useLocation } from 'react-router';
import { Trash2, X } from 'lucide-react';
import { ActionDialog } from '../components/ui/ActionDialog';
import { Modal } from '../components/ui/Modal';
import { Toast } from '../components/ui/Toast';
import { StatusPill } from '../components/ui/StatusPill';
import { approveDevice, blockDevice, getClientDevices, revokeDevice, unblockDevice, unlockDevice } from '../lib/api/clientDevice';
import { addSiteMember, createSiteGroup, getSite, getSiteGroups, getSiteMembers, removeSiteMember, updateMemberAuthority } from '../lib/api/site';
import { createGripper, createSimulatedGripper, deleteGripper, getGrippers } from '../lib/api/gripper';
import { getGripperModels } from '../lib/api/model';
import { useAuth } from '../lib/auth/AuthContext';
import type { ClientDevice, DeviceStatus, SiteRole } from '../lib/auth/types';
import type { Gripper, GripperModel, SiteGroup, SiteMember, SiteSummary } from '../lib/api/domain';
import { formatDate, useAsyncData } from './pageData';

/** site/그룹/그리퍼 등 단일 객체 fallback 용 빈 placeholder. 실 응답 도착 전 잠깐 보임. */
const emptySite: SiteSummary = {
  siteId: '', siteCode: '', siteName: '', address: '', contactNumber: '',
  status: 'ACTIVE', activeMemberCount: 0, groupCount: 0,
};

type DeviceAction = 'approve' | 'block' | 'unblock' | 'unlock' | 'revoke';

export function ClientDevicesPage() {
  const location = useLocation();
  const searchParams = new URLSearchParams(location.search);
  const statusParam = searchParams.get('status');
  const statusFilter = isDeviceStatus(statusParam) ? statusParam : undefined;
  // URL `?employee=1001` prefill — 알림에서 클릭으로 진입했을 때 자동 채움.
  const employeeParam = searchParams.get('employee') ?? '';
  const devices = useAsyncData(
    () => getClientDevices(statusFilter ? { status: statusFilter } : {}),
    [] as ClientDevice[],
    [statusFilter],
  );
  const [target, setTarget] = useState<ClientDevice | null>(null);
  const [action, setAction] = useState<DeviceAction | null>(null);
  const [employeeFilter, setEmployeeFilter] = useState(employeeParam);

  // 사원번호 부분일치 필터 — 알림 본문에서 복사한 번호 (예: "1001") 가 "A-1001" 와도 매칭되도록 contains.
  const filteredDevices = devices.data.filter((device) => {
    if (!employeeFilter.trim()) return true;
    const empNumber = device.registeredBy?.employeeNumber ?? '';
    return empNumber.toLowerCase().includes(employeeFilter.trim().toLowerCase());
  });

  async function confirm(reason?: string) {
    if (!target || !action) return;
    const memo = reason || '관리자 확인';
    const fallback = nextDeviceState(target, action);
    const next = await runDeviceAction(target, action, memo).catch(() => fallback);
    devices.setData((items) => items.map((item) => item.clientDeviceId === next.clientDeviceId ? next : item));
    setAction(null);
  }

  return (
    <section id="devices" data-role="admin">
      <article className="panel devices-panel">
        <span className="eyebrow">등록 장치</span>
        <h2>Tauri 데스크톱 앱 fleet</h2>
        {statusFilter && <p className="panel-note">{statusFilter} 상태 장치만 표시 중입니다.</p>}
        <div className="filter-row">
          <label className="form-field">
            사원번호 검색
            <input
              id="deviceEmployeeFilter"
              type="text"
              placeholder="예: 1001 (부분 일치)"
              value={employeeFilter}
              onChange={(event) => setEmployeeFilter(event.target.value)}
            />
          </label>
          {employeeFilter && (
            <button className="ghost-btn small" type="button" onClick={() => setEmployeeFilter('')}>필터 지우기</button>
          )}
        </div>
        <div className="table-scroll">
          <table className="devices-table">
            <thead><tr><th>사용자</th><th>장치명</th><th>OS</th><th>앱 / 에이전트</th><th>STT</th><th>마지막 heartbeat</th><th>상태</th><th>작업</th></tr></thead>
            <tbody id="deviceRows">
              {filteredDevices.map((device) => (
                <tr key={device.clientDeviceId}>
                  <td>{device.registeredBy?.name ?? device.approvedBy?.name ?? '-'}<br /><small>{device.registeredBy?.employeeNumber ?? '-'}</small></td>
                  <td>{device.deviceName}<br /><small>{device.installIdShort ?? '-'}</small></td>
                  <td>{device.deviceType === 'PC' ? 'Windows' : device.deviceType}</td>
                  <td>Desktop / Agent<br /><small>{device.credentialIdShort ?? '-'}</small></td>
                  <td>{device.failedAttemptCount > 0 ? '확인 필요' : '정상'}</td>
                  <td>{formatDate(device.lastSeenAt)}</td>
                  <td><StatusPill variant={deviceVariant(device.status)}>{device.status}</StatusPill></td>
                  <td>
                    <div className="button-row">
                      {/* status 별 액션 — 정책 D6 (2026-05-20 갱신):
                          PENDING:                    승인 / 차단
                          APPROVED:                   차단 / 폐기
                          BLOCKED:                    차단해제
                          REVOKED:                    차단                       (재승인 요청 전)
                          REVOKED_PENDING_REAPPROVAL: 재승인 / 차단              (사용자가 재승인 요청 보낸 후) */}
                      {device.status === 'PENDING' && (
                        <>
                          <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('approve'); }}>승인</button>
                          <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('block'); }}>차단</button>
                        </>
                      )}
                      {device.status === 'APPROVED' && (
                        <>
                          <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('block'); }}>차단</button>
                          <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('revoke'); }}>폐기</button>
                        </>
                      )}
                      {device.status === 'BLOCKED' && (
                        <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('unblock'); }}>차단해제</button>
                      )}
                      {device.status === 'REVOKED' && (
                        <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('block'); }}>차단</button>
                      )}
                      {device.status === 'REVOKED_PENDING_REAPPROVAL' && (
                        <>
                          <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('approve'); }}>재승인</button>
                          <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('block'); }}>차단</button>
                        </>
                      )}
                      {/* 잠금해제 — failedAttemptCount > 0 일 때만 (실제 잠긴 상황) */}
                      {device.failedAttemptCount > 0 && (
                        <button className="ghost-btn small" type="button" onClick={() => { setTarget(device); setAction('unlock'); }}>잠금 해제</button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
      <ActionDialog
        open={Boolean(action)}
        title="장치 상태를 변경하시겠습니까?"
        description={target ? `${target.deviceName} 장치에 ${actionLabel(action)} 작업을 적용합니다.` : undefined}
        confirmLabel="적용"
        reasonLabel="확인 메모"
        danger={action === 'block' || action === 'revoke'}
        onCancel={() => setAction(null)}
        onConfirm={(values) => confirm(values.reason)}
      />
    </section>
  );
}

export function SiteManagementPage() {
  const { user } = useAuth();
  const siteId = user?.siteId ?? '';
  const site = useAsyncData(() => getSite(siteId), emptySite, [siteId]);
  const members = useAsyncData(() => getSiteMembers(siteId), [] as SiteMember[], [siteId]);
  const groups = useAsyncData(() => getSiteGroups(siteId), [] as SiteGroup[], [siteId]);
  const [groupName, setGroupName] = useState('');
  const [groupDescription, setGroupDescription] = useState('');
  const [memberStatusFilter, setMemberStatusFilter] = useState('전체');
  const [memberUserId, setMemberUserId] = useState('');
  const [memberGroupId, setMemberGroupId] = useState('');
  const [removeTarget, setRemoveTarget] = useState<SiteMember | null>(null);
  // members.data 가 undefined 면 (백엔드 응답 누락 등) 빈 배열로 — .filter/.map 크래시 방지.
  const memberList = members.data ?? [];
  const filteredMembers = memberStatusFilter === '전체' ? memberList : memberList.filter((member) => member.status === memberStatusFilter);

  async function createGroup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fallback = {
      groupId: `local-${Date.now()}`,
      name: groupName,
      description: groupDescription,
      managerCount: 0,
      operatorCount: 0,
    };
    const next = await createSiteGroup(siteId, { name: groupName, description: groupDescription }).catch(() => fallback);
    groups.setData((items) => [...items, next]);
    setGroupName('');
    setGroupDescription('');
  }

  async function addManager(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = await addSiteMember(siteId, {
      userId: memberUserId,
      authority: 'manager',
      groupIds: memberGroupId ? [memberGroupId] : [],
    }).catch(() => ({
      memberId: `local-${memberUserId}`,
      userId: memberUserId,
      employeeNumber: memberUserId,
      name: memberUserId,
      authority: 'manager' as const,
      status: 'ACTIVE' as const,
      groupId: memberGroupId,
      groupName: groups.data.find((group) => group.groupId === memberGroupId)?.name,
    }));
    members.setData((items) => [...items, next]);
    setMemberUserId('');
  }

  async function setMemberRole(member: SiteMember, nextAuthority: SiteRole) {
    if (member.authority === nextAuthority) return;
    const nextGroupIds = member.groupId ? [member.groupId] : memberGroupId ? [memberGroupId] : [];
    const next = await updateMemberAuthority(siteId, member.userId, {
      authority: nextAuthority,
      groupIds: nextGroupIds,
    }).catch(() => ({ ...member, authority: nextAuthority }));
    members.setData((items) => items.map((item) => item.userId === member.userId ? next : item));
  }

  async function confirmRemoveMember(reason?: string) {
    if (!removeTarget) return;
    await removeSiteMember(siteId, removeTarget.userId, { newStatus: 'INACTIVE', reason }).catch(() => undefined);
    members.setData((items) => items.map((item) => item.userId === removeTarget.userId ? { ...item, status: 'SUSPENDED' } : item));
    setRemoveTarget(null);
  }

  return (
    <section id="site-mgmt" data-role="admin">
      <div className="site-mgmt-grid">
        <article className="panel site-overview-panel">
          <span className="eyebrow">site overview</span>
          <h2 id="siteOverviewTitle">사업장 정보</h2>
          <div className="status-list">
            <Info label="사업장명" value={site.data.siteName} />
            <Info label="siteCode" value={site.data.siteCode} />
            <Info label="상태" value={site.data.status} />
            <Info label="주소" value={site.data.address} />
            <Info label="활성 멤버" value={String(site.data.activeMemberCount)} />
            <Info label="그룹" value={String(site.data.groupCount)} />
          </div>
        </article>
        <article className="panel site-groups-panel">
          <div className="panel-head">
            <div><span className="eyebrow">operator groups</span><h2>그룹 관리</h2></div>
          </div>
          <p className="panel-note">SITE-021~024 + user_group...</p>
          <form className="group-add-form" onSubmit={createGroup}>
            <input id="newGroupName" placeholder="그룹명 (예: 포장 C조)" value={groupName} onChange={(event: ChangeEvent<HTMLInputElement>) => setGroupName(event.target.value)} />
            <input id="newGroupDesc" placeholder="설명 (선택)" value={groupDescription} onChange={(event: ChangeEvent<HTMLInputElement>) => setGroupDescription(event.target.value)} />
            <button className="primary-btn small" id="addGroupBtn" type="submit">+ 그룹 추가</button>
          </form>
          <div className="data-list" id="siteGroupList">
            {groups.data.map((group) => (
              <article className="data-item" key={group.groupId}>
                <span><strong>{group.name}</strong><small>{group.description ?? '설명 없음'}</small></span>
                <small>manager {group.managerCount} · operator {group.operatorCount}</small>
              </article>
            ))}
          </div>
        </article>
        <article className="panel site-members-panel">
          <div className="panel-head">
            <div><span className="eyebrow">members</span><h2>사업장 멤버</h2></div>
            <div className="filter-row inline"><select id="siteMemberStatusFilter" value={memberStatusFilter} onChange={(event) => setMemberStatusFilter(event.target.value)}><option>전체</option><option>ACTIVE</option><option>SUSPENDED</option></select></div>
          </div>
          <div className="table-scroll">
            <table className="site-members-table">
              <thead><tr><th>사용자</th><th>역할</th><th>그룹</th><th>상태</th><th>승인자</th><th>작업</th></tr></thead>
              <tbody>
                {filteredMembers.map((member) => {
                  const isAdminRow = member.authority === 'admin';
                  return (
                    <tr key={member.memberId}>
                      <td>{member.name}<br /><small>{member.employeeNumber}</small></td>
                      <td>
                        {isAdminRow ? (
                          <span className="role-static">관리인</span>
                        ) : (
                          <select
                            className="role-select"
                            value={member.authority}
                            aria-label={`${member.name} 역할 변경`}
                            onChange={(event) => setMemberRole(member, event.target.value as SiteRole)}
                          >
                            <option value="operator">작업자</option>
                            <option value="manager">메니저</option>
                          </select>
                        )}
                      </td>
                      <td>{member.groupName ?? '-'}</td>
                      <td><StatusPill variant={member.status === 'ACTIVE' ? 'success' : 'warn'}>{member.status}</StatusPill></td>
                      <td>{member.approvedBy?.name ?? '-'}</td>
                      <td>
                        <button
                          className="remove-member-btn"
                          type="button"
                          disabled={isAdminRow}
                          aria-label={`${member.name} 제거`}
                          title={isAdminRow ? 'admin은 위임 후 제거 가능' : '멤버 제거'}
                          onClick={() => setRemoveTarget(member)}
                        >
                          <X size={14} aria-hidden="true" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </article>
        <article className="panel site-add-member-panel">
          <div className="panel-head">
            <div><span className="eyebrow">direct manager add</span><h2>매니저 직접 추가</h2></div>
          </div>
          <p className="panel-note">SITE-018 + user_group...</p>
          <form className="stack" onSubmit={addManager}>
            <label className="form-field">사용자 ID<input id="siteAddMemberUsername" value={memberUserId} onChange={(event: ChangeEvent<HTMLInputElement>) => setMemberUserId(event.target.value)} /></label>
            <label className="form-field">그룹<select id="siteAddMemberGroup" value={memberGroupId} onChange={(event) => setMemberGroupId(event.target.value)}>{groups.data.map((group) => <option key={group.groupId} value={group.groupId}>{group.name}</option>)}</select></label>
            <button className="primary-btn" id="siteAddMemberBtn" type="submit" disabled={!memberUserId}>+ 매니저 추가</button>
          </form>
          <div className="data-list" id="siteMemberActionList">
            <article className="data-item"><span><strong>최근 작업</strong><small>매니저 추가/권한 변경 이력</small></span></article>
          </div>
        </article>
      </div>
      <ActionDialog
        open={Boolean(removeTarget)}
        title="멤버를 제거하시겠습니까?"
        description={removeTarget ? `${removeTarget.name} 멤버를 INACTIVE 상태로 변경합니다.` : undefined}
        confirmText="DELETE_MEMBER"
        confirmLabel="제거"
        reasonLabel="사유"
        danger
        onCancel={() => setRemoveTarget(null)}
        onConfirm={(values) => confirmRemoveMember(values.reason)}
      />
    </section>
  );
}

export function ToolIoPage() {
  const { user } = useAuth();
  const grippers = useAsyncData(getGrippers, [] as Gripper[], []);
  const gripperModels = useAsyncData<GripperModel[]>(getGripperModels, [] as GripperModel[], []);
  const [selectedGripperId, setSelectedGripperId] = useState('');
  const [gripperCfg, setGripperCfg] = useState({
    x: 0, y: 0, z: 120, rx: 0, ry: 0, rz: 0, payload: 1.2, cogX: 0, cogY: 0, cogZ: 40,
  });
  // 그리퍼 등록 모달 + 토스트.
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Gripper | null>(null);
  const [deletePending, setDeletePending] = useState(false);
  const [toast, setToast] = useState<{ kind: 'ok' | 'err' | 'info'; message: string } | null>(null);
  const selectedGripper = grippers.data.find((item) => item.gripperId === selectedGripperId) ?? grippers.data[0];
  const canManageGrippers = user?.authority === 'admin';

  function setCfg(key: keyof typeof gripperCfg, value: number) {
    setGripperCfg((current) => ({ ...current, [key]: value }));
  }

  async function reloadGrippers() {
    try {
      const next = await getGrippers();
      grippers.setData(next);
    } catch { /* keep current */ }
  }

  async function handleCreateGripper(payload: {
    gripperModelId: string;
    serialNumber: string;
    firmwareVersion?: string;
    isExternalGrip: 'Y' | 'N';
    isFingerInward: 'Y' | 'N';
    simulated: boolean;
  }) {
    const { simulated, ...rest } = payload;
    try {
      const created = simulated
        ? await createSimulatedGripper(rest)
        : await createGripper(rest);
      await reloadGrippers();
      setSelectedGripperId(created.gripperId);
      setCreateOpen(false);
      setToast({ kind: 'ok', message: `${created.name} 등록 완료` });
    } catch (err) {
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '그리퍼 등록 실패' });
    }
  }

  async function handleDeleteGripper() {
    if (!deleteTarget) return;
    setDeletePending(true);
    try {
      await deleteGripper(deleteTarget.gripperId);
      const next = await getGrippers();
      grippers.setData(next);
      setSelectedGripperId((current) => {
        if (current !== deleteTarget.gripperId) return current;
        return next[0]?.gripperId ?? '';
      });
      setDeleteTarget(null);
      setToast({ kind: 'ok', message: `${deleteTarget.name} 삭제 완료` });
    } catch (err) {
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '그리퍼 삭제 실패' });
    } finally {
      setDeletePending(false);
    }
  }

  return (
    <section id="tool-io" data-role="admin manager">
      <div className="tool-io-grid">
        <article className="panel tool-list-panel">
          <div className="panel-head">
            <div><span className="eyebrow">robot grippers</span><h2>그리퍼 목록</h2></div>
            <button className="ghost-btn small" id="addToolBtn" type="button" onClick={() => setCreateOpen(true)}>+ 그리퍼 등록</button>
          </div>
          <p className="panel-note">로봇 모델별 사용 가능 그리퍼. GRIPPER/VACUUM/WELDER/CUSTOM.</p>
          <div className="tool-list" id="toolList">
            {grippers.data.map((gripper) => (
              <button className={`tool-item ${gripper.gripperId === selectedGripper?.gripperId ? 'is-active' : ''}`} key={gripper.gripperId} type="button" onClick={() => setSelectedGripperId(gripper.gripperId)}>
                <span><strong>{gripper.name}</strong><small>{gripper.modelName} · {gripper.serialNumber}</small></span>
                <StatusPill variant={gripper.connectionStatus ? 'success' : 'warn'}>{gripper.connectionStatus ? 'ONLINE' : 'OFFLINE'}</StatusPill>
              </button>
            ))}
          </div>
        </article>
        <article className="panel tool-config-panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">gripper configuration</span>
              <h2 id="toolCfgTitle">{selectedGripper?.name ?? '선택된 그리퍼 없음'}</h2>
            </div>
            {selectedGripper && (
              <button
                className="ghost-btn small danger"
                type="button"
                disabled={!canManageGrippers}
                title={canManageGrippers ? '그리퍼 삭제' : 'admin 권한에서만 삭제 가능'}
                onClick={() => setDeleteTarget(selectedGripper)}
              >
                <Trash2 size={14} aria-hidden="true" /> 삭제
              </button>
            )}
          </div>
          <div className="coord-grid">
            {(['x', 'y', 'z', 'rx', 'ry', 'rz'] as const).map((key) => <label key={key}>TCP {key.toUpperCase()}<input type="number" value={gripperCfg[key]} onChange={(event) => setCfg(key, Number(event.target.value))} /></label>)}
          </div>
          <label className="form-field">Payload (kg)<input id="toolPayload" type="number" value={gripperCfg.payload} onChange={(event) => setCfg('payload', Number(event.target.value))} /></label>
          <div className="coord-grid">
            {(['cogX', 'cogY', 'cogZ'] as const).map((key) => <label key={key}>CoG {key.replace('cog', '')}<input type="number" value={gripperCfg[key]} onChange={(event) => setCfg(key, Number(event.target.value))} /></label>)}
          </div>
          <button className="primary-btn small" id="saveToolCfgBtn" type="button">설정 저장</button>
        </article>
      </div>
      <GripperCreateModal
        open={createOpen}
        models={gripperModels.data}
        onCancel={() => setCreateOpen(false)}
        onConfirm={(payload) => { void handleCreateGripper(payload); }}
      />
      <ActionDialog
        open={!!deleteTarget}
        title={`${deleteTarget?.name ?? '그리퍼'} 삭제`}
        description="그리퍼가 soft-delete 처리되어 목록에서 제외됩니다. 로봇에 장착된 이력은 보존됩니다."
        confirmText="DELETE_GRIPPER"
        confirmLabel="삭제"
        pending={deletePending}
        danger
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => { void handleDeleteGripper(); }}
      />
      <Toast
        open={!!toast}
        kind={toast?.kind ?? 'info'}
        message={toast?.message ?? ''}
        onDismiss={() => setToast(null)}
      />
    </section>
  );
}

interface GripperCreateModalPayload {
  gripperModelId: string;
  serialNumber: string;
  firmwareVersion?: string;
  isExternalGrip: 'Y' | 'N';
  isFingerInward: 'Y' | 'N';
  simulated: boolean;
}

function GripperCreateModal({ open, models, onCancel, onConfirm }: {
  open: boolean;
  models: GripperModel[];
  onCancel: () => void;
  onConfirm: (payload: GripperCreateModalPayload) => void;
}) {
  const [modelId, setModelId] = useState('');
  const [serialNumber, setSerialNumber] = useState('SIM-');
  const [firmwareVersion, setFirmwareVersion] = useState('');
  const [isExternalGrip, setIsExternalGrip] = useState<'Y' | 'N'>('N');
  const [isFingerInward, setIsFingerInward] = useState<'Y' | 'N'>('N');
  const [simulated, setSimulated] = useState(true);

  useEffect(() => {
    if (!open) return;
    setModelId(models[0]?.modelId ?? '');
    setSerialNumber('SIM-');
    setFirmwareVersion('');
    setIsExternalGrip('N');
    setIsFingerInward('N');
    setSimulated(true);
  }, [open, models]);

  const serialOk = simulated ? serialNumber.trim().startsWith('SIM-') && serialNumber.trim().length > 4 : !!serialNumber.trim();
  const canSubmit = modelId && serialOk;

  function submit() {
    if (!canSubmit) return;
    onConfirm({
      gripperModelId: modelId,
      serialNumber: serialNumber.trim(),
      firmwareVersion: firmwareVersion.trim() || undefined,
      isExternalGrip,
      isFingerInward,
      simulated,
    });
  }

  function toggleGripperKind() {
    setSimulated((current) => {
      const next = !current;
      setSerialNumber((serial) => {
        const trimmed = serial.trim();
        if (next) return trimmed.startsWith('SIM-') ? trimmed : `SIM-${trimmed || ''}`;
        return trimmed.startsWith('SIM-') ? trimmed.slice(4) : trimmed;
      });
      return next;
    });
  }

  return (
    <Modal
      open={open}
      onClose={onCancel}
      eyebrow="새 그리퍼 등록"
      title={simulated ? '시뮬레이션 그리퍼 추가' : '실 그리퍼 추가'}
      footer={(
        <>
          <button className="ghost-btn small" type="button" onClick={onCancel}>취소</button>
          <button className="primary-btn small" type="button" disabled={!canSubmit} onClick={submit}>등록</button>
        </>
      )}
    >
      <label className="form-field">
        <span>그리퍼 모델</span>
        <div className="name-with-kind-toggle">
          <select value={modelId} onChange={(event) => setModelId(event.target.value)}>
            <option value="">모델 선택…</option>
            {models.map((m) => <option key={m.modelId} value={m.modelId}>{m.modelName}</option>)}
          </select>
          <button
            className={`kind-toggle-btn ${simulated ? 'kind-sim' : 'kind-real'}`}
            type="button"
            aria-pressed={!simulated}
            title="실 그리퍼 / 시뮬레이션 전환"
            onClick={toggleGripperKind}
          >
            {simulated ? '시뮬레이션' : '실 그리퍼'}
          </button>
        </div>
      </label>
      <label className="form-field">
        <span>{simulated ? '시리얼 (SIM- 접두사 필수)' : '시리얼'}</span>
        <input type="text" value={serialNumber} onChange={(event: ChangeEvent<HTMLInputElement>) => setSerialNumber(event.target.value)} />
      </label>
      <label className="form-field">
        <span>펌웨어 버전 (선택)</span>
        <input type="text" value={firmwareVersion} placeholder="예: 1.0.3" onChange={(event: ChangeEvent<HTMLInputElement>) => setFirmwareVersion(event.target.value)} />
      </label>
      <label className="form-field">
        <span>외부 그립 사용 (isExternalGrip)</span>
        <select value={isExternalGrip} onChange={(event) => setIsExternalGrip(event.target.value as 'Y' | 'N')}>
          <option value="N">N (순정 그립)</option>
          <option value="Y">Y (외부 그립)</option>
        </select>
      </label>
      <label className="form-field">
        <span>핑거 내향 방향 (isFingerInward)</span>
        <select value={isFingerInward} onChange={(event) => setIsFingerInward(event.target.value as 'Y' | 'N')}>
          <option value="N">N</option>
          <option value="Y">Y</option>
        </select>
      </label>
    </Modal>
  );
}

function Info({ label, value }: { label: string; value?: string }) {
  return <div className="status-row"><strong>{label}</strong><small>{value ?? '-'}</small></div>;
}

function deviceVariant(status: DeviceStatus): 'success' | 'danger' | 'warn' | 'info' {
  if (status === 'APPROVED') return 'success';
  if (status === 'BLOCKED' || status === 'REVOKED') return 'danger';
  return 'warn';
}

function isDeviceStatus(value: string | null): value is DeviceStatus {
  return value === 'PENDING' || value === 'APPROVED' || value === 'BLOCKED' || value === 'REVOKED';
}

function actionLabel(action: DeviceAction | null) {
  if (action === 'approve') return '승인';
  if (action === 'block') return '차단';
  if (action === 'unblock') return '차단 해제';
  if (action === 'unlock') return '잠금 해제';
  if (action === 'revoke') return '폐기';
  return '상태 변경';
}

function nextDeviceState(device: ClientDevice, action: DeviceAction): ClientDevice {
  const status: DeviceStatus = action === 'approve' || action === 'unblock' || action === 'unlock'
    ? 'APPROVED'
    : action === 'block'
      ? 'BLOCKED'
      : 'REVOKED';
  return { ...device, status, updatedAt: new Date().toISOString() };
}

function runDeviceAction(device: ClientDevice, action: DeviceAction, memo: string) {
  if (action === 'approve') return approveDevice(device.clientDeviceId, memo);
  if (action === 'block') return blockDevice(device.clientDeviceId, memo);
  if (action === 'unblock') return unblockDevice(device.clientDeviceId, memo);
  if (action === 'unlock') return unlockDevice(device.clientDeviceId, memo);
  return revokeDevice(device.clientDeviceId, memo);
}
