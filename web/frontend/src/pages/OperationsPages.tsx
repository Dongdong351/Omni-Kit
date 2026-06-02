import { useEffect, useMemo, useState, type ChangeEvent } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { Canvas } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import { ArrowRight, Bot, CheckCircle2, Mic, Play, Plus, Save, Trash2, X } from 'lucide-react';
import { Button } from '../components/ui/Button';
import { StatusPill } from '../components/ui/StatusPill';
import { ActionDialog } from '../components/ui/ActionDialog';
import { Modal } from '../components/ui/Modal';
import { Toast } from '../components/ui/Toast';
import { UrdfRobot } from '../components/robots/UrdfRobot';
import { AxisJogStack, type AxisJogItem } from '../components/operations/AxisJogStack';
import { LlmChatSticker } from '../components/operations/LlmChatSticker';
import { QuickActionGrid, type QuickActionPreset } from '../components/operations/QuickActionGrid';
import { SpeedPill } from '../components/operations/SpeedPill';
import { StepCoordEditor } from '../components/operations/StepCoordEditor';
import { getDashboard } from '../lib/api/dashboard';
import { getExecutionDetail, getExecutions, type StepLog } from '../lib/api/execution';
import { assignRobotRecipe, deleteJob, getJob, getJobs, getRobotRecipes, runJob, saveJob, updateJob, validateJob } from '../lib/api/job';
import { batchStopRobots, createRealRobot, createSimulatedRobot, deleteRobot, getFreeDriveStatus, getRobots, recoverRobot, sendRobotCommand, setDevStatus, setFault, setFreeDrive, setMaintenance, stopRobot, updateAdminRobot, type RealRobotPayload, type SimulatedRobotPayload } from '../lib/api/robot';
import { getRobotModels } from '../lib/api/model';
import { createWaypoint, deleteWaypoint, getWaypoints, updateWaypoint } from '../lib/api/waypoint';
import { acknowledgeAlert, getAlerts } from '../lib/api/alert';
import { createRobotWs } from '../lib/ws';
import { useAuth } from '../lib/auth/AuthContext';
import type { Alert, Alert as AlertItem } from '../lib/auth/types';
import type { DashboardSummary, ExecutionSummary, JobRecipe, RobotModel, RobotRecipe, RobotSummary, SiteGroup, Waypoint } from '../lib/api/domain';
import { formatDate, idempotencyKey, shouldUseLocalSeedData, useAsyncData } from './pageData';
import { getSiteGroups } from '../lib/api/site';

const tcpKeys = ['x', 'y', 'z', 'rx', 'ry', 'rz'] as const;
const jointKeys = ['j1', 'j2', 'j3', 'j4', 'j5', 'j6'] as const;
type TcpPose = Record<typeof tcpKeys[number], number>;
// 객체형( x|posX 등 ) 또는 backend(c0f08b3 RobotStatusEvent.tcpPose) 의 배열형
// [posX,posY,posZ,rotX,rotY,rotZ]. normalizeTcpPose 가 둘 다 수용.
type TcpPosePayload = (Partial<TcpPose> & {
  posX?: number | string;
  posY?: number | string;
  posZ?: number | string;
  rotX?: number | string;
  rotY?: number | string;
  rotZ?: number | string;
}) | number[];

const ZERO_TCP_POSE: TcpPose = { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0 };
const DEFAULT_JOINT_POSITIONS = [0, -1.35, 1.45, -1.55, -1.55, 0];

interface RobotStatusPayload {
  robotId: string;
  connectionStatus?: string;
  operationStatus?: RobotSummary['operationStatus'];
  jointPositions?: number[];
  joint_positions?: number[];
  tcpPose?: TcpPosePayload;
  currentTcpPose?: TcpPosePayload;
  tcp_pose?: TcpPosePayload;
  current_tcp_pose?: TcpPosePayload;
  freeDriveActive?: boolean;
}

// jog 명령은 누르는 동안 80ms 간격 연속 → 실패 시 매 tick 토스트 금지(스팸 방지).
// 마지막 에러 토스트 후 3초 이내 재표시 안 함. 성공하면 0 으로 리셋.
let commandErrToastAt = 0;
type ControlTab = 'tcp' | 'joint' | 'quick';
type PillVariant = 'success' | 'danger' | 'warn' | 'info';
type RecipeTypeChoice = 'move' | 'pickNplace';

export function DashboardPage() {
  const { accessToken, user } = useAuth();
  const navigate = useNavigate();
  const dashboard = useAsyncData(getDashboard, {
    totalRobots: 0,
    runningRobots: 0,
    activeJobs: 0,
    unreadAlerts: 0,
    robots: [] as RobotSummary[],
  }, []);
  const alerts = useAsyncData(() => getAlerts({ limit: 10 }), [] as AlertItem[], []);
  // 실행 중(RUNNING) 작업을 로봇 카드에 "{작업명} 작업중" 형태로 표시하기 위한 매핑.
  const executions = useAsyncData(getExecutions, [] as ExecutionSummary[], []);
  const runningJobByRobotId = useMemo(() => {
    const map = new Map<string, string>();
    for (const ex of executions.data) {
      if (ex.status !== 'RUNNING') continue;
      // backend ExecutionSummary.robotId 가 비어있을 수도 있으니 robotName 폴백.
      if (ex.robotId) map.set(ex.robotId, ex.recipeName);
    }
    return map;
  }, [executions.data]);
  const [stopTarget, setStopTarget] = useState<RobotSummary | 'ALL' | null>(null);
  const [selectedAlert, setSelectedAlert] = useState<Alert | null>(null);
  // 분류별 필터 — chip 다중 선택(OR). 비어 있으면 전체 표시. "전체" chip 은 이 set 을 비우는 리셋 버튼.
  const [activeFilters, setActiveFilters] = useState<Set<StatFilter>>(() => new Set());
  const stats = summarizeDashboard(dashboard.data);

  // ERROR 우선 정렬 + 분류 필터 — Array.sort 는 stable(ES2019+) 이므로 동률(둘 다 ERROR 또는 둘 다 비ERROR)은
  // 백엔드 응답(robotId 오름차순) 순서가 그대로 보존된다.
  const sortedAndFilteredRobots = useMemo(() => {
    const sorted = [...dashboard.data.robots].sort((a, b) => {
      const aErr = a.operationStatus === 'ERROR' ? 0 : 1;
      const bErr = b.operationStatus === 'ERROR' ? 0 : 1;
      return aErr - bErr;
    });
    if (activeFilters.size === 0) return sorted;
    return sorted.filter((robot) => {
      if (activeFilters.has('error')   && robot.operationStatus === 'ERROR') return true;
      if (activeFilters.has('broken')  && robot.operationStatus === 'FAULT') return true;
      if (activeFilters.has('offline') && robot.mqttStatus === 'OFFLINE') return true;
      if (activeFilters.has('normal')) {
        // stats.normal 과 동일 기준 — 온라인 + ERROR/FAULT 아님.
        const isNormal = robot.mqttStatus !== 'OFFLINE'
          && robot.operationStatus !== 'ERROR'
          && robot.operationStatus !== 'FAULT';
        if (isNormal) return true;
      }
      return false;
    });
  }, [dashboard.data.robots, activeFilters]);

  function toggleFilter(f: StatFilter) {
    setActiveFilters((prev) => {
      const next = new Set(prev);
      if (next.has(f)) next.delete(f);
      else next.add(f);
      return next;
    });
  }
  function clearFilters() {
    setActiveFilters(new Set());
  }

  async function ackSelectedAlert() {
    if (!selectedAlert) return;
    const next = await acknowledgeAlert(selectedAlert.alertId).catch(() => ({
      ...selectedAlert,
      isRead: true,
      readAt: new Date().toISOString(),
    }));
    alerts.setData((items) => items.map((item) => (item.alertId === next.alertId ? next : item)));
    setSelectedAlert(null);
  }

  useEffect(() => {
    if (!accessToken || shouldUseLocalSeedData()) return undefined;
    const ws = createRobotWs('/ws/robots/status', accessToken, (eventType, data) => {
      if (eventType !== 'robot.status.updated') return;
      const status = data as RobotStatusPayload;
      dashboard.setData((current) => ({
        ...current,
        robots: current.robots.map((robot) => (
          robot.robotId === status.robotId
            ? {
                ...robot,
                operationStatus: status.operationStatus ?? robot.operationStatus,
                mqttStatus: status.connectionStatus === 'CONNECTED' ? 'ONLINE' : status.connectionStatus === 'DISCONNECTED' ? 'OFFLINE' : robot.mqttStatus,
                jointPositions: normalizeJointPositions(status.jointPositions ?? status.joint_positions ?? robot.jointPositions),
                updatedAt: new Date().toISOString(),
              }
            : robot
        )),
      }));
    });
    return () => { ws.close(); };
  }, [accessToken]);

  async function confirmStop(reason?: string) {
    const memo = reason || '대시보드 수동 정지';
    // 정지는 "현재 실행 중인 작업만 멈춤" — 운영상태(operationStatus)는 낙관적으로 건드리지 않는다.
    // 이전에는 STOPPED 로 낙관 갱신했지만, RobotCard/stats 가 STOPPED 를 '오류발생' 으로 분류해
    // 사용자가 의도적으로 정지한 정상 동작이 오류처럼 보이는 문제가 있었다. WS 이벤트의 권위 값만 반영.
    if (stopTarget === 'ALL') {
      const robotIds = dashboard.data.robots.map((robot) => robot.robotId);
      await batchStopRobots(robotIds, memo, idempotencyKey()).catch(() => undefined);
    } else if (stopTarget) {
      await stopRobot(stopTarget.robotId, memo, idempotencyKey()).catch(() => undefined);
    }
    setStopTarget(null);
  }

  return (
    <section id="dashboard">
      <div className="dashboard-grid">
        <article className="panel fleet-panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">전체 로봇 · <span id="fleetScopeLabel">전체 사이트</span></span>
              <h2>로봇 상태 카드</h2>
            </div>
            <div className="button-row">
              <button className="primary-btn danger fleet-emergency-btn" id="emergencyBtn" type="button" onClick={() => setStopTarget('ALL')}>■ 전체정지</button>
            </div>
          </div>
          <div className="panel-stat-row" id="fleetStatRow">
            <StatChip label="전체" value={stats.total} tone="total" suffix="대"
                      active={activeFilters.size === 0} onClick={clearFilters} />
            <StatChip label="정상" value={stats.normal} tone="normal" dot
                      active={activeFilters.has('normal')} onClick={() => toggleFilter('normal')} />
            <StatChip label="오류" value={stats.error} tone="error" dot
                      active={activeFilters.has('error')} onClick={() => toggleFilter('error')} />
            <StatChip label="고장" value={stats.broken} tone="broken" dot
                      active={activeFilters.has('broken')} onClick={() => toggleFilter('broken')} />
            <StatChip label="오프라인" value={stats.offline} tone="offline" dot
                      active={activeFilters.has('offline')} onClick={() => toggleFilter('offline')} />
          </div>
          <div className="robot-card-grid" id="robotCardGrid">
            {sortedAndFilteredRobots.map((robot) => (
              <RobotCard
                key={robot.robotId}
                robot={robot}
                runningJobName={runningJobByRobotId.get(robot.robotId)}
                selected={false}
                onSelect={() => navigate(`/robots?id=${encodeURIComponent(robot.robotId)}`)}
                onStop={async () => {
                  // Ctrl+클릭 단일 정지 — 다이얼로그 우회, 즉시 STOP. 운영상태는 권위 WS 값만 반영.
                  await stopRobot(robot.robotId, '대시보드 Ctrl+클릭 즉시 정지', idempotencyKey()).catch(() => undefined);
                }}
                onDetail={() => navigate(`/robots?id=${encodeURIComponent(robot.robotId)}`)}
              />
            ))}
          </div>
          {!dashboard.data.robots.length
            ? <small className="panel-note" id="fleetEmptyHint">접근 가능한 로봇이 없습니다.</small>
            : !sortedAndFilteredRobots.length
              ? <small className="panel-note">선택한 분류에 해당하는 로봇이 없습니다.</small>
              : null}
        </article>
        <article className="panel dashboard-log-panel" data-role="manager admin">
          <div className="panel-head">
            <div>
              <span className="eyebrow">알림 · <span id="dashLogScope">전체</span></span>
              <h2>알림 확인</h2>
            </div>
            <button className="chip" type="button" onClick={() => navigate('/alerts')}>전체 알림 →</button>
          </div>
          <div className="panel-stat-row">
            <StatChip label="안 읽은 알림" value={alerts.data.filter((alert) => !alert.isRead).length} tone="unread" dot />
            <StatChip label="전체 표시" value={alerts.data.length} tone="total" />
          </div>
          <div className="data-list" id="dashboardLogList">
            {alerts.data.slice(0, 8).map((alert) => (
              <DataItem
                key={alert.alertId}
                title={alert.title}
                meta={`${alert.alertType} · ${alert.severity}${alert.senderName ? ` · ${alert.senderName}` : ''}`}
                severity={alert.severity}
                unread={!alert.isRead}
                onClick={() => setSelectedAlert(alert)}
              />
            ))}
            {!alerts.data.length && <small className="panel-note">새 알림이 없습니다.</small>}
          </div>
        </article>
      </div>
      <ActionDialog
        open={Boolean(stopTarget)}
        title={stopTarget === 'ALL' ? '선택한 로봇을 정지하시겠습니까?' : `${stopTarget ? stopTarget.name : '로봇'} 정지`}
        description="정지 명령은 안전 확인 사유와 함께 전송됩니다."
        confirmText={stopTarget === 'ALL' ? 'STOP_SELECTED_ROBOTS' : 'STOP_ROBOT'}
        confirmLabel="정지"
        reasonLabel="정지 사유"
        danger
        onCancel={() => setStopTarget(null)}
        onConfirm={(values) => confirmStop(values.reason)}
      />
      {selectedAlert && (
        <AlertDetailDialog
          alert={selectedAlert}
          onClose={() => setSelectedAlert(null)}
          onAck={ackSelectedAlert}
        />
      )}
    </section>
  );
}

