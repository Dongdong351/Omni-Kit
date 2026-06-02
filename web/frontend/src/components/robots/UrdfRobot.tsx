import { useEffect, useState } from 'react';
import { LoadingManager, Mesh, MeshStandardMaterial, Object3D } from 'three';
import { ColladaLoader } from 'three/examples/jsm/loaders/ColladaLoader.js';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import URDFLoader, { type URDFRobot as LoadedURDFRobot } from 'urdf-loader';

const JOINT_NAMES = [
  'shoulder_pan_joint',
  'shoulder_lift_joint',
  'elbow_joint',
  'wrist_1_joint',
  'wrist_2_joint',
  'wrist_3_joint',
] as const;

export type Ur5JointName = (typeof JOINT_NAMES)[number];

interface UrdfRobotProps {
  url: string;
  jointPositions?: number[];
  jointValues?: Partial<Record<Ur5JointName, number>>;
}

export function UrdfRobot({ url, jointPositions, jointValues }: UrdfRobotProps) {
  const [robot, setRobot] = useState<LoadedURDFRobot | null>(null);

  useEffect(() => {
    const manager = new LoadingManager();
    const loader = new URDFLoader(manager);
    let cancelled = false;

    loader.loadMeshCb = (path, meshManager, done) => {
      if (path.endsWith('.dae')) {
        new ColladaLoader(meshManager).load(path, (result) => done(result.scene));
        return;
      }
      if (path.endsWith('.stl')) {
        new STLLoader(meshManager).load(path, (geometry) => {
          done(new Mesh(geometry, new MeshStandardMaterial({ color: 'silver' })));
        });
        return;
      }
      done(new Object3D());
    };

    loader.load(url, (loaded) => {
      if (cancelled) return;
      loaded.rotation.x = -Math.PI / 2;
      setRobot(loaded);
    });

    return () => {
      cancelled = true;
      setRobot(null);
    };
  }, [url]);

  useEffect(() => {
    if (!robot) return;
    if (jointPositions) {
      JOINT_NAMES.forEach((name, index) => {
        const value = jointPositions[index];
        if (typeof value === 'number') {
          robot.joints[name]?.setJointValue(value);
        }
      });
    }
    if (jointValues) {
      JOINT_NAMES.forEach((name) => {
        const value = jointValues[name];
        if (typeof value === 'number') {
          robot.joints[name]?.setJointValue(value);
        }
      });
    }
  }, [robot, jointPositions, jointValues]);

  return robot ? <primitive object={robot} /> : null;
}
