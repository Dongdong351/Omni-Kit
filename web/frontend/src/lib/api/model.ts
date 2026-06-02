import { http, unwrap } from '../http';
import type { GripperModel, RobotModel } from './domain';

interface BackendGripperModel {
  gripperModelId: number | string;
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

function mapGripperModel(model: BackendGripperModel): GripperModel {
  return {
    modelId: String(model.gripperModelId),
    manufacturer: model.manufacturer,
    modelName: model.modelName,
    payloadForceFitKg: model.payloadForceFitKg,
    strokeMm: model.strokeMm,
    gripForceMinN: model.gripForceMinN,
    gripForceMaxN: model.gripForceMaxN,
    gripSpeedMinMmS: model.gripSpeedMinMmS,
    gripSpeedMaxMmS: model.gripSpeedMaxMmS,
    gripWidthRangesJson: model.gripWidthRangesJson,
    weightKg: model.weightKg,
    mountType: model.mountType,
  };
}

export function getRobotModels() {
  return unwrap<{ items: RobotModel[] }>(http.get('/robot-models')).then((data) => data.items);
}

export function createRobotModel(payload: Partial<RobotModel>) {
  return unwrap<RobotModel>(http.post('/admin/robot-models', payload));
}

export function getGripperModels() {
  return unwrap<{ items: BackendGripperModel[] }>(http.get('/gripper-models'))
    .then((data) => data.items.map(mapGripperModel));
}

export function createGripperModel(payload: Partial<GripperModel>) {
  return unwrap<BackendGripperModel>(http.post('/admin/gripper-models', payload))
    .then(mapGripperModel);
}