function AlertDetailDialog({ alert, onClose, onAck }: { alert: Alert; onClose: () => void; onAck: () => void | Promise<void> }) {
  return (
    <div className="dialog-backdrop" onClick={onClose}>
      <article className="dialog alert-detail-dialog" role="dialog" aria-modal="true" onClick={(event) => event.stopPropagation()}>
        <div className="panel-head">
          <div>
            <span className="eyebrow">{alert.alertType} · {alert.severity}</span>
            <h3>{alert.title}</h3>
          </div>
          <button className="step-command-close" type="button" aria-label="닫기" onClick={onClose}>×</button>
        </div>
        <p className="dialog-body">{alert.content}</p>
        <div className="status-list">
          <div className="status-row"><strong>발신자</strong><small>{alert.senderName ?? alert.senderId}</small></div>
          <div className="status-row"><strong>발송 시각</strong><small>{formatDate(alert.createdAt)}</small></div>
          {typeof alert.recipientCount === 'number' && (
            <div className="status-row"><strong>수신 인원</strong><small>{alert.recipientCount}명</small></div>
          )}
          {alert.readAt && (
            <div className="status-row"><strong>확인 시각</strong><small>{formatDate(alert.readAt)}</small></div>
          )}
        </div>
        <div className="button-row dialog-actions">
          <button className="ghost-btn small" type="button" onClick={onClose}>닫기</button>
          {!alert.isRead && (
            <button className="primary-btn small" type="button" onClick={() => { void onAck(); }}>확인 처리</button>
          )}
        </div>
      </article>
    </div>
  );
}

