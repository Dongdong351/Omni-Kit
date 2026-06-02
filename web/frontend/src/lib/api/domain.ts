import type { AlertSeverity, DeviceStatus, DeviceType, SiteRole, UserRef } from '../auth/types';

export interface SiteSummary {
  siteId: string;
  siteCode: string;
  siteName: string;
  address?: string;
  contactNumber?: string;
  status: 'ACTIVE' | 'SUSPENDED' | 'CLOSED';
  activeMemberCount: number;
  groupCount: number;
}

export interface SiteMember {
  memberId: string;
  userId: string;
  employeeNumber: string;
  name: string;
  authority: SiteRole;
  status: 'ACTIVE' | 'SUSPENDED' | 'REJECTED';
  groupId?: string;
  groupName?: string;
  approvedBy?: UserRef;
  approvedAt?: string;
}

export interface SiteGroup {
  groupId: string;
  name: string;
  description?: string;
  managerCount: number;
  operatorCount: number;
}

export interface RobotSummary {
  robotId: string;
  name: string;
  serialNumber: string;
  modelName: string;
  connectionMode: 'REAL' | 'SIMULATED';
  operationStatus: 'IDLE' | 'RUNNING' | 'PAUSED' | 'STOPPED' | 'ERROR' | 'MAINTENANCE' | 'FAULT';
  mqttStatus?: string;
  /** SIMULATED 로봇은 null/빈값. REAL 로봇만 채워짐. */
  mqttTopic?: string;
  gripperName?: string;
  jointPositions?: number[];
  updatedAt?: string;
  groupId?: string;
}

export interface RobotRecipe {
  robotRecipeId: string;
  robotId: string;
  recipeId: string;
  userId?: string;
  createdAt?: string;
}

export interface Waypoint {
  waypointId: string;
  siteId?: string;
  name: string;
  posX: number;
  posY: number;
  posZ: number;
  rotX: number;
  rotY: number;
  rotZ: number;
  createdBy?: string;
  createdByName?: string;
  createdAt?: string;
}

export interface DashboardSummary {
  totalRobots: number;
  runningRobots: number;
  activeJobs: number;
  unreadAlerts: number;
  robots: RobotSummary[];
}

export interface JobStep {
  stepId: string;
  stepType: 'PICK' | 'MOVE' | 'PLACE' | 'HOME' | 'GRIPPER';
  name: string;
  order: number;
  paramsJson: Record<string, unknown>;
}

export interface JobRecipe {
  recipeId: string;
  name: string;
  description?: string;
  status: 'DRAFT' | 'READY' | 'ARCHIVED';
  editorMode: 'SEQUENTIAL';
  steps: JobStep[];
  recipeType?: string;
  motionType?: 'MOVEL' | 'MOVEJ';
  approachOffsetZ?: number;
  gripWidth?: number;
  releaseWidth?: number;
  gripForce?: number;
  home?: string;
  source?: string;
  target?: string;
  updatedAt?: string;
  /** ERD recipes.smart_skill — 빠른 실행 프리셋에 등록된 레시피 표시용 */
  smartSkill?: boolean;
}

export interface ExecutionSummary {
  executionId: string;
  /** 대시보드 카드의 "현재 작업명" 표시용. backend BackendExecutionSummary.robotId 매핑. */
  robotId?: string;
  recipeName: string;
  robotName: string;
  status: 'PENDING' | 'RUNNING' | 'SUCCESS' | 'FAILED' | 'CANCELED';
  startedAt: string;
  endedAt?: string;
  triggeredBy: string;
}

export interface MfaFactor {
  factorId: string;
  factorType: 'TOTP';
  displayName?: string;
  enabled: boolean;
  lastUsedAt?: string;
  createdAt: string;
}

export interface MfaSetup {
  factorId: string;
  otpauthUri: string;
  secret: string;
}

export interface RobotModel {
  robotModelId: string;
  modelName: string;
  manufacturer?: string;
  payloadKg?: number;
}

export interface GripperModel {
  modelId: string;
  manufacturer?: string;
  modelName: string;
  payloadForceFitKg?: number;
  strokeMm?: number;
  gripForceMinN?: number;
  gripForceMaxN?: number;
  gripSpeedMinMmS?: number;
  gripSpeedMaxMmS?: number;
  gripWidthRangesJson?: unknown;
  weightKg?: number;
  mountType?: string;
}

export interface Gripper {
  gripperId: string;
  name: string;
  serialNumber: string;
  modelName: string;
  connectionStatus: boolean;
}

export interface ClientDeviceFilter {
  status?: DeviceStatus;
  deviceType?: DeviceType;
}

export interface AnnouncementPayload {
  title: string;
  content: string;
  severity: AlertSeverity;
  targetUserIds?: string[];
  targetGroupIds?: string[];
}
