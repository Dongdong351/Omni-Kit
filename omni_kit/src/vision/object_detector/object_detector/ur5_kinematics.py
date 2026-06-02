from __future__ import annotations

import math
from typing import Mapping, Sequence

from object_detector.transforms import Transform


JOINT_NAMES = (
    "shoulder_pan_joint",
    "shoulder_lift_joint",
    "elbow_joint",
    "wrist_1_joint",
    "wrist_2_joint",
    "wrist_3_joint",
)

PICK_READY_JOINT_POSITIONS_RAD = (
    0.0,
    -math.pi / 2.0,
    math.pi / 2.0,
    -math.pi / 2.0,
    -math.pi / 2.0,
    0.0,
)

# Nominal UR5 CB-series DH parameters in meters. Site-specific controller
# calibration can differ slightly; callers may provide T_base_tool0 directly
# when calibrated FK from MoveIt/controller is available.
UR5_NOMINAL_DH = (
    (0.0, math.pi / 2.0, 0.089159),
    (-0.42500, 0.0, 0.0),
    (-0.39225, 0.0, 0.0),
    (0.0, math.pi / 2.0, 0.10915),
    (0.0, -math.pi / 2.0, 0.09465),
    (0.0, 0.0, 0.08230),
)


def ordered_joint_positions(joint_positions: Sequence[float] | Mapping[str, float]) -> tuple[float, ...]:
    if isinstance(joint_positions, Mapping):
        missing = [name for name in JOINT_NAMES if name not in joint_positions]
        if missing:
            raise ValueError(f"joint_positions_rad is missing joints: {', '.join(missing)}")
        return tuple(float(joint_positions[name]) for name in JOINT_NAMES)

    if len(joint_positions) != 6:
        raise ValueError("joint_positions_rad must contain exactly 6 values in UR5 joint order.")
    return tuple(float(value) for value in joint_positions)


def ordered_joint_positions_from_names(
    names: Sequence[str],
    positions: Sequence[float],
    *,
    joint_names: Sequence[str] = JOINT_NAMES,
) -> tuple[float, ...]:
    if len(names) != len(positions):
        raise ValueError("joint state names and positions must have the same length.")
    mapping = {str(name): float(position) for name, position in zip(names, positions)}
    missing = [name for name in joint_names if name not in mapping]
    if missing:
        raise ValueError(f"joint state is missing joints: {', '.join(missing)}")
    return tuple(mapping[name] for name in joint_names)


def _dh_transform(theta: float, a_m: float, alpha_rad: float, d_m: float) -> Transform:
    ct = math.cos(theta)
    st = math.sin(theta)
    ca = math.cos(alpha_rad)
    sa = math.sin(alpha_rad)
    return Transform.from_rotation_translation(
        (
            (ct, -st * ca, st * sa),
            (st, ct * ca, -ct * sa),
            (0.0, sa, ca),
        ),
        (a_m * ct, a_m * st, d_m),
    )


def base_to_tool0_from_joints(joint_positions_rad: Sequence[float] | Mapping[str, float]) -> Transform:
    joints = ordered_joint_positions(joint_positions_rad)
    transform = Transform.identity()
    for joint, (a_m, alpha_rad, d_m) in zip(joints, UR5_NOMINAL_DH):
        transform = transform.compose(_dh_transform(joint, a_m, alpha_rad, d_m))
    return transform