export function RobotControlPage() {
  const { accessToken } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  // 작업 운영 탭에서 "새 waypoint 생성" 으로 진입한 경우 returnTo/returnStepId 가 location.state 에 들어온다.
  const waypointReturn = (location.state ?? null) as { returnTo?: string; returnStepId?: string; restoreRecipeId?: string } | null;
  // 상태 변경 액션(점검모드/명령 실행) 성공 후 권위 상태를 다시 가져오기 위한 트리거.
  const [robotsRefresh, setRobotsRefresh] = useState(0);
  const robots = useAsyncData(getRobots, [] as RobotSummary[], [robotsRefresh]);
  const jobs = useAsyncData(getJobs, [] as JobRecipe[], []);
  // 현재 조정 중인 로봇 — URL 쿼리(?id) 우선, 없으면 robots 로드 후 첫 번째 ID로 갱신.
  const [robotId, setRobotId] = useState<string>(() => {
    const params = new URLSearchParams(location.search);
    return params.get('id') ?? '';
  });
  const [jointPositions, setJointPositions] = useState<Record<string, number[]>>({});
  const [jointCommandTargets, setJointCommandTargets] = useState<Record<string, number[]>>({});
  const [actualTcpPoseByRobotId, setActualTcpPoseByRobotId] = useState<Record<string, TcpPose>>({});
  const [tcpPose, setTcpPose] = useState<TcpPose>(ZERO_TCP_POSE);
  const [speed, setSpeed] = useState(100);
  const [activeTab, setActiveTab] = useState<ControlTab>('tcp');
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  // 점검 모드 토글 in-flight 가드 — 응답 전 연타로 중복 enter/exit 요청 차단.
  // (exit 두 번 → 두 번째는 이미 IDLE 이라 backend ROBOT_014 409.)
  const [isTogglingMaintenance, setIsTogglingMaintenance] = useState(false);
  // 복구(STOPPED/ERROR→IDLE) in-flight 가드 — 연타 중복 요청 차단.
  const [isRecovering, setIsRecovering] = useState(false);
  const [toast, setToast] = useState<{ kind: 'ok' | 'err' | 'info'; message: string } | null>(null);
  // Free Drive 활성 상태 — robotId 별 추적. WS 이벤트 + 토글/상태 조회로 갱신.
  const [freeDriveByRobotId, setFreeDriveByRobotId] = useState<Record<string, boolean>>({});
  // Free Drive 토글 in-flight 가드 — 응답 전 연타로 중복 enable/disable 차단.
  const [isTogglingFreeDrive, setIsTogglingFreeDrive] = useState(false);
  const [presets, setPresets] = useState<QuickActionPreset[]>([
    { id: 'home', label: 'Home', command: 'MOVE_HOME', description: '기본 홈 포즈로 이동', source: 'BUILTIN' },
    { id: 'pause', label: 'Pause', command: 'PAUSE', description: '현재 실행 일시정지', source: 'BUILTIN' },
    { id: 'resume', label: 'Resume', command: 'RESUME', description: '일시정지 후 재개', source: 'BUILTIN' },
  ]);

  function selectRobot(nextRobotId: string) {
    setRobotId(nextRobotId);
    const params = new URLSearchParams(location.search);
    params.set('id', nextRobotId);
    navigate({ pathname: location.pathname, search: `?${params.toString()}` }, { replace: true, state: location.state });
  }

  async function markRecipeAsSmartSkill(recipeId: string) {
    jobs.setData((items) => items.map((item) => (item.recipeId === recipeId ? { ...item, smartSkill: true } : item)));
    const target = jobs.data.find((item) => item.recipeId === recipeId);
    if (!target) return;
    try {
      await updateJob(recipeId, { ...target, smartSkill: true });
    } catch {
      // 백엔드 미지원 시 무시 — 로컬 상태만 갱신
    }
  }
  const selected = robots.data.find((robot) => robot.robotId === robotId) ?? robots.data[0];
  const actualJointPositions = jointPositions[robotId] ?? normalizeJointPositions(selected?.jointPositions);
  const commandJointPositions = jointCommandTargets[robotId] ?? actualJointPositions ?? DEFAULT_JOINT_POSITIONS;
  const viewerJointPositions = actualJointPositions ?? DEFAULT_JOINT_POSITIONS;
  const actualTcpPose = actualTcpPoseByRobotId[robotId];
  const tcpAxes = tcpKeys.map((key) => ({ key, label: key.toUpperCase(), value: formatAxisNumber(actualTcpPose?.[key]), delta: key.length === 1 ? 10 : 5, unit: key.length === 1 ? 'mm' : 'deg' }));
  const jointAxes = jointKeys.map((key, index) => {
    const value = actualJointPositions?.[index];
    return {
      key,
      label: key.toUpperCase(),
      value: value === undefined ? '--' : formatAxisNumber(toDegrees(value)),
      delta: 5,
      unit: 'deg',
    };
  });

  useEffect(() => {
    if (!accessToken || !robotId || shouldUseLocalSeedData()) return undefined;
    const ws = createRobotWs(`/ws/robots/${robotId}/status`, accessToken, (eventType, data) => {
      if (eventType !== 'robot.status.updated') return;
      const status = data as RobotStatusPayload;
      const next = normalizeJointPositions(status.jointPositions ?? status.joint_positions);
      if (next) setJointPositions((current) => ({ ...current, [robotId]: next }));
      const nextTcp = normalizeTcpPose(status.tcpPose ?? status.currentTcpPose ?? status.tcp_pose ?? status.current_tcp_pose);
      if (nextTcp) {
        setActualTcpPoseByRobotId((current) => ({ ...current, [robotId]: nextTcp }));
        setTcpPose(nextTcp);
      }
      if (status.operationStatus || status.connectionStatus) {
        robots.setData((items) => items.map((robot) => robot.robotId === robotId ? {
          ...robot,
          operationStatus: status.operationStatus ?? robot.operationStatus,
          mqttStatus: status.connectionStatus === 'CONNECTED' ? 'ONLINE' : status.connectionStatus === 'DISCONNECTED' ? 'OFFLINE' : robot.mqttStatus,
        } : robot));
      }
      if (typeof status.freeDriveActive === 'boolean') {
        setFreeDriveByRobotId((current) => ({ ...current, [robotId]: status.freeDriveActive! }));
      }
    });
    return () => { ws.close(); };
  }, [accessToken, robotId]);

  // robots 로드 후 robotId가 비어 있으면 첫 번째 실제 ID로 초기화.
  useEffect(() => {
    if (robotId || robots.data.length === 0) return;
    selectRobot(robots.data[0].robotId);
  }, [robots.data, robotId]);

  // 조정 대상 로봇이 바뀔 때마다 Free Drive 초기 상태 조회 — 페이지 진입 / 드롭다운 변경 모두 커버.
  useEffect(() => {
    if (!accessToken || !robotId || shouldUseLocalSeedData()) return;
    let cancelled = false;
    getFreeDriveStatus(robotId)
      .then((res) => {
        if (cancelled) return;
        setFreeDriveByRobotId((current) => ({ ...current, [robotId]: Boolean(res?.freeDriveActive) }));
      })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, [accessToken, robotId]);

  const isSimulated = selected?.connectionMode === 'SIMULATED';
  const isMaintenance = selected?.operationStatus === 'MAINTENANCE';
  // SIMULATED 로봇은 점검 모드 없이 조작 허용. REAL 로봇만 MAINTENANCE 게이트 적용.
  const controlsDisabled = !isSimulated && !isMaintenance;
  const disabledReason = '실 로봇은 점검 모드 진입 후 조작 가능';
  // 복구 가능 상태 — STOPPED/ERROR 만. (RUNNING=정지먼저 / MAINTENANCE=점검해제 / FAULT=고장해제 / IDLE=이미준비)
  const canRecover = !!selected
    && (selected.operationStatus === 'STOPPED' || selected.operationStatus === 'ERROR');

  async function command(commandName: string, payload: Record<string, unknown> = {}) {
    if (!selected || controlsDisabled) return;
    const requestParameters = { speed, ...payload };
    const commandKey = idempotencyKey();
    try {
      const response = await sendRobotCommand(selected.robotId, commandName, requestParameters, commandKey);
      console.info('[OmniKit][RobotCommand]', {
        robotId: selected.robotId,
        commandType: commandName,
        idempotencyKey: commandKey,
        requestParameters,
        backendDispatch: response.robotDispatch ?? null,
        response,
      });
      commandErrToastAt = 0; // 성공 시 가드 리셋
    } catch (err) {
      const now = Date.now();
      if (now - commandErrToastAt > 3000) {
        commandErrToastAt = now;
        setToast({ kind: 'err', message: apiErrorMessage(err, '조작 명령 실패') });
      }
    }
  }

  // jog — 전체 절대 pose 를 매 tick 전송 (변하지 않는 축도 그대로 포함, SSOT cmd/move_tcp·cmd/move_joint).
  // multiplier 는 항상 1 (AxisJogStack 가속 제거) — axis.delta 고정폭만 적용.
  function jogTcp(axis: AxisJogItem, direction: -1 | 1, multiplier = 1) {
    if (controlsDisabled) return;
    const delta = axis.delta * multiplier;
    const base = actualTcpPose ?? tcpPose;
    const axisKey = axis.key as keyof TcpPose;
    const next: TcpPose = { ...base, [axisKey]: Number(base[axisKey] ?? 0) + delta * direction };
    setTcpPose(next);
    void command('JOG_TCP', {
      posX: next.x, posY: next.y, posZ: next.z,
      rotX: next.rx, rotY: next.ry, rotZ: next.rz,
    });
  }

  function jogJoint(axis: AxisJogItem, direction: -1 | 1, multiplier = 1) {
    if (controlsDisabled) return;
    const index = jointKeys.indexOf(axis.key as typeof jointKeys[number]);
    if (index < 0) return;
    const deltaRad = (axis.delta * multiplier * direction * Math.PI) / 180; // ±360°(±2π) 클램프
    const limit = 2 * Math.PI;
    const next = [...commandJointPositions];
    next[index] = Math.max(-limit, Math.min(limit, next[index] + deltaRad));
    setJointCommandTargets((current) => ({ ...current, [robotId]: next }));
    // 전체 6축 절대값 deg 배열 (SSOT cmd/move_joint jointAngles)
    void command('JOG_JOINT', { jointAngles: next.map((r) => (r * 180) / Math.PI) });
  }

  async function toggleMaintenance() {
    if (!selected || isTogglingMaintenance) return;
    setIsTogglingMaintenance(true);
    const wantEnter = !isMaintenance;
    const robotId = selected.robotId;
    const wasFreeDriveOn = Boolean(freeDriveByRobotId[robotId]);
    const nextStatus: RobotSummary['operationStatus'] = wantEnter ? 'MAINTENANCE' : 'IDLE';
    robots.setData((items) => items.map((r) => (r.robotId === selected.robotId ? { ...r, operationStatus: nextStatus } : r)));
    // 점검 모드를 해제하면 Free Drive 는 어차피 사용 불가 — 백엔드도 자동 해제하지만,
    // 프론트에서 선제적으로 끄고 안내 토스트를 띄워야 토글이 즉시 OFF 로 보이고
    // 사용자가 "왜 갑자기 풀렸지?" 라고 혼란스러워하지 않는다.
    const autoDisableFreeDrive = !wantEnter && wasFreeDriveOn;
    try {
      if (autoDisableFreeDrive) {
        try {
          await setFreeDrive(robotId, false, idempotencyKey());
        } catch {
          // 이미 서버에서 해제됐다면 409 가 날 수 있음 — 무시하고 진행.
        }
        setFreeDriveByRobotId((current) => ({ ...current, [robotId]: false }));
      }
      await setMaintenance(selected.robotId, wantEnter, idempotencyKey());
      // 서버 권위 상태로 재동기화 — in-flight WS 메시지가 낙관적 갱신을 stale 값으로
      // 덮어써도 다음 틱이 없어 굳는 문제 방지.
      setRobotsRefresh((v) => v + 1);
      if (autoDisableFreeDrive) {
        setToast({ kind: 'info', message: '점검 모드 해제로 Free Drive 가 자동으로 해제되었습니다.' });
      }
    } catch (error) {
      // 실패 시 롤백 + 원인을 사용자 행동 문구로 안내
      robots.setData((items) => items.map((r) => (r.robotId === selected.robotId ? { ...r, operationStatus: selected.operationStatus } : r)));
      if (autoDisableFreeDrive) {
        // maintenance exit 가 실패했으면 Free Drive 도 원상 복구(권위 상태로 재동기화).
        try {
          const res = await getFreeDriveStatus(robotId);
          setFreeDriveByRobotId((current) => ({ ...current, [robotId]: Boolean(res?.freeDriveActive) }));
        } catch {
          setFreeDriveByRobotId((current) => ({ ...current, [robotId]: wasFreeDriveOn }));
        }
      }
      setToast({ kind: 'err', message: maintenanceErrorMessage(error, wantEnter) });
    } finally {
      setIsTogglingMaintenance(false);
    }
  }

  // 명시적 복구 — STOPPED/ERROR → IDLE. 점검모드 토글을 상태 리셋으로 우회하던 운영 대체.
  // (정상 완료는 JOB_COMPLETED 로 자동 IDLE 복귀가 정상 — 이 버튼은 중단·오류 후 비상구.)
  async function recover() {
    if (!selected || isRecovering || !canRecover) return;
    setIsRecovering(true);
    const prev = selected.operationStatus;
    const robotId = selected.robotId;
    robots.setData((items) => items.map((r) => (r.robotId === robotId ? { ...r, operationStatus: 'IDLE' } : r)));
    try {
      await recoverRobot(robotId, idempotencyKey());
      setRobotsRefresh((v) => v + 1);
      setToast({ kind: 'ok', message: '로봇을 IDLE 로 복구했습니다.' });
    } catch (err) {
      robots.setData((items) => items.map((r) => (r.robotId === robotId ? { ...r, operationStatus: prev } : r)));
      setToast({ kind: 'err', message: apiErrorMessage(err, '복구 실패') });
    } finally {
      setIsRecovering(false);
    }
  }

  // Free Drive on/off 토글 — 실 로봇은 점검 모드에서만 활성. 시뮬은 항상 활성.
  // 낙관적 갱신 후, 실패 시 stale previous 로 롤백하지 않고 권위 상태로 재동기화(self-heal).
  // (예: free-drive 가 서버에서 timeout 자동해제됐는데 프론트가 stale-ON → disable 이
  //  ROBOT_012 409 로 반복 실패하던 문제. 재동기화로 버튼이 실제 상태에 수렴.)
  async function toggleFreeDrive() {
    if (!selected || isTogglingFreeDrive) return;
    setIsTogglingFreeDrive(true);
    const robotId = selected.robotId;
    const previous = Boolean(freeDriveByRobotId[robotId]);
    const next = !previous;
    setFreeDriveByRobotId((current) => ({ ...current, [robotId]: next }));
    try {
      await setFreeDrive(robotId, next, idempotencyKey());
    } catch (err) {
      setToast({ kind: 'err', message: apiErrorMessage(err, 'Free Drive 전환 실패') });
      try {
        const res = await getFreeDriveStatus(robotId);
        setFreeDriveByRobotId((current) => ({ ...current, [robotId]: Boolean(res?.freeDriveActive) }));
      } catch {
        setFreeDriveByRobotId((current) => ({ ...current, [robotId]: previous }));
      }
    } finally {
      setIsTogglingFreeDrive(false);
    }
  }

  const freeDriveActive = selected ? Boolean(freeDriveByRobotId[selected.robotId]) : false;

  return (
    <section id="control">
      {waypointReturn?.returnTo && (
        <div className="maintenance-gate-banner waypoint-mode-banner" role="status">
          <span>📍 새 waypoint 생성 모드 — TCP 위치를 잡고 <strong>"현재 위치 저장"</strong>을 누르면 작업 운영 탭으로 자동 복귀합니다.</span>
        </div>
      )}
      <div className="control-grid">
        <article className="panel preview-panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">3D 뷰어</span>
              <h2 id="focusRobotTitle">로봇 워크셀</h2>
            </div>
            <div className="panel-head-actions">
              {/* 현재 조정 중인 로봇 선택 — 변경 시 jointPositions/WS 구독이 갱신됨. */}
              <label className="control-robot-select" title="현재 조정 중인 로봇">
                <span className="frame-eyebrow">조정 대상</span>
                <select
                  value={robotId}
                  onChange={(event) => selectRobot(event.target.value)}
                  disabled={!robots.data.length}
                >
                  {robots.data.map((robot) => (
                    <option key={robot.robotId} value={robot.robotId}>
                      {robot.name}{robot.modelName ? ` · ${robot.modelName}` : ''}
                    </option>
                  ))}
                </select>
              </label>
              <button className={`ghost-btn small voice-btn ${voiceEnabled ? 'active' : ''}`} id="voiceBtn" type="button" onClick={() => setVoiceEnabled(!voiceEnabled)}><Mic size={14} /> 음성</button>
              <button
                className={`ghost-btn small maintenance-toggle-btn${isMaintenance ? ' is-active' : ''}`}
                id="controlMaintenanceBtn"
                type="button"
                disabled={!selected || isTogglingMaintenance}
                onClick={() => { void toggleMaintenance(); }}
                title={isMaintenance ? '점검 모드 해제' : '점검 모드 진입 — 조작을 활성화하려면 클릭'}
              >
                🛠 {isTogglingMaintenance ? '처리 중…' : isMaintenance ? '점검 모드 해제' : '점검 모드 진입'}
              </button>
              <button
                className="ghost-btn small recover-btn"
                id="controlRecoverBtn"
                type="button"
                disabled={!canRecover || isRecovering}
                onClick={() => { void recover(); }}
                title={canRecover
                  ? 'STOPPED/ERROR → IDLE 복구 (점검모드 토글 우회 불필요)'
                  : '복구는 STOPPED 또는 ERROR 상태에서만 가능'}
              >
                🔧 {isRecovering ? '복구 중…' : '복구'}
              </button>
              {/* Free Drive on/off — 실 로봇은 점검 모드 진입 후 사용. 시뮬은 항상 사용 가능. */}
              <button
                className={`ghost-btn small free-drive-toggle-btn${freeDriveActive ? ' is-active' : ''}`}
                id="controlFreeDriveBtn"
                type="button"
                disabled={!selected || controlsDisabled || isTogglingFreeDrive}
                onClick={() => { void toggleFreeDrive(); }}
                title={controlsDisabled
                  ? '점검 모드 진입 후 사용 가능'
                  : (freeDriveActive ? 'Free Drive 해제' : 'Free Drive 활성 — 수동으로 로봇을 자유롭게 움직일 수 있음')}
              >
                ✋ {freeDriveActive ? 'Free Drive ON' : 'Free Drive OFF'}
              </button>
              <SpeedPill value={speed} onChange={setSpeed} idPrefix="control" />
              <span className="status-pill" id="focusModeBadge">{selected?.connectionMode === 'REAL' ? '실 로봇' : '시뮬'}</span>
              {selected && (
                <span className={`status-pill ${isMaintenance ? 'warn' : isSimulated ? 'success' : 'info'}`}>
                  {isMaintenance ? '점검 모드' : isSimulated ? '시뮬 · 자유 조작' : operationStatusLabel(selected.operationStatus)}
                </span>
              )}
            </div>
          </div>
          <div className="robot-stage">
            <Canvas camera={{ position: [1.5, 1, 1.5], fov: 50 }} shadows>
              <ambientLight intensity={2.0} />
              <hemisphereLight args={['#ffffff', '#888888', 0.8]} />
              <directionalLight position={[3, 5, 2]} intensity={2.5} castShadow />
              <directionalLight position={[-3, 4, -2]} intensity={1.0} />
              <gridHelper args={[2, 20, 'silver', 'gainsboro']} />
              <UrdfRobot url="/models/ur5/ur5.urdf" jointPositions={viewerJointPositions} />
              <OrbitControls enablePan enableZoom enableRotate target={[0, 0.4, 0]} />
            </Canvas>
          </div>
        </article>
        <article className="panel control-panel-tabbed">
          <div className="control-tabs" role="tablist">
            <button type="button" className={`control-tab ${activeTab === 'tcp' ? 'active' : ''}`} data-control-tab="tcp" onClick={() => setActiveTab('tcp')}>TCP</button>
            <button type="button" className={`control-tab ${activeTab === 'joint' ? 'active' : ''}`} data-control-tab="joint" onClick={() => setActiveTab('joint')}>조인트</button>
            <button type="button" className={`control-tab ${activeTab === 'quick' ? 'active' : ''}`} data-control-tab="quick" onClick={() => setActiveTab('quick')}>빠른 실행</button>
          </div>
          {controlsDisabled && (
            <div className="maintenance-gate-banner" role="status">
              <span>🔒 실 로봇 조작이 잠겨 있습니다. 점검 모드 진입 후 사용하세요.</span>
              <button className="primary-btn small" type="button" disabled={!selected || isTogglingMaintenance} onClick={() => { void toggleMaintenance(); }}>🛠 {isTogglingMaintenance ? '처리 중…' : '점검 모드 진입'}</button>
            </div>
          )}
          <div className={`control-tab-pane ${activeTab === 'tcp' ? 'active' : ''}`} data-tab-pane="tcp">
            <div className="tcp-tab-head">
              <label className="tcp-frame-select"><span className="frame-eyebrow">좌표계</span>
                <select id="tcpFrameSelect" defaultValue="BASE"><option value="BASE">BASE</option><option value="TOOL">TOOL</option></select>
              </label>
            </div>
            <AxisJogStack axes={tcpAxes} onJog={jogTcp} disabled={controlsDisabled} disabledReason={disabledReason} />
          </div>
          <div className={`control-tab-pane ${activeTab === 'joint' ? 'active' : ''}`} data-tab-pane="joint">
            <div className="tcp-tab-head" aria-hidden="true" />
            <AxisJogStack id="jointControlGrid" axes={jointAxes} onJog={jogJoint} disabled={controlsDisabled} disabledReason={disabledReason} />
          </div>
          <div className={`control-tab-pane ${activeTab === 'quick' ? 'active' : ''}`} data-tab-pane="quick">
            <QuickActionGrid
              presets={presets}
              onChange={setPresets}
              onRun={async (preset) => { await command(preset.command); setRobotsRefresh((v) => v + 1); }}
              tcpPose={actualTcpPose}
              onSaveWaypoint={async (pose, name) => {
                let wp;
                try {
                  wp = await createWaypoint({
                    name,
                    posX: Number(pose.x ?? 0),
                    posY: Number(pose.y ?? 0),
                    posZ: Number(pose.z ?? 0),
                    rotX: Number(pose.rx ?? 0),
                    rotY: Number(pose.ry ?? 0),
                    rotZ: Number(pose.rz ?? 0),
                  });
                } catch (err) {
                  console.error('createWaypoint failed', err);
                  // QuickActionGrid 토스트가 err.message 를 보여주도록 다시 던진다.
                  throw err;
                }
                // 작업 운영 탭에서 "새 waypoint 생성" 으로 들어왔다면 새 waypoint 를 가지고 복귀.
                if (waypointReturn?.returnTo) {
                  navigate(waypointReturn.returnTo, {
                    state: { newWaypoint: wp, forStepId: waypointReturn.returnStepId, restoreRecipeId: (waypointReturn as { restoreRecipeId?: string }).restoreRecipeId },
                    replace: true,
                  });
                }
              }}
              recipes={jobs.data}
              onMarkSmartSkill={markRecipeAsSmartSkill}
              disabled={controlsDisabled}
            />
          </div>
        </article>
      </div>
      <Toast
        open={!!toast}
        kind={toast?.kind ?? 'info'}
        message={toast?.message ?? ''}
        onDismiss={() => setToast(null)}
      />
      <LlmChatSticker robotId={robotId} accessToken={accessToken} />
    </section>
  );
}

export function ExecutionsPage() {
  const { accessToken } = useAuth();
  const [version, setVersion] = useState(0);
  const executions = useAsyncData(getExecutions, [] as ExecutionSummary[], [version]);
  const [selectedId, setSelectedId] = useState('');
  const [stepLogs, setStepLogs] = useState<StepLog[]>([]);
  const [statusFilter, setStatusFilter] = useState('전체');
  const [search, setSearch] = useState('');

  useEffect(() => {
    if (!accessToken || shouldUseLocalSeedData()) return undefined;
    const ws = createRobotWs('/ws/robots/status', accessToken, (eventType) => {
      if (eventType === 'robot.status.updated') setVersion((v) => v + 1);
    });
    return () => ws.close();
  }, [accessToken]);

  useEffect(() => {
    if (!selectedId || shouldUseLocalSeedData()) { setStepLogs([]); return; }
    getExecutionDetail(selectedId).then(({ stepLogs: logs }) => setStepLogs(logs)).catch(() => setStepLogs([]));
  }, [selectedId]);

  const selected = executions.data.find((item) => item.executionId === selectedId);
  const filtered = executions.data.filter((item) => {
    const statusMatches = statusFilter === '전체' || item.status === statusFilter;
    const searchMatches = !search || item.recipeName.includes(search);
    return statusMatches && searchMatches;
  });

  return (
    <section id="history">
      <article className="panel">
        <span className="eyebrow">조회 필터</span>
        <h2>작업 이력</h2>
        <div className="filter-row">
          <label>시작일<input id="histStart" type="date" /></label>
          <label>종료일<input id="histEnd" type="date" /></label>
          <label>그룹<select id="histGroup"><option>전체</option></select></label>
          <label>로봇<select id="histRobot"><option>전체</option></select></label>
          <label>상태<select id="histStatus" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option>전체</option><option>SUCCESS</option><option>FAILED</option><option>STOPPED</option><option>RUNNING</option></select></label>
          <label>작업명 검색<input id="histSearch" value={search} onChange={(event: ChangeEvent<HTMLInputElement>) => setSearch(event.target.value)} /></label>
          <button className="ghost-btn small" id="histResetBtn" type="button" onClick={() => { setStatusFilter('전체'); setSearch(''); }}>기간 초기화</button>
        </div>
      </article>
      <div className="history-grid">
        <article className="panel history-list-panel">
          <span className="eyebrow">이력 목록</span>
          <h2>실행 기록</h2>
          <div className="table-scroll">
            <table className="history-table">
              <thead><tr><th>시작</th><th>로봇</th><th>작업</th><th>상태</th><th>소요</th></tr></thead>
              <tbody id="historyRows">
                {filtered.map((item) => (
                  <tr key={item.executionId} onClick={() => setSelectedId(item.executionId)}>
                    <td>{formatDate(item.startedAt)}</td>
                    <td>{item.robotName}</td>
                    <td>{item.recipeName}</td>
                    <td><StatusPill variant={executionVariant(item.status)}>{item.status}</StatusPill></td>
                    <td>{durationText(item)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
        <article className="panel history-detail-panel">
          <span className="eyebrow">상세 로그</span>
          <h2 id="historyDetailTitle">{selected ? `${selected.recipeName} (${selected.robotName})` : '선택된 실행 없음'}</h2>
          <ol className="step-detail" id="historyStepDetail">
            {!selected
              ? <li>왼쪽 이력 목록에서 실행을 선택하세요.</li>
              : stepLogs.length > 0
                ? stepLogs.map((log) => (
                    <li key={log.stepLogId}>
                      <StatusPill variant={log.severity === 'ERROR' ? 'danger' : log.severity === 'WARN' ? 'warn' : 'info'}>{log.title}</StatusPill>
                      {' '}{formatDate(log.createdAt)}{log.content ? ` — ${log.content}` : ''}
                    </li>
                  ))
                : <>
                    <li>{selected.recipeName} 요청 수신</li>
                    <li>{selected.robotName} 상태 검증</li>
                    <li>{selected.status} 결과 기록</li>
                  </>}
          </ol>
        </article>
      </div>
    </section>
  );
}

type WorkspacePhase = 1 | 2;

export function JobsWorkspacePage() {
  const { user } = useAuth();
  const jobs = useAsyncData(getJobs, [] as JobRecipe[], []);
  const robots = useAsyncData(getRobots, [] as RobotSummary[], []);
  const robotRecipes = useAsyncData(getRobotRecipes, [] as RobotRecipe[], []);
  const waypoints = useAsyncData<Waypoint[]>(getWaypoints, [], []);
  const groups = useAsyncData<SiteGroup[]>(
    () => (user?.siteId ? getSiteGroups(user.siteId) : Promise.resolve([] as SiteGroup[])),
    [] as SiteGroup[],
    [user?.siteId],
  );

  const [selectedRecipeId, setSelectedRecipeId] = useState<string | null>(null);
  // draft = 카드 클릭 시 cloneJob 으로 만든 로컬 사본. 상세 필드는 draft 만 갱신하고
  // 명시적 "작업 저장" 버튼을 눌러야 updateJob 으로 DB 반영. isDirty 로 미저장 표시.
  const [draft, setDraft] = useState<JobRecipe | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [groupFilter, setGroupFilter] = useState<string>('ALL');
  const [robotFilter, setRobotFilter] = useState<string>('ALL');
  const [executionRobotId, setExecutionRobotId] = useState<string>('');
  const [repeatCount, setRepeatCount] = useState(1);
  const [runDialog, setRunDialog] = useState(false);
  const [deleteDialog, setDeleteDialog] = useState(false);
  const [assignDialog, setAssignDialog] = useState(false);
  const [createDialog, setCreateDialog] = useState(false);
  const [toast, setToast] = useState<{ kind: 'ok' | 'err' | 'info'; message: string } | null>(null);
  // 점검 모드 토글 in-flight 가드 — 응답 전 연타로 중복 enter/exit 요청 차단.
  const [isTogglingMaintenance, setIsTogglingMaintenance] = useState(false);

  const phase: WorkspacePhase = !selectedRecipeId ? 1 : 2;

  const recipeRobotIds = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const rr of robotRecipes.data) {
      const list = map.get(rr.recipeId) ?? [];
      list.push(rr.robotId);
      map.set(rr.recipeId, list);
    }
    return map;
  }, [robotRecipes.data]);

  const robotsById = useMemo(() => {
    const map = new Map<string, RobotSummary>();
    for (const robot of robots.data) map.set(robot.robotId, robot);
    return map;
  }, [robots.data]);

  const filteredJobs = useMemo(() => {
    return jobs.data.filter((job) => {
      const mapped = recipeRobotIds.get(job.recipeId) ?? [];
      if (robotFilter === 'UNASSIGNED') {
        if (mapped.length > 0) return false;
      } else if (robotFilter !== 'ALL') {
        if (!mapped.includes(robotFilter)) return false;
      }
      if (groupFilter !== 'ALL') {
        const mappedGroups = mapped.map((id) => robotsById.get(id)?.groupId).filter(Boolean);
        if (!mappedGroups.includes(groupFilter)) return false;
      }
      return true;
    });
  }, [jobs.data, recipeRobotIds, robotsById, robotFilter, groupFilter]);

  // 선택 레시피가 바뀔 때 draft 초기화 + 미저장 플래그 리셋.
  // backend `GET /recipes` 는 summary 만 주고 steps 는 비어 있음 → 카드 클릭 시 detail fetch 로 전체 필드를 로드함.
  useEffect(() => {
    if (!selectedRecipeId) {
      setDraft(null);
      setIsDirty(false);
      return;
    }
    // local- 신규는 아직 DB 에 없으므로 jobs.data 에서 직접.
    if (selectedRecipeId.startsWith('local-')) {
      const base = jobs.data.find((job) => job.recipeId === selectedRecipeId);
      if (base) {
        setDraft(cloneJob(base));
        setIsDirty(false);
      }
      return;
    }
    // 그 외는 backend 에서 단계 포함 detail 을 fetch.
    let cancelled = false;
    getJob(selectedRecipeId)
      .then((next) => {
        if (cancelled) return;
        setDraft(cloneJob(next));
        setIsDirty(false);
      })
      .catch(() => {
        if (cancelled) return;
        const base = jobs.data.find((job) => job.recipeId === selectedRecipeId);
        if (base) {
          setDraft(cloneJob(base));
          setIsDirty(false);
        }
      });
    return () => { cancelled = true; };
  }, [selectedRecipeId]);

  const recipeType = normalizeRecipeType(draft?.recipeType);
  const validationMessage = draft ? getRecipeValidationMessage(draft, recipeType) : null;

  const waypointOptions = useMemo(
    () => [...waypoints.data].sort((a, b) => a.name.localeCompare(b.name, 'ko-KR')),
    [waypoints.data],
  );

  const assignedRobots = useMemo(() => {
    if (!draft) return [] as RobotSummary[];
    const ids = recipeRobotIds.get(draft.recipeId) ?? [];
    return ids.map((id) => robotsById.get(id)).filter(Boolean) as RobotSummary[];
  }, [draft, recipeRobotIds, robotsById]);

  useEffect(() => {
    if (!draft) {
      setExecutionRobotId('');
      return;
    }
    setExecutionRobotId((current) => {
      if (current && assignedRobots.some((robot) => robot.robotId === current)) return current;
      return assignedRobots[0]?.robotId ?? '';
    });
  }, [draft?.recipeId, assignedRobots]);

  const executionRobot = robotsById.get(executionRobotId);
  const isSimulated = executionRobot?.connectionMode === 'SIMULATED';
  const isMaintenance = executionRobot?.operationStatus === 'MAINTENANCE';
  const requiresMaintenance = !!executionRobot && !isSimulated && !isMaintenance;
  const canRun = !!draft && !!executionRobot && (isSimulated || isMaintenance);

  function updateDraft(patch: Partial<JobRecipe>) {
    if (!draft) return;
    setDraft({ ...draft, ...patch });
    setIsDirty(true);
  }

  function updateRecipeType(nextType: RecipeTypeChoice) {
    if (!draft) return;
    const patch: Partial<JobRecipe> = {
      recipeType: nextType,
      motionType: nextType === 'move' ? (draft.motionType ?? 'MOVEL') : undefined,
    };
    if (nextType === 'pickNplace') {
      patch.approachOffsetZ = draft.approachOffsetZ ?? 50;
      patch.gripWidth = draft.gripWidth ?? 30;
      patch.releaseWidth = draft.releaseWidth ?? 70;
      patch.gripForce = draft.gripForce ?? 40;
    }
    updateDraft(patch);
  }

  function updateNumberField(field: 'approachOffsetZ' | 'gripWidth' | 'releaseWidth' | 'gripForce', value: string) {
    updateDraft({ [field]: value === '' ? undefined : Number(value) } as Partial<JobRecipe>);
  }

  async function toggleMaintenance() {
    if (!executionRobot || isTogglingMaintenance) return;
    setIsTogglingMaintenance(true);
    const enter = !isMaintenance;
    const prevStatus = executionRobot.operationStatus;
    const nextStatus: RobotSummary['operationStatus'] = enter ? 'MAINTENANCE' : 'IDLE';
    robots.setData((items) => items.map((robot) => (robot.robotId === executionRobot.robotId ? { ...robot, operationStatus: nextStatus } : robot)));
    try {
      await setMaintenance(executionRobot.robotId, enter, idempotencyKey());
    } catch (error) {
      robots.setData((items) => items.map((robot) => (robot.robotId === executionRobot.robotId ? { ...robot, operationStatus: prevStatus } : robot)));
      setToast({ kind: 'err', message: maintenanceErrorMessage(error, enter) });
    } finally {
      setIsTogglingMaintenance(false);
    }
  }

  function createLocalJob(recipeType: RecipeTypeChoice) {
    const isPickNplace = recipeType === 'pickNplace';
    const next: JobRecipe = {
      recipeId: `local-${idempotencyKey()}`,
      name: makeNewRecipeName(jobs.data),
      description: '',
      status: 'DRAFT',
      editorMode: 'SEQUENTIAL',
      steps: [],
      recipeType,
      motionType: recipeType === 'move' ? 'MOVEL' : undefined,
      approachOffsetZ: isPickNplace ? 50 : undefined,
      gripWidth: isPickNplace ? 30 : undefined,
      releaseWidth: isPickNplace ? 70 : undefined,
      gripForce: isPickNplace ? 40 : undefined,
      updatedAt: new Date().toISOString(),
    };
    // jobs.data 에는 임시로 prepend — 카드 그리드에 즉시 노출. 실제 DB 반영은 saveRecipe 에서.
    jobs.setData((items) => [next, ...items]);
    setSelectedRecipeId(next.recipeId);
    setDraft(cloneJob(next));
    setIsDirty(true);
    setCreateDialog(false);
  }

  async function saveRecipe() {
    if (!draft) return;
    if (validationMessage) {
      setToast({ kind: 'err', message: validationMessage });
      return;
    }
    const isLocal = draft.recipeId.startsWith('local-');

    // 기존 레시피 수정은 원본을 유지하고 새 recipe(copy_from)로 저장한다.
    // 사용자가 이름을 안 바꿨다면 보기 쉬운 suffix를 미리 붙이고, 최종 중복 보정은 backend가 처리한다.
    let workingDraft = isLocal && isDefaultNewRecipeName(draft.name)
      ? { ...draft, name: makeNewRecipeName(jobs.data) }
      : draft;
    let revisionSaved = !isLocal;
    if (!isLocal) {
      const baseline = jobs.data.find((j) => j.recipeId === draft.recipeId);
      if (baseline && baseline.name === draft.name) {
        const stamp = new Date().toLocaleString('ko-KR', {
          month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
        });
        workingDraft = { ...draft, name: `${draft.name} (편집본 ${stamp})` };
      }
    }

    try {
      const next = isLocal
        ? await saveJob(workingDraft)
        : await updateJob(workingDraft.recipeId, workingDraft);
      jobs.setData((items) => {
        if (isLocal) {
          const withoutDraft = items.filter((job) => job.recipeId !== draft.recipeId && job.recipeId !== next.recipeId);
          return [next, ...withoutDraft];
        }

        const found = items.some((job) => job.recipeId === draft.recipeId);
        if (!found) return [next, ...items];
        // 수정 저장은 backend 가 새 recipe_id 발급 → 기존 행 유지 + 새 행 prepend.
        if (revisionSaved || next.recipeId !== draft.recipeId) {
          return [next, ...items];
        }
        return items.map((job) => (job.recipeId === draft.recipeId ? next : job));
      });
      setSelectedRecipeId(next.recipeId);
      setDraft(cloneJob(next));
      setIsDirty(false);
      setToast({
        kind: 'ok',
        message: revisionSaved
          ? `${next.name} 으로 수정본 저장 (원본은 그대로 보존)`
          : `${next.name} 저장 완료`,
      });
    } catch (error) {
      const message = apiErrorMessage(error, '작업 저장 실패');
      setToast({ kind: 'err', message });
    }
  }

  async function executeJob() {
    if (!draft || !executionRobot) return;
    await runJob({ recipeId: draft.recipeId, robotId: executionRobot.robotId, repeatCount }, idempotencyKey()).catch(() => undefined);
  }

  async function deleteRecipe() {
    if (!draft) return;
    // local- prefix 는 DB 미반영(아직 저장 안 된 신규) — backend 호출 생략하고 로컬에서만 제거.
    if (!draft.recipeId.startsWith('local-')) {
      await deleteJob(draft.recipeId).catch(() => undefined);
    }
    jobs.setData((items) => items.filter((job) => job.recipeId !== draft.recipeId));
    setSelectedRecipeId(null);
  }

  async function handleAssign(robotId: string) {
    if (!draft || draft.recipeId.startsWith('local-')) {
      setToast({ kind: 'err', message: '저장되지 않은 작업은 로봇 할당 불가. 먼저 작업을 저장하세요.' });
      return;
    }
    try {
      const next = await assignRobotRecipe({ robotId, recipeId: draft.recipeId });
      robotRecipes.setData((prev) => {
        const exists = prev.some((rr) => rr.robotRecipeId === next.robotRecipeId);
        return exists ? prev.map((rr) => (rr.robotRecipeId === next.robotRecipeId ? next : rr)) : [next, ...prev];
      });
      const robotName = robotsById.get(robotId)?.name ?? robotId;
      setAssignDialog(false);
      setToast({ kind: 'ok', message: `${robotName} 에 ${draft.name} 할당 완료` });
    } catch (err) {
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '로봇 할당 실패' });
    }
  }

  return (
    <section id="jobs-workspace" className={`jobs-workspace phase-${phase}`}>
      <article className="panel jobs-workspace-list">
        <div className="panel-head">
          <div>
            <span className="eyebrow">작업 운영 · 사이트 카드</span>
            <h2>저장된 작업</h2>
          </div>
          <div className="job-list-tools">
            <label className="job-filter">
              <span>그룹</span>
              <select value={groupFilter} onChange={(event) => setGroupFilter(event.target.value)}>
                <option value="ALL">전체</option>
                {groups.data.map((group) => (
                  <option key={group.groupId} value={group.groupId}>{group.name}</option>
                ))}
              </select>
            </label>
            <label className="job-filter">
              <span>로봇</span>
              <select value={robotFilter} onChange={(event) => setRobotFilter(event.target.value)}>
                <option value="ALL">전체</option>
                <option value="UNASSIGNED">미할당</option>
                {robots.data.map((robot) => (
                  <option key={robot.robotId} value={robot.robotId}>{robot.name}</option>
                ))}
              </select>
            </label>
            <div className="count-row">
              <span className="job-list-count">{filteredJobs.length}건</span>
              <button className="ghost-btn small" type="button" onClick={() => setCreateDialog(true)}>
                <Plus size={14} aria-hidden="true" /> 새 작업
              </button>
            </div>
          </div>
        </div>
        <div className="jobs-card-grid">
          {filteredJobs.map((job) => (
            <JobCard
              key={job.recipeId}
              job={job}
              assignedRobots={(recipeRobotIds.get(job.recipeId) ?? []).map((id) => robotsById.get(id)?.name ?? id)}
              isActive={job.recipeId === selectedRecipeId}
              onSelect={() => setSelectedRecipeId(job.recipeId === selectedRecipeId ? null : job.recipeId)}
            />
          ))}
          {!filteredJobs.length && <p className="panel-note">조건에 맞는 작업이 없습니다.</p>}
        </div>
      </article>

      {phase >= 2 && draft && (
        <article className="panel jobs-workspace-steps">
          <div className="panel-head">
            <div>
              <span className="eyebrow">작업 상세{isDirty ? ' · 미저장' : ''}</span>
              <h2>{draft.name}</h2>
            </div>
            <button
              className="step-command-close"
              type="button"
              aria-label="작업 선택 해제"
              onClick={() => { setSelectedRecipeId(null); }}
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
          <div className="workspace-run-bar">
            <label className="run-robot-label">
              <span className="eyebrow small">실행 로봇</span>
              <select value={executionRobotId} onChange={(event) => setExecutionRobotId(event.target.value)}>
                <option value="">{assignedRobots.length ? '로봇 선택' : '할당된 로봇 없음'}</option>
                {assignedRobots.map((robot) => (
                  <option key={robot.robotId} value={robot.robotId}>{robot.name} · {operationStatusLabel(robot.operationStatus)}</option>
                ))}
              </select>
            </label>
            <label className="run-count-label">
              <span className="eyebrow small">반복</span>
              <input type="number" min={1} value={repeatCount} onChange={(event) => setRepeatCount(Math.max(1, Number(event.target.value)))} />
            </label>
            <button
              className={`ghost-btn small maintenance-toggle-btn${isMaintenance ? ' is-active' : ''}`}
              type="button"
              disabled={!executionRobot || isTogglingMaintenance}
              onClick={() => { void toggleMaintenance(); }}
              title={isMaintenance ? '점검 모드 해제' : '점검 모드 진입 — 실 로봇 실행 전 필수'}
            >
              🛠 {isTogglingMaintenance ? '처리 중…' : isMaintenance ? '점검 모드 해제' : '점검 모드 진입'}
            </button>
            <button
              className="primary-btn"
              type="button"
              disabled={!canRun}
              onClick={() => setRunDialog(true)}
            >
              <Play size={14} aria-hidden="true" /> 실행
            </button>
            <button
              className="ghost-btn small workspace-save-btn"
              type="button"
              disabled={!isDirty || !!validationMessage}
              onClick={() => { void saveRecipe(); }}
              title={validationMessage ?? (isDirty ? '작업 상세를 DB에 반영' : '변경된 내용 없음')}
            >
              <Save size={14} aria-hidden="true" /> 작업 저장
            </button>
            <button
              className="ghost-btn small"
              type="button"
              onClick={() => setAssignDialog(true)}
              title="이 작업을 실행할 로봇 할당"
            >
              <Bot size={14} aria-hidden="true" /> 로봇 할당
            </button>
            <button
              className="ghost-btn small danger workspace-delete-btn"
              type="button"
              onClick={() => setDeleteDialog(true)}
              title="이 작업을 삭제합니다 (백엔드에서 ARCHIVED 처리)"
            >
              <Trash2 size={14} aria-hidden="true" /> 작업 삭제
            </button>
          </div>
          {requiresMaintenance && (
            <p className="panel-note workspace-gate-note">🔒 실 로봇 실행은 점검 모드 진입 후 가능합니다.</p>
          )}
          {validationMessage && (
            <p className="panel-note workspace-required-note">필수 입력: {validationMessage}</p>
          )}
          <div className="workspace-detail-form">
            <section className="workspace-form-section">
              <div className="workspace-field-grid">
                <label className="workspace-field">
                  <span>작업명 <b aria-hidden="true">*</b></span>
                  <input
                    value={draft.name}
                    required
                    onChange={(event: ChangeEvent<HTMLInputElement>) => updateDraft({ name: event.target.value })}
                  />
                </label>
                <label className="workspace-field">
                  <span>레시피 타입 <b aria-hidden="true">*</b></span>
                  <select value={recipeType} required onChange={(event) => updateRecipeType(event.target.value as RecipeTypeChoice)}>
                    <option value="move">move</option>
                    <option value="pickNplace">pickNplace</option>
                  </select>
                </label>
                <label className="workspace-field workspace-wide-field">
                  <span>설명</span>
                  <textarea
                    rows={3}
                    value={draft.description ?? ''}
                    onChange={(event: ChangeEvent<HTMLTextAreaElement>) => updateDraft({ description: event.target.value })}
                  />
                </label>
              </div>
            </section>

            {recipeType === 'move' ? (
              <section className="workspace-form-section">
                <div className="workspace-section-head">
                  <strong>Move 설정</strong>
                  <small>이동방식과 이동할 목표 위치를 지정합니다.</small>
                </div>
                <div className="workspace-field-grid">
                  <div className="workspace-field">
                    <span>이동방식 <b aria-hidden="true">*</b></span>
                    <button
                      className="workspace-motion-toggle"
                      type="button"
                      onClick={() => updateDraft({ motionType: (draft.motionType ?? 'MOVEL') === 'MOVEL' ? 'MOVEJ' : 'MOVEL' })}
                      aria-label="이동방식 전환"
                    >
                      {draft.motionType ?? 'MOVEL'}
                    </button>
                  </div>
                  <WaypointSelect
                    label="목표 위치"
                    value={draft.target}
                    waypoints={waypointOptions}
                    required
                    showId={false}
                    onChange={(value) => updateDraft({ target: value })}
                  />
                </div>
              </section>
            ) : (
              <section className="workspace-form-section">
                <div className="workspace-section-head">
                  <strong>pickNplace 설정</strong>
                  <small>위치값은 waypoint로 저장하고, home 미입력 시 기본값(default)을 사용합니다.</small>
                </div>
                <div className="workspace-field-grid">
                  <NumberWithUnit
                    label="여유높이"
                    unit="mm"
                    value={draft.approachOffsetZ}
                    required
                    onChange={(value) => updateNumberField('approachOffsetZ', value)}
                  />
                  <NumberWithUnit
                    label="잡을 폭"
                    unit="mm"
                    value={draft.gripWidth}
                    required
                    onChange={(value) => updateNumberField('gripWidth', value)}
                  />
                  <NumberWithUnit
                    label="놓을 폭"
                    unit="mm"
                    value={draft.releaseWidth}
                    required
                    onChange={(value) => updateNumberField('releaseWidth', value)}
                  />
                  <NumberWithUnit
                    label="잡는 힘"
                    unit="N"
                    value={draft.gripForce}
                    required
                    onChange={(value) => updateNumberField('gripForce', value)}
                  />
                  <WaypointSelect
                    label="집을 위치"
                    value={draft.source}
                    waypoints={waypointOptions}
                    required
                    showId={false}
                    onChange={(value) => updateDraft({ source: value })}
                  />
                  <WaypointSelect
                    label="놓을 위치"
                    value={draft.target}
                    waypoints={waypointOptions}
                    required
                    showId={false}
                    onChange={(value) => updateDraft({ target: value })}
                  />
                  <WaypointSelect
                    label="기본 위치 home"
                    value={draft.home}
                    waypoints={waypointOptions}
                    emptyLabel="default"
                    onChange={(value) => updateDraft({ home: value })}
                  />
                </div>
              </section>
            )}
          </div>
        </article>
      )}

      <ActionDialog
        open={runDialog}
        title={`${draft?.name ?? '작업'} 실행`}
        description={`${executionRobot?.name ?? '-'} · 반복 ${repeatCount}회. 시작 전 작업 영역을 확인하세요.${isDirty ? ' 미저장 변경분은 이번 실행에 반영되지 않습니다.' : ''}`}
        confirmLabel="실행"
        reasonLabel="실행 메모"
        danger
        onCancel={() => setRunDialog(false)}
        onConfirm={async () => {
          await executeJob();
          setRunDialog(false);
        }}
      />

      <ActionDialog
        open={deleteDialog}
        title={`${draft?.name ?? '작업'} 삭제`}
        description="작업이 ARCHIVED 상태로 비활성화됩니다. 실행 이력과 매핑은 보존되지만 작업 운영 목록에서 더 이상 보이지 않습니다."
        confirmText="DELETE_RECIPE"
        confirmLabel="삭제"
        reasonLabel="삭제 사유"
        danger
        onCancel={() => setDeleteDialog(false)}
        onConfirm={async () => {
          await deleteRecipe();
          setDeleteDialog(false);
        }}
      />

      <RobotAssignModal
        open={assignDialog}
        recipeName={draft?.name ?? ''}
        groups={groups.data}
        robots={robots.data}
        alreadyAssignedRobotIds={draft ? (recipeRobotIds.get(draft.recipeId) ?? []) : []}
        onCancel={() => setAssignDialog(false)}
        onConfirm={(robotId) => { void handleAssign(robotId); }}
      />

      <RecipeTypeCreateModal
        open={createDialog}
        onCancel={() => setCreateDialog(false)}
        onSelect={createLocalJob}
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

/* ============================================================
 * RobotsListPage — 카드 그리드 (5×4) + 클릭 시 우측 상세 (waypoint 탭과 동일 phase 패턴)
 *   + admin 시뮬 로봇 추가 / soft delete
 * ============================================================ */
export function RobotsListPage() {
  const { user } = useAuth();
  const location = useLocation();
  const robots = useAsyncData(getRobots, [] as RobotSummary[], []);
  const groups = useAsyncData<SiteGroup[]>(
    () => (user?.siteId ? getSiteGroups(user.siteId) : Promise.resolve([] as SiteGroup[])),
    [] as SiteGroup[],
    [user?.siteId],
  );
  const models = useAsyncData<RobotModel[]>(getRobotModels, [], []);
  // 진입 시 ?id=<robotId> 쿼리가 있으면 자동 선택 — 대시보드 카드 → 빠른 상세 이동용.
  const [selectedId, setSelectedId] = useState<string | null>(() => {
    const params = new URLSearchParams(location.search);
    return params.get('id');
  });
  const [createDialog, setCreateDialog] = useState(false);
  const [deleteDialog, setDeleteDialog] = useState(false);
  // 그룹/이름/운영상태 인라인 편집용 draft 와 편집 모드 상태.
  // MQTT 토픽은 시스템 자동 설정 — 프런트에서 노출/편집하지 않음 (2026-05-16).
  const [groupDraft, setGroupDraft] = useState<string>('');
  const [nameDraft, setNameDraft] = useState<string>('');
  const [editingName, setEditingName] = useState(false);
  const [editingStatus, setEditingStatus] = useState(false);
  const [toast, setToast] = useState<{ kind: 'ok' | 'err' | 'info'; message: string } | null>(null);
  const selected = robots.data.find((r) => r.robotId === selectedId) ?? null;
  const phase: 1 | 2 = selectedId ? 2 : 1;

  // 선택 로봇이 바뀌면 draft 들 초기화 + 편집 모드 해제.
  useEffect(() => {
    setGroupDraft(selected?.groupId ?? '');
    setNameDraft(selected?.name ?? '');
    setEditingName(false);
    setEditingStatus(false);
  }, [selectedId, selected?.groupId, selected?.name]);

  const groupName = (id?: string | null) => groups.data.find((g) => g.groupId === id)?.name ?? '미할당';

  async function reloadRobots() {
    try {
      const next = await getRobots();
      robots.setData(next);
    } catch { /* keep current */ }
  }

  async function handleCreate(payload: ({ kind: 'SIM' } & SimulatedRobotPayload) | ({ kind: 'REAL' } & RealRobotPayload)) {
    try {
      if (payload.kind === 'REAL') {
        const { kind: _k, ...rest } = payload;
        void _k;
        await createRealRobot(rest);
      } else {
        const { kind: _k, ...rest } = payload;
        void _k;
        await createSimulatedRobot(rest);
      }
      await reloadRobots();
      setCreateDialog(false);
      setToast({ kind: 'ok', message: `${payload.name} 등록 완료 (${payload.kind === 'REAL' ? '실 로봇' : '시뮬'})` });
    } catch (err) {
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '로봇 등록 실패' });
    }
  }

  async function handleDelete(reason: string) {
    if (!selected) return;
    try {
      await deleteRobot(selected.robotId, reason, idempotencyKey());
      await reloadRobots();
      setSelectedId(null);
      setDeleteDialog(false);
      setToast({ kind: 'ok', message: `${selected.name} 삭제 완료` });
    } catch (err) {
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '로봇 삭제 실패' });
    }
  }

  async function handleAssignGroup(nextGroupId: string) {
    if (!selected) return;
    const next = nextGroupId || null;
    if (next === (selected.groupId ?? null)) return; // 변동 없음
    try {
      // groupId 만 보내고 다른 필드는 미변경 (PATCH-like).
      await updateAdminRobot(selected.robotId, { groupId: next });
      await reloadRobots();
      setToast({ kind: 'ok', message: `${selected.name} → ${next ? groupName(next) : '미할당'} 으로 변경` });
    } catch (err) {
      // 실패 시 select 도 원복.
      setGroupDraft(selected.groupId ?? '');
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '그룹 할당 실패 (RUNNING 로봇은 점검 모드 진입 필요)' });
    }
  }

  // 로봇명 인라인 편집 — Enter 또는 blur 시 저장.
  async function handleRenameRobot() {
    if (!selected) return;
    const next = nameDraft.trim();
    setEditingName(false);
    if (!next || next === selected.name) {
      setNameDraft(selected.name);
      return;
    }
    try {
      await updateAdminRobot(selected.robotId, { name: next });
      await reloadRobots();
      setToast({ kind: 'ok', message: `로봇명 변경 → ${next}` });
    } catch (err) {
      setNameDraft(selected.name);
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '로봇명 변경 실패' });
    }
  }

  // 운영상태 변경 — 7종 enum 모두 select 에서 전환 가능. 각 전환은 백엔드의 적절한 API 로 라우팅.
  //   ERROR      : 시스템 자동 감지 영역 — 수동 설정 불가 (select 에서 disabled).
  //   IDLE       : 직전 상태에 따라 FAULT clear / MAINTENANCE exit / STOP — connection 변경 없음.
  //   RUNNING    : setDevStatus(RUNNING,    connection=true)  — 작업중 + 자동 온라인 (admin dev endpoint).
  //   PAUSED     : setDevStatus(PAUSED,     connection=true)  — 일시정지 + 자동 온라인.
  //   MAINTENANCE: setDevStatus(MAINTENANCE,connection=true)  — 점검 모드 + 자동 온라인.
  //   STOPPED    : stopRobot — 정지(connection 변경 없음).
  //   FAULT      : setDevStatus(FAULT,      connection=false) — 고장 마킹 + 자동 오프라인.
  // 백엔드가 전이 불가 상태(예: PAUSED → RUNNING 직접 호출 등)에 409 를 내면 toast 로 안내.
  async function handleStatusChange(nextStatus: RobotSummary['operationStatus']) {
    setEditingStatus(false);
    if (!selected || nextStatus === selected.operationStatus) return;
    const robotId = selected.robotId;
    const prev = selected.operationStatus;
    try {
      switch (nextStatus) {
        case 'ERROR':
          // ERROR 는 MQTT evt 가 자동 감지하는 시스템 권한 상태 — 사람이 수동 설정하지 않는다.
          setToast({ kind: 'info', message: '오류 상태는 시스템에서 자동 감지됩니다. 수동 설정 불가.' });
          return;
        case 'FAULT':
          // 고장 마킹 + 자동 오프라인 (사용자 요청). 정식 setFault 흐름은 RUNNING/PAUSED 일 때
          // "stop first" 로 막히므로 dev endpoint 로 강제 — admin only, audit 누락.
          await setDevStatus(robotId, 'FAULT', false);
          break;
        case 'MAINTENANCE':
          // 점검 모드 + 자동 온라인 (사용자 요청).
          await setDevStatus(robotId, 'MAINTENANCE', true);
          break;
        case 'IDLE':
          // 대기 — 직전 상태 정리만 하고 connection 은 변경하지 않는다.
          if (prev === 'FAULT') {
            await setFault(robotId, false, idempotencyKey());
          } else if (prev === 'MAINTENANCE') {
            await setMaintenance(robotId, false, idempotencyKey());
          } else if (prev === 'RUNNING' || prev === 'PAUSED' || prev === 'STOPPED') {
            // 작업 흐름은 정지(STOP)로 해제 — 백엔드가 STOPPED 로 마감하고 자연스럽게 IDLE 로 수렴한다.
            await stopRobot(robotId, '관리자 상태 변경 (대기로 전환)', idempotencyKey());
          } else {
            setToast({ kind: 'info', message: '현재 상태에서는 대기로 직접 전환할 수 없습니다.' });
            return;
          }
          break;
        case 'RUNNING':
          // 작업중 + 자동 온라인 (사용자 요청).
          await setDevStatus(robotId, 'RUNNING', true);
          break;
        case 'PAUSED':
          // 일시정지 + 자동 온라인 (사용자 요청).
          await setDevStatus(robotId, 'PAUSED', true);
          break;
        case 'STOPPED':
          // 정지 — connection 은 변경하지 않는다.
          await stopRobot(robotId, '관리자 상태 변경 (정지)', idempotencyKey());
          break;
        default:
          setToast({ kind: 'info', message: '해당 상태는 수동 변경할 수 없습니다.' });
          return;
      }
      await reloadRobots();
      setToast({ kind: 'ok', message: `운영 상태 → ${operationStatusLabel(nextStatus)}` });
    } catch (err) {
      setToast({ kind: 'err', message: err instanceof Error ? err.message : '운영 상태 변경 실패' });
    }
  }

  return (
    <section id="robots-list" className={`robots-page phase-${phase}`}>
      <article className="panel robots-list-panel">
        <div className="panel-head">
          <div>
            <span className="eyebrow">로봇 목록 · 사이트 전체</span>
            <h2>등록된 로봇 ({robots.data.length}대)</h2>
          </div>
          <button className="ghost-btn small" type="button" onClick={() => setCreateDialog(true)}>
            <Plus size={14} aria-hidden="true" /> 새 로봇
          </button>
        </div>
        <div className="robots-card-grid">
          {robots.data.map((robot) => {
            // 대시보드 카드와 동일 분류:
            //   ERROR / FAULT → 오류, OFFLINE → 오프라인, 그 외(IDLE/RUNNING/MAINTENANCE/STOPPED) → 정상.
            //   STOPPED 는 사용자가 의도적으로 멈춘 정상 동작이므로 오류 카테고리에서 제외.
            const state = (robot.operationStatus === 'ERROR' || robot.operationStatus === 'FAULT')
              ? 'error'
              : robot.mqttStatus === 'OFFLINE'
                ? 'offline'
                : 'normal';
            return (
              <button
                key={robot.robotId}
                type="button"
                className={`robot-list-card state-${state}${robot.robotId === selectedId ? ' is-active' : ''}`}
                onClick={() => setSelectedId(robot.robotId === selectedId ? null : robot.robotId)}
              >
                <span className="robot-list-card-head">
                  <strong>{robot.name}</strong>
                  <StatusPill variant={robotStatusVariant(robot.operationStatus)}>{operationStatusLabel(robot.operationStatus)}</StatusPill>
                </span>
                <span className="robot-list-card-meta">{robot.modelName || '-'} · {robot.serialNumber}</span>
              </button>
            );
          })}
          {!robots.data.length && <p className="panel-note">등록된 로봇이 없습니다.</p>}
        </div>
      </article>
      {phase === 2 && selected && (
        <article className="panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">로봇 상세</span>
              {/* 패널명 — 로봇명. 클릭 시 인라인 input 으로 전환. Enter / blur 저장, Esc 취소. */}
              {editingName ? (
                <input
                  className="inline-edit-input"
                  autoFocus
                  value={nameDraft}
                  onChange={(event) => setNameDraft(event.target.value)}
                  onBlur={() => { void handleRenameRobot(); }}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') { event.preventDefault(); void handleRenameRobot(); }
                    if (event.key === 'Escape') {
                      setNameDraft(selected.name);
                      setEditingName(false);
                    }
                  }}
                />
              ) : (
                <h2
                  className="inline-edit-target"
                  title="클릭하여 로봇명 수정"
                  onClick={() => { setNameDraft(selected.name); setEditingName(true); }}
                >
                  {selected.name}
                </h2>
              )}
            </div>
            <div className="button-row">
              <Button className="small danger" variant="ghost" type="button" onClick={() => setDeleteDialog(true)}>
                <Trash2 size={14} aria-hidden="true" /> 삭제
              </Button>
              <button
                className="step-command-close"
                type="button"
                aria-label="선택 해제"
                onClick={() => setSelectedId(null)}
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
          <div className="status-list status-list--two-col">
            <div className="status-row status-row--full-id"><strong>로봇 ID</strong><small>{selected.robotId}</small></div>
            <div className="status-row"><strong>모델명</strong><small>{selected.modelName || '-'}</small></div>
            <div className="status-row"><strong>시리얼 번호</strong><small>{selected.serialNumber}</small></div>
            {/* 그룹 — 인라인 select. 변경 즉시 저장 (auto-save). */}
            <div className="status-row"><strong>그룹</strong>
              <select
                className="inline-select"
                value={groupDraft}
                onChange={(event) => {
                  const next = event.target.value;
                  setGroupDraft(next);
                  void handleAssignGroup(next);
                }}
                title="그룹 변경 (RUNNING 로봇은 점검 모드 진입 후 가능)"
              >
                <option value="">미할당</option>
                {groups.data.map((g) => (
                  <option key={g.groupId} value={g.groupId}>{g.name}</option>
                ))}
              </select>
            </div>
            <div className="status-row"><strong>연결 모드</strong><small>{selected.connectionMode}</small></div>
            {/* 운영 상태 — pill 클릭 → 7종 enum select 로 전환. ERROR 는 자동 감지 영역이라 disabled. */}
            <div className="status-row"><strong>운영 상태</strong>
              {editingStatus ? (
                <select
                  className="inline-select"
                  autoFocus
                  value={selected.operationStatus}
                  onChange={(event) => { void handleStatusChange(event.target.value as RobotSummary['operationStatus']); }}
                  onBlur={() => setEditingStatus(false)}
                >
                  <option value="IDLE">대기</option>
                  <option value="RUNNING">작업중 (자동 온라인)</option>
                  <option value="PAUSED">일시정지 (자동 온라인)</option>
                  <option value="STOPPED">정지됨</option>
                  <option value="MAINTENANCE">점검 (자동 온라인)</option>
                  <option value="FAULT">고장 (자동 오프라인)</option>
                  <option value="ERROR" disabled>오류 (자동 감지)</option>
                </select>
              ) : (
                <button
                  className="status-edit-trigger"
                  type="button"
                  title="클릭하여 운영 상태 수정"
                  onClick={() => setEditingStatus(true)}
                >
                  <StatusPill variant={robotStatusVariant(selected.operationStatus)}>{operationStatusLabel(selected.operationStatus)}</StatusPill>
                </button>
              )}
            </div>
            <div className="status-row"><strong>MQTT 상태</strong><small>{selected.mqttStatus ?? 'UNKNOWN'}</small></div>
            <div className="status-row"><strong>그리퍼</strong><small>{selected.gripperName ?? '미부착'}</small></div>
            <div className="status-row"><strong>마지막 업데이트</strong><small>{formatDate(selected.updatedAt)}</small></div>
          </div>
        </article>
      )}

      <RobotCreateModal
        open={createDialog}
        groups={groups.data}
        models={models.data}
        onCancel={() => setCreateDialog(false)}
        onConfirm={(payload) => { void handleCreate(payload); }}
      />

      <ActionDialog
        open={deleteDialog}
        title={`${selected?.name ?? '로봇'} 삭제`}
        description="로봇이 soft-delete 처리되어 목록에서 제외됩니다. 실행 이력은 보존되며 운영 정책상 hard delete 는 불가합니다."
        confirmText="DELETE_ROBOT"
        confirmLabel="삭제"
        reasonLabel="삭제 사유"
        danger
        onCancel={() => setDeleteDialog(false)}
        onConfirm={async (values) => {
          await handleDelete(values.reason || '관리자 삭제');
        }}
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

function RobotAssignModal({ open, recipeName, groups, robots, alreadyAssignedRobotIds, onCancel, onConfirm }: {
  open: boolean;
  recipeName: string;
  groups: SiteGroup[];
  robots: RobotSummary[];
  alreadyAssignedRobotIds: string[];
  onCancel: () => void;
  onConfirm: (robotId: string) => void;
}) {
  const [groupId, setGroupId] = useState<string>('');
  const [robotId, setRobotId] = useState<string>('');

  useMemo(() => {
    if (!open) return;
    setGroupId('');
    setRobotId('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // 그룹 미선택이면 전체 로봇, 선택 시 해당 그룹 로봇 + 미할당(group_id=null) 로봇.
  const filteredRobots = robots.filter((r) => {
    if (!groupId) return true;
    if (groupId === 'UNGROUPED') return r.groupId == null;
    return r.groupId === groupId;
  });

  const canSubmit = !!robotId;
  function submit() {
    if (!canSubmit) return;
    onConfirm(robotId);
  }

  return (
    <Modal
      open={open}
      onClose={onCancel}
      eyebrow="로봇 할당"
      title={recipeName ? `${recipeName} 에 로봇 할당` : '로봇 할당'}
      footer={(
        <>
          <button className="ghost-btn small" type="button" onClick={onCancel}>취소</button>
          <button className="primary-btn small" type="button" disabled={!canSubmit} onClick={submit}>할당</button>
        </>
      )}
    >
      <label className="form-field">
        <span>그룹 선택 (선택 사항)</span>
        <select value={groupId} onChange={(event) => { setGroupId(event.target.value); setRobotId(''); }}>
          <option value="">전체 그룹</option>
          <option value="UNGROUPED">미할당(그룹 없음)</option>
          {groups.map((g) => <option key={g.groupId} value={g.groupId}>{g.name}</option>)}
        </select>
      </label>
      <label className="form-field">
        <span>로봇 선택</span>
        <select value={robotId} onChange={(event) => setRobotId(event.target.value)}>
          <option value="">로봇을 선택하세요</option>
          {filteredRobots.map((r) => {
            const isAssigned = alreadyAssignedRobotIds.includes(r.robotId);
            return (
              <option key={r.robotId} value={r.robotId}>
                {r.name} · {r.modelName || '-'}{isAssigned ? ' (이미 할당됨)' : ''}
              </option>
            );
          })}
        </select>
      </label>
      {robotId && alreadyAssignedRobotIds.includes(robotId) && (
        <p className="panel-note">선택한 로봇은 이미 이 작업에 할당되어 있습니다. 다시 누르면 기존 매핑이 그대로 유지됩니다.</p>
      )}
    </Modal>
  );
}

type RobotCreateKind = 'REAL' | 'SIM';
type RobotCreatePayload =
  | ({ kind: 'SIM' } & SimulatedRobotPayload)
  | ({ kind: 'REAL' } & RealRobotPayload);

function RobotCreateModal({ open, groups, models, onCancel, onConfirm }: {
  open: boolean;
  groups: SiteGroup[];
  models: RobotModel[];
  onCancel: () => void;
  onConfirm: (payload: RobotCreatePayload) => void;
}) {
  const [kind, setKind] = useState<RobotCreateKind>('REAL');
  const [name, setName] = useState('');
  const [serialNumber, setSerialNumber] = useState('');
  const [groupId, setGroupId] = useState('');
  const [modelId, setModelId] = useState('');

  useMemo(() => {
    if (!open) return;
    setKind('REAL');
    setName('');
    setSerialNumber('');
    setGroupId('');
    setModelId('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // 탭 전환 시 시리얼 접두사 힌트만 정리 — 사용자가 이미 입력 중이면 보존.
  function switchKind(next: RobotCreateKind) {
    if (next === kind) return;
    setKind(next);
    setSerialNumber((current) => {
      if (next === 'SIM' && !current.trim()) return 'SIM-';
      if (next === 'REAL' && current.trim() === 'SIM-') return '';
      return current;
    });
  }

  const trimmedName = name.trim();
  const trimmedSerial = serialNumber.trim();
  // MQTT 토픽·펌웨어는 등록 시 받지 않음 — MQTT 토픽은 상세 패널에서 수정, 펌웨어는 1차 MVP 범위 외.
  const canSubmitSim = trimmedName && trimmedSerial.startsWith('SIM-') && trimmedSerial.length > 4 && groupId && modelId;
  const canSubmitReal = trimmedName && trimmedSerial && groupId && modelId;
  const canSubmit = kind === 'REAL' ? canSubmitReal : canSubmitSim;

  function submit() {
    if (!canSubmit) return;
    if (kind === 'REAL') {
      onConfirm({
        kind: 'REAL',
        name: trimmedName,
        serialNumber: trimmedSerial,
        groupId,
        robotModelId: modelId,
      });
    } else {
      onConfirm({
        kind: 'SIM',
        name: trimmedName,
        serialNumber: trimmedSerial,
        groupId,
        robotModelId: modelId,
      });
    }
  }

  return (
    <Modal
      open={open}
      onClose={onCancel}
      eyebrow="새 로봇 등록"
      title={kind === 'REAL' ? '실 로봇 추가' : '시뮬레이션 로봇 추가'}
      footer={(
        <>
          <button className="ghost-btn small" type="button" onClick={onCancel}>취소</button>
          <button className="primary-btn small" type="button" disabled={!canSubmit} onClick={submit}>등록</button>
        </>
      )}
    >
      {/* 로봇 이름 + 종류 전환 토글 — 이름 input 옆에 토글 버튼 1개로 REAL ↔ SIM 전환.
          입력 필드는 모드 무관 동일, 엔드포인트만 분기 (createRealRobot vs createSimulatedRobot). */}
      <label className="form-field">
        <span>로봇 이름</span>
        <div className="name-with-kind-toggle">
          <input type="text" value={name} autoFocus placeholder="예: UR-04" onChange={(event: ChangeEvent<HTMLInputElement>) => setName(event.target.value)} />
          <button
            type="button"
            className={`kind-toggle-btn kind-${kind === 'REAL' ? 'real' : 'sim'}`}
            onClick={() => switchKind(kind === 'REAL' ? 'SIM' : 'REAL')}
            title={`현재 ${kind === 'REAL' ? '실 로봇' : '시뮬레이션'} — 클릭하여 전환`}
            aria-pressed={kind === 'REAL'}
          >
            {kind === 'REAL' ? '실 로봇' : '시뮬'}
          </button>
        </div>
      </label>
      <label className="form-field">
        <span>{kind === 'SIM' ? '시리얼 (SIM- 접두사 필수)' : '시리얼'}</span>
        <input
          type="text"
          value={serialNumber}
          placeholder={kind === 'SIM' ? 'SIM-001' : '제조 시리얼 (예: UR5-XXXX)'}
          onChange={(event: ChangeEvent<HTMLInputElement>) => setSerialNumber(event.target.value)}
        />
      </label>
      <label className="form-field">
        <span>그룹</span>
        <select value={groupId} onChange={(event) => setGroupId(event.target.value)}>
          <option value="">-선택-</option>
          {groups.map((g) => <option key={g.groupId} value={g.groupId}>{g.name}</option>)}
        </select>
      </label>
      <label className="form-field">
        <span>로봇 모델</span>
        <select value={modelId} onChange={(event) => setModelId(event.target.value)}>
          <option value="">-선택-</option>
          {models.map((m) => <option key={m.robotModelId} value={m.robotModelId}>{m.modelName}</option>)}
        </select>
      </label>
    </Modal>
  );
}

/* ============================================================
 * WaypointsPage — waypoint 풀 CRUD (좌측 목록 / 우측 좌표 편집)
 * ============================================================ */
export function WaypointsPage() {
  const waypoints = useAsyncData<Waypoint[]>(getWaypoints, [], []);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draft, setDraft] = useState<Waypoint | null>(null);
  const [isDirty, setIsDirty] = useState(false);
  const [createDialog, setCreateDialog] = useState<{ suggested: string } | null>(null);
  const [deleteDialog, setDeleteDialog] = useState<Waypoint | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [toast, setToast] = useState<{ kind: 'ok' | 'err' | 'info'; message: string } | null>(null);

  const selected = waypoints.data.find((w) => w.waypointId === selectedId) ?? null;

  useEffect(() => {
    if (!selected) {
      setDraft(null);
      setIsDirty(false);
      return;
    }
    setDraft({ ...selected });
    setIsDirty(false);
  }, [selectedId]);

  function setCoord(key: 'posX' | 'posY' | 'posZ' | 'rotX' | 'rotY' | 'rotZ', value: number) {
    if (!draft) return;
    setDraft({ ...draft, [key]: value });
    setIsDirty(true);
  }
  function toggleCoordSign(key: 'posX' | 'posY' | 'posZ' | 'rotX' | 'rotY' | 'rotZ') {
    if (!draft) return;
    const current = Number(draft[key]);
    setCoord(key, current === 0 ? 0 : -current);
  }
  function setName(name: string) {
    if (!draft) return;
    setDraft({ ...draft, name });
    setIsDirty(true);
  }

  async function handleSave() {
    if (!draft) return;
    try {
      const next = await updateWaypoint(draft.waypointId, {
        name: draft.name,
        posX: draft.posX,
        posY: draft.posY,
        posZ: draft.posZ,
        rotX: draft.rotX,
        rotY: draft.rotY,
        rotZ: draft.rotZ,
      });
      waypoints.setData((items) => items.map((w) => (w.waypointId === next.waypointId ? next : w)));
      setIsDirty(false);
      setToast({ kind: 'ok', message: `${next.name} 저장 완료` });
    } catch (error) {
      setToast({ kind: 'err', message: error instanceof Error ? error.message : '저장 실패' });
    }
  }

  async function handleDeleteConfirm() {
    if (!deleteDialog) return;
    const target = deleteDialog;
    setDeleting(true);
    try {
      await deleteWaypoint(target.waypointId);
      waypoints.setData((items) => items.filter((w) => w.waypointId !== target.waypointId));
      if (selectedId === target.waypointId) {
        setSelectedId(null);
      }
      setDeleteDialog(null);
      setToast({ kind: 'ok', message: `${target.name} 삭제 완료` });
    } catch (error) {
      setToast({ kind: 'err', message: apiErrorMessage(error, '삭제 실패 — 레시피가 참조 중일 수 있습니다') });
    } finally {
      setDeleting(false);
    }
  }

  function openCreate() {
    setCreateDialog({ suggested: `위치 ${new Date().toLocaleTimeString('ko-KR')}` });
  }

  async function handleCreateConfirm(name: string) {
    setCreateDialog(null);
    try {
      const wp = await createWaypoint({ name, posX: 0, posY: 0, posZ: 0, rotX: 0, rotY: 0, rotZ: 0 });
      waypoints.setData((items) => [wp, ...items]);
      setSelectedId(wp.waypointId);
      setToast({ kind: 'ok', message: `${name} 추가 완료 — 우측에서 좌표 수정 가능` });
    } catch (error) {
      setToast({ kind: 'err', message: error instanceof Error ? error.message : '생성 실패' });
    }
  }

  const phase: 1 | 2 = selectedId ? 2 : 1;

  return (
    <section id="waypoints" className={`waypoints-page phase-${phase}`}>
      <article className="panel waypoints-list-panel">
        <div className="panel-head">
          <div>
            <span className="eyebrow">웨이포인트 풀 · 사이트 전체</span>
            <h2>등록된 위치 ({waypoints.data.length}개)</h2>
          </div>
          <button className="ghost-btn small" type="button" onClick={openCreate}>
            <Plus size={14} aria-hidden="true" /> 새 waypoint
          </button>
        </div>
        <div className="waypoints-card-grid">
          {waypoints.data.map((wp) => (
            <button
              key={wp.waypointId}
              type="button"
              className={`waypoint-card${wp.waypointId === selectedId ? ' is-active' : ''}`}
              onClick={() => setSelectedId(wp.waypointId === selectedId ? null : wp.waypointId)}
            >
              <span className="waypoint-card-head"><strong>{wp.name}</strong></span>
              <span className="waypoint-card-meta">X {wp.posX.toFixed(1)} · Y {wp.posY.toFixed(1)} · Z {wp.posZ.toFixed(1)}</span>
              <span className="waypoint-card-meta">R {wp.rotX.toFixed(0)}°/{wp.rotY.toFixed(0)}°/{wp.rotZ.toFixed(0)}°</span>
            </button>
          ))}
          {!waypoints.data.length && <p className="panel-note">아직 등록된 waypoint 가 없습니다. 우측 상단 + 새 waypoint 로 추가하세요.</p>}
        </div>
      </article>
      {phase === 2 && draft && (
        <article className="panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">좌표 편집{isDirty ? ' · 미저장' : ''}</span>
              <h2>{draft.name}</h2>
            </div>
            <button
              className="step-command-close"
              type="button"
              aria-label="선택 해제"
              onClick={() => setSelectedId(null)}
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
          <div className="stack">
            <label className="form-field">
              <span className="eyebrow small">이름</span>
              <input type="text" value={draft.name} onChange={(event: ChangeEvent<HTMLInputElement>) => setName(event.target.value)} />
            </label>
            <span className="eyebrow small">TCP 좌표 (XYZ mm · RX/RY/RZ °)</span>
            <div className="coord-grid">
              {(['posX', 'posY', 'posZ', 'rotX', 'rotY', 'rotZ'] as const).map((key) => (
                <label key={key}>{key.replace('pos', '').replace('rot', 'R').toUpperCase()}
                  <input
                    type="number"
                    step="0.1"
                    value={String(draft[key])}
                    onChange={(event: ChangeEvent<HTMLInputElement>) => setCoord(key, Number(event.target.value))}
                    onKeyDown={(event) => {
                      if (event.key === '-' || event.code === 'NumpadSubtract') {
                        event.preventDefault();
                        toggleCoordSign(key);
                      }
                    }}
                  />
                </label>
              ))}
            </div>
            <div className="status-list">
              <div className="status-row"><strong>생성자</strong><small>{draft.createdByName ?? '확인 불가'}</small></div>
              <div className="status-row"><strong>생성</strong><small>{formatDate(draft.createdAt)}</small></div>
            </div>
            <div className="button-row">
              <Button className="small" type="button" disabled={!isDirty} onClick={() => { void handleSave(); }}><Save size={14} /> 저장</Button>
              <Button className="small danger" variant="ghost" type="button" onClick={() => setDeleteDialog(draft)}><Trash2 size={14} /> 삭제</Button>
            </div>
          </div>
        </article>
      )}

      <WaypointCreateModal
        open={!!createDialog}
        initialName={createDialog?.suggested ?? ''}
        onCancel={() => setCreateDialog(null)}
        onConfirm={(name) => { void handleCreateConfirm(name); }}
      />

      <WaypointDeleteModal
        open={!!deleteDialog}
        waypoint={deleteDialog}
        pending={deleting}
        onCancel={() => setDeleteDialog(null)}
        onConfirm={() => { void handleDeleteConfirm(); }}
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

function WaypointDeleteModal({
  open,
  waypoint,
  pending,
  onCancel,
  onConfirm,
}: {
  open: boolean;
  waypoint: Waypoint | null;
  pending: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <Modal
      open={open}
      onClose={onCancel}
      eyebrow="웨이포인트 삭제"
      title="선택한 위치를 삭제할까요?"
      dismissible={!pending}
      footer={(
        <>
          <button className="ghost-btn small" type="button" disabled={pending} onClick={onCancel}>취소</button>
          <button className="primary-btn small danger" type="button" disabled={pending} onClick={onConfirm}>
            {pending ? '삭제 중' : '삭제'}
          </button>
        </>
      )}
    >
      <div className="stack">
        <p className="panel-note">
          {waypoint ? `"${waypoint.name}" 웨이포인트를 삭제합니다. 삭제 후 목록과 상세 화면에서 더 이상 표시되지 않습니다.` : '삭제할 웨이포인트를 찾을 수 없습니다.'}
        </p>
        {waypoint && (
          <div className="status-list">
            <div className="status-row"><strong>TCP</strong><small>X {waypoint.posX.toFixed(1)} · Y {waypoint.posY.toFixed(1)} · Z {waypoint.posZ.toFixed(1)}</small></div>
            <div className="status-row"><strong>회전</strong><small>RX {waypoint.rotX.toFixed(0)}° · RY {waypoint.rotY.toFixed(0)}° · RZ {waypoint.rotZ.toFixed(0)}°</small></div>
          </div>
        )}
      </div>
    </Modal>
  );
}

function WaypointCreateModal({ open, initialName, onCancel, onConfirm }: { open: boolean; initialName: string; onCancel: () => void; onConfirm: (name: string) => void }) {
  const [name, setName] = useState(initialName);
  useMemo(() => { if (open) setName(initialName); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [open]);
  const trimmed = name.trim();
  function submit() {
    if (!trimmed) return;
    onConfirm(trimmed);
  }
  return (
    <Modal
      open={open}
      onClose={onCancel}
      eyebrow="새 waypoint"
      title="이름 지정"
      footer={(
        <>
          <button className="ghost-btn small" type="button" onClick={onCancel}>취소</button>
          <button className="primary-btn small" type="button" disabled={!trimmed} onClick={submit}>생성</button>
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
            if (event.key === 'Enter') { event.preventDefault(); submit(); }
          }}
        />
      </label>
    </Modal>
  );
}

function RecipeTypeCreateModal({
  open,
  onCancel,
  onSelect,
}: {
  open: boolean;
  onCancel: () => void;
  onSelect: (recipeType: RecipeTypeChoice) => void;
}) {
  return (
    <Modal open={open} onClose={onCancel} eyebrow="새 작업" title="레시피 타입 선택">
      <div className="recipe-type-choice-grid">
        <button type="button" className="recipe-type-choice" onClick={() => onSelect('move')}>
          <strong>move</strong>
          <small>MOVEL/MOVEJ와 target waypoint를 지정합니다.</small>
        </button>
        <button type="button" className="recipe-type-choice" onClick={() => onSelect('pickNplace')}>
          <strong>pickNplace</strong>
          <small>집기/놓기 위치와 그리퍼 폭, 힘을 지정합니다.</small>
        </button>
      </div>
    </Modal>
  );
}

function NumberWithUnit({
  label,
  unit,
  value,
  required,
  onChange,
}: {
  label: string;
  unit: string;
  value?: number;
  required?: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <label className="workspace-field">
      <span>{label}{required && <b aria-hidden="true"> *</b>}</span>
      <span className="workspace-input-unit">
        <input
          type="number"
          min={0}
          step={1}
          value={value ?? ''}
          required={required}
          onChange={(event: ChangeEvent<HTMLInputElement>) => onChange(event.target.value)}
        />
        <em>{unit}</em>
      </span>
    </label>
  );
}

function WaypointSelect({
  label,
  value,
  waypoints,
  required,
  emptyLabel,
  showId = true,
  onChange,
}: {
  label: string;
  value?: string;
  waypoints: Waypoint[];
  required?: boolean;
  emptyLabel?: string;
  showId?: boolean;
  onChange: (value: string | undefined) => void;
}) {
  const hasCurrent = !!value && waypoints.some((wp) => wp.waypointId === value);
  return (
    <label className="workspace-field">
      <span>{label}{required && <b aria-hidden="true"> *</b>}</span>
      <select value={value ?? ''} required={required} onChange={(event) => onChange(event.target.value || undefined)}>
        <option value="">{emptyLabel ?? 'waypoint 선택'}</option>
        {value && !hasCurrent && <option value={value}>{showId ? value : '선택된 waypoint'}</option>}
        {waypoints.map((wp) => (
          <option key={wp.waypointId} value={wp.waypointId}>{showId ? `${wp.name} · ${wp.waypointId}` : wp.name}</option>
        ))}
      </select>
    </label>
  );
}

function JobCard({ job, assignedRobots, isActive, onSelect }: { job: JobRecipe; assignedRobots: string[]; isActive: boolean; onSelect: () => void }) {
  return (
    <button type="button" className={`job-card${isActive ? ' is-active' : ''}`} onClick={onSelect}>
      <span className="job-card-head">
        <strong>{job.name}</strong>
      </span>
      <span className="job-card-meta">{recipeTypeLabel(job.recipeType)}</span>
      <span className="job-card-meta">{assignedRobots.length ? assignedRobots.join(', ') : '미할당'}</span>
    </button>
  );
}

function RobotCard({ robot, runningJobName, selected, onSelect, onStop, onDetail }: { robot: RobotSummary; runningJobName?: string; selected: boolean; onSelect: () => void; onStop: () => void; onDetail: () => void }) {
  // 상태 분류 — 카드 배경/보더 결정.
  // 우선순위: ERROR/FAULT → 오류, mqttStatus OFFLINE → 오프라인, 그 외(IDLE/RUNNING/MAINTENANCE/STOPPED) → 정상.
  //   ERROR             → 오류발생 (가동 중 자동 발생, 사람이 확인 필요)  → 빨강
  //   FAULT             → 고장 (admin 이 명시 마킹)                       → 빨강
  //   STOPPED           → 정지됨 (사용자가 의도적으로 멈춘 정상 동작) — 오류 아님
  //   mqttStatus OFFLINE→ 오프라인                                       → 회색
  //   RUNNING / IDLE    → 정상                                           → 초록
  //   MAINTENANCE       → 정상(점검 모드) — 통제된 안전 상태이므로 고장 아님.
  const state = (robot.operationStatus === 'ERROR' || robot.operationStatus === 'FAULT')
    ? 'error'
    : robot.mqttStatus === 'OFFLINE'
      ? 'offline'
      : 'normal';
  // 상태 라벨.
  const statusLabel = robot.operationStatus === 'FAULT'
    ? '고장'
    : robot.operationStatus === 'ERROR'
      ? '오류발생'
      : robot.operationStatus === 'STOPPED'
        ? '정지됨'
        : robot.operationStatus === 'MAINTENANCE'
          ? '점검 모드'
          : robot.operationStatus === 'RUNNING'
            ? `${runningJobName ? `${runningJobName} ` : ''}작업중`
            : '작업 대기중';
  // 정지 버튼은 "정상" 분류 + RUNNING 일 때만 활성화 — 대기/점검/오류/오프라인/고장은 정지할 게 없거나 이미 정지된 상태.
  const stopEnabled = state === 'normal' && robot.operationStatus === 'RUNNING';
  return (
    <article className={`robot-card state-${state} ${selected ? 'selected' : ''}`}>
      <button className="card-main" type="button" onClick={onSelect}>
        <span className="card-title"><Bot size={20} />{robot.name}</span>
        <span className="card-status-line">{statusLabel}</span>
      </button>
      <div className="card-actions">
        {/* 정지 — 실수 방지 위해 Ctrl/⌘+클릭으로만 작동. 평소 클릭은 무시. */}
        <button
          className="card-stop-btn"
          type="button"
          aria-label={`${robot.name} 정지 (Ctrl+클릭)`}
          title="Ctrl+클릭으로 즉시 정지"
          disabled={!stopEnabled}
          onClick={(event) => {
            event.stopPropagation();
            if (event.ctrlKey || event.metaKey) onStop();
          }}
        >■</button>
        {/* 빠른 상세 이동 — 원형 화살표 버튼. 클릭 시 카드 선택 이벤트는 막고 페이지 이동만. */}
        <button
          className="card-detail-btn"
          type="button"
          aria-label={`${robot.name} 상세 보기`}
          title="상세 보기"
          onClick={(event) => { event.stopPropagation(); onDetail(); }}
        >
          <ArrowRight size={18} aria-hidden="true" />
        </button>
      </div>
    </article>
  );
}

/**
 * 대시보드 분류 칩의 필터 키 — panel-stat-row 다중 토글에 사용. "전체" 는 set 비우기 리셋.
 */
type StatFilter = 'normal' | 'error' | 'broken' | 'offline';

function StatChip({ label, value, tone, dot, suffix, active, onClick }: {
  label: string;
  value: number;
  tone: string;
  dot?: boolean;
  suffix?: string;
  active?: boolean;
  onClick?: () => void;
}) {
  const inner = (
    <>
      {dot && <span className="stat-dot" />}
      <small>{label}</small>
      <strong>{value}</strong>
      {suffix && <small>{suffix}</small>}
    </>
  );
  if (onClick) {
    return (
      <button
        type="button"
        className={`stat-chip stat-${tone}${active ? ' is-active' : ''}`}
        aria-pressed={Boolean(active)}
        onClick={onClick}
      >
        {inner}
      </button>
    );
  }
  return (
    <span className={`stat-chip stat-${tone}`}>
      {inner}
    </span>
  );
}

function DataItem({
  title,
  meta,
  severity,
  unread,
  onClick,
}: {
  title: string;
  meta: string;
  severity: Alert['severity'];
  unread?: boolean;
  onClick?: () => void;
}) {
  const interactive = typeof onClick === 'function';
  return (
    <article
      className={`data-item${interactive ? ' data-item-clickable' : ''}`}
      role={interactive ? 'button' : undefined}
      tabIndex={interactive ? 0 : undefined}
      onClick={interactive ? onClick : undefined}
      onKeyDown={interactive ? (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          onClick?.();
        }
      } : undefined}
    >
      {unread && <span className="dashboard-alert-unread-dot" aria-label="미확인 알림" title="미확인 알림" />}
      <span><strong>{title}</strong><small>{meta}</small></span>
      <StatusPill variant={alertSeverityVariant(severity)}>{severity}</StatusPill>
    </article>
  );
}

function alertSeverityVariant(severity: Alert['severity']): PillVariant {
  if (severity === 'CRITICAL' || severity === 'ERROR') return 'danger';
  if (severity === 'WARN') return 'warn';
  return 'info';
}

function summarizeDashboard(data: DashboardSummary) {
  return {
    total: data.robots.length,
    // 정상 = 온라인이면서 오류(ERROR)·고장(FAULT) 이 아닌 모든 로봇.
    //   → IDLE / RUNNING / PAUSED / STOPPED / MAINTENANCE 가 자연 포함되며, 오프라인은 제외.
    normal: data.robots.filter((robot) =>
      robot.mqttStatus !== 'OFFLINE'
      && robot.operationStatus !== 'ERROR'
      && robot.operationStatus !== 'FAULT'
    ).length,
    // 오류발생 = 시스템이 자동 감지한 ERROR 만 — 사람의 확인이 필요한 상태.
    error: data.robots.filter((robot) => robot.operationStatus === 'ERROR').length,
    // 고장 = admin 이 명시 마킹한 FAULT.
    broken: data.robots.filter((robot) => robot.operationStatus === 'FAULT').length,
    offline: data.robots.filter((robot) => robot.mqttStatus === 'OFFLINE').length,
  };
}

function normalizeJointPositions(values?: number[]) {
  if (!values || values.length < 6) return undefined;
  const looksLikeDegrees = values.some((value) => Math.abs(value) > Math.PI * 2 + 0.01);
  return values.slice(0, 6).map((value) => (looksLikeDegrees ? (value * Math.PI) / 180 : value));
}

function finiteNumber(value: unknown) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : undefined;
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : undefined;
  }
  return undefined;
}

function normalizeTcpPose(value?: TcpPosePayload): TcpPose | undefined {
  if (!value) return undefined;
  if (Array.isArray(value)) {
    // backend(c0f08b3) RobotStatusEvent.tcpPose = [posX,posY,posZ,rotX,rotY,rotZ]
    if (value.length < 6) return undefined;
    const a = value.map((v) => finiteNumber(v));
    if (a[0] === undefined || a[1] === undefined || a[2] === undefined
        || a[3] === undefined || a[4] === undefined || a[5] === undefined) return undefined;
    return { x: a[0], y: a[1], z: a[2], rx: a[3], ry: a[4], rz: a[5] };
  }
  const x = finiteNumber(value.x ?? value.posX);
  const y = finiteNumber(value.y ?? value.posY);
  const z = finiteNumber(value.z ?? value.posZ);
  const rx = finiteNumber(value.rx ?? value.rotX);
  const ry = finiteNumber(value.ry ?? value.rotY);
  const rz = finiteNumber(value.rz ?? value.rotZ);
  if (x === undefined || y === undefined || z === undefined || rx === undefined || ry === undefined || rz === undefined) return undefined;
  return { x, y, z, rx, ry, rz };
}

function toDegrees(value: number) {
  return (value * 180) / Math.PI;
}

function formatAxisNumber(value: number | undefined, fractionDigits = 3) {
  if (value === undefined) return '--';
  return String(Number(value.toFixed(fractionDigits)));
}

function robotStatusVariant(status?: RobotSummary['operationStatus']): PillVariant {
  if (status === 'ERROR' || status === 'FAULT') return 'danger';
  if (status === 'RUNNING' || status === 'MAINTENANCE') return 'warn';
  // STOPPED 는 사용자가 의도적으로 멈춘 정상 상태 — IDLE 과 동일하게 success.
  if (status === 'IDLE' || status === 'STOPPED') return 'success';
  return 'info';
}

/** 운영상태 enum 7종 한글 라벨 — 사용자 가시 영역(StatusPill, select 등)에서 일관 사용. */
function operationStatusLabel(status?: RobotSummary['operationStatus']): string {
  switch (status) {
    case 'IDLE':        return '대기';
    case 'RUNNING':     return '작업중';
    case 'PAUSED':      return '일시정지';
    case 'STOPPED':     return '정지됨';
    case 'ERROR':       return '오류';
    case 'MAINTENANCE': return '점검';
    case 'FAULT':       return '고장';
    default:            return status ?? '-';
  }
}

function executionVariant(status?: string): PillVariant {
  if (status === 'FAILED' || status === 'CANCELED' || status === 'STALE') return 'danger';
  if (status === 'RUNNING' || status === 'PENDING' || status === 'STARTED') return 'warn';
  if (status === 'SUCCESS') return 'success';
  return 'info';
}

function normalizeRecipeType(value?: string): RecipeTypeChoice {
  const normalized = (value ?? '').replace(/[\s_-]/g, '').toLowerCase();
  if (normalized === 'move') return 'move';
  return 'pickNplace';
}

function recipeTypeLabel(value?: string) {
  return normalizeRecipeType(value) === 'move' ? '이동' : '물품이동';
}

function getRecipeValidationMessage(job: JobRecipe, recipeType: RecipeTypeChoice) {
  if (!job.name.trim()) return '작업명을 입력하세요.';
  if (recipeType === 'move') {
    if (!job.target) return 'target waypoint ID를 선택하세요.';
    return null;
  }

  const numberFields: Array<[keyof Pick<JobRecipe, 'approachOffsetZ' | 'gripWidth' | 'releaseWidth' | 'gripForce'>, string]> = [
    ['approachOffsetZ', '여유높이'],
    ['gripWidth', '잡을 폭'],
    ['releaseWidth', '놓을 폭'],
    ['gripForce', '잡는 힘'],
  ];
  for (const [field, label] of numberFields) {
    const value = job[field];
    if (value === undefined || !Number.isFinite(value)) return `${label}을 입력하세요.`;
    if (value < 0) return `${label}은 0 이상이어야 합니다.`;
  }
  if (!job.source) return '집을 위치 waypoint ID를 선택하세요.';
  if (!job.target) return '놓을 위치 waypoint ID를 선택하세요.';
  return null;
}

function makeNewRecipeName(existingJobs: JobRecipe[] = []) {
  const pad = (value: number) => String(value).padStart(2, '0');
  const now = new Date();
  const base = `새 작업 ${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  const existing = new Set(existingJobs.map((job) => job.name));
  if (!existing.has(base)) return base;

  let index = 2;
  while (existing.has(`${base} (${index})`)) index += 1;
  return `${base} (${index})`;
}

function isDefaultNewRecipeName(name: string) {
  return name.trim() === '새 작업';
}

function apiErrorMessage(error: unknown, fallback: string) {
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as { response?: { data?: { error?: { code?: string; message?: string } } } }).response;
    const code = response?.data?.error?.code;
    const message = response?.data?.error?.message;
    if (code && message) return `${code}: ${message}`;
    if (message) return message;
  }
  return error instanceof Error ? error.message : fallback;
}

// 점검 모드 토글 실패를 사용자 행동으로 옮길 수 있는 한국어 문구로 변환.
// enter ROBOT_002 는 두 갈래(실행 중 거부 / 이미 점검 모드), exit ROBOT_014 는 이미 해제됨.
// code 를 직접 보고 분기 — 메시지 문자열 매칭은 RUNNING/PAUSED 구분에만 사용.
function maintenanceErrorMessage(error: unknown, wantEnter: boolean): string {
  let code: string | undefined;
  let message: string | undefined;
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const e = (error as { response?: { data?: { error?: { code?: string; message?: string } } } }).response?.data?.error;
    code = e?.code;
    message = e?.message;
  }
  if (code === 'ROBOT_002') {
    return /stop first|RUNNING|PAUSED/i.test(message ?? '')
      ? '로봇이 실행 중입니다. 먼저 정지한 뒤 점검 모드로 진입하세요.'
      : '이미 점검 모드입니다. 잠시 후 다시 시도하세요.';
  }
  if (code === 'ROBOT_014') {
    return '이미 점검 모드가 해제되어 있습니다.';
  }
  return apiErrorMessage(error, wantEnter ? '점검 모드 진입 실패' : '점검 모드 해제 실패');
}

function cloneJob(job?: JobRecipe): JobRecipe {
  if (!job) {
    return {
      recipeId: `local-${idempotencyKey()}`,
      name: makeNewRecipeName(),
      description: '',
      status: 'DRAFT',
      editorMode: 'SEQUENTIAL',
      steps: [],
      recipeType: 'pickNplace',
      approachOffsetZ: 50,
      gripWidth: 30,
      releaseWidth: 70,
      gripForce: 40,
    };
  }
  const recipeType = normalizeRecipeType(job.recipeType);
  return {
    ...job,
    recipeType,
    motionType: recipeType === 'move' ? (job.motionType ?? 'MOVEL') : job.motionType,
    steps: job.steps.map((step) => ({ ...step, paramsJson: { ...step.paramsJson } })),
  };
}

function durationText(item: ExecutionSummary) {
  if (!item.endedAt) return item.status === 'RUNNING' ? '진행 중' : '-';
  const ms = new Date(item.endedAt).getTime() - new Date(item.startedAt).getTime();
  if (Number.isNaN(ms) || ms < 0) return '-';
  return `${Math.max(1, Math.round(ms / 1000))}초`;
}
