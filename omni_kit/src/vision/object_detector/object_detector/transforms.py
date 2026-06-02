from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence


Matrix3 = tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
Vector3 = tuple[float, float, float]
Quaternion = tuple[float, float, float, float]


def _vector3(values: Sequence[float], name: str) -> Vector3:
    if len(values) != 3:
        raise ValueError(f"{name} must contain exactly 3 values.")
    return (float(values[0]), float(values[1]), float(values[2]))


def _matrix3(values: Sequence[Sequence[float]], name: str) -> Matrix3:
    if len(values) != 3 or any(len(row) != 3 for row in values):
        raise ValueError(f"{name} must be a 3x3 matrix.")
    return (
        (float(values[0][0]), float(values[0][1]), float(values[0][2])),
        (float(values[1][0]), float(values[1][1]), float(values[1][2])),
        (float(values[2][0]), float(values[2][1]), float(values[2][2])),
    )


def _matmul3(left: Matrix3, right: Matrix3) -> Matrix3:
    return tuple(
        tuple(sum(left[r][k] * right[k][c] for k in range(3)) for c in range(3))
        for r in range(3)
    )  # type: ignore[return-value]


def _matvec3(matrix: Matrix3, vector: Vector3) -> Vector3:
    return tuple(
        sum(matrix[r][c] * vector[c] for c in range(3)) for r in range(3)
    )  # type: ignore[return-value]


def _transpose3(matrix: Matrix3) -> Matrix3:
    return tuple(tuple(matrix[c][r] for c in range(3)) for r in range(3))  # type: ignore[return-value]


def _normalize_quaternion_xyzw(quaternion_xyzw: Sequence[float]) -> Quaternion:
    if len(quaternion_xyzw) != 4:
        raise ValueError("rotation_xyzw must contain exactly 4 values.")
    qx, qy, qz, qw = (float(value) for value in quaternion_xyzw)
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if norm <= 0.0:
        raise ValueError("rotation_xyzw must not be a zero-length quaternion.")
    return (qx / norm, qy / norm, qz / norm, qw / norm)


def quaternion_xyzw_to_matrix(quaternion_xyzw: Sequence[float]) -> Matrix3:
    qx, qy, qz, qw = _normalize_quaternion_xyzw(quaternion_xyzw)
    xx = qx * qx
    yy = qy * qy
    zz = qz * qz
    xy = qx * qy
    xz = qx * qz
    yz = qy * qz
    wx = qw * qx
    wy = qw * qy
    wz = qw * qz

    return (
        (1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy)),
        (2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)),
        (2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy)),
    )


def matrix_to_quaternion_xyzw(matrix: Sequence[Sequence[float]]) -> Quaternion:
    rot = _matrix3(matrix, "rotation_matrix")
    m00, m01, m02 = rot[0]
    m10, m11, m12 = rot[1]
    m20, m21, m22 = rot[2]
    trace = m00 + m11 + m22

    if trace > 0.0:
        scale = math.sqrt(trace + 1.0) * 2.0
        qw = 0.25 * scale
        qx = (m21 - m12) / scale
        qy = (m02 - m20) / scale
        qz = (m10 - m01) / scale
    elif m00 > m11 and m00 > m22:
        scale = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        qw = (m21 - m12) / scale
        qx = 0.25 * scale
        qy = (m01 + m10) / scale
        qz = (m02 + m20) / scale
    elif m11 > m22:
        scale = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        qw = (m02 - m20) / scale
        qx = (m01 + m10) / scale
        qy = 0.25 * scale
        qz = (m12 + m21) / scale
    else:
        scale = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        qw = (m10 - m01) / scale
        qx = (m02 + m20) / scale
        qy = (m12 + m21) / scale
        qz = 0.25 * scale

    return _normalize_quaternion_xyzw((qx, qy, qz, qw))


@dataclass(frozen=True)
class Transform:
    """Rigid transform mapping child-frame coordinates into parent-frame coordinates."""

    rotation: Matrix3
    translation: Vector3

    @classmethod
    def identity(cls) -> "Transform":
        return cls(
            rotation=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            translation=(0.0, 0.0, 0.0),
        )

    @classmethod
    def from_rotation_translation(
        cls,
        rotation: Sequence[Sequence[float]],
        translation: Sequence[float],
    ) -> "Transform":
        return cls(rotation=_matrix3(rotation, "rotation"), translation=_vector3(translation, "translation"))

    @classmethod
    def from_quaternion_translation(
        cls,
        quaternion_xyzw: Sequence[float],
        translation: Sequence[float],
    ) -> "Transform":
        return cls(rotation=quaternion_xyzw_to_matrix(quaternion_xyzw), translation=_vector3(translation, "translation"))

    @classmethod
    def from_matrix4(cls, matrix: Sequence[Sequence[float]] | Sequence[float]) -> "Transform":
        if len(matrix) == 16 and not isinstance(matrix[0], (list, tuple)):  # type: ignore[index]
            flat = [float(value) for value in matrix]  # type: ignore[arg-type]
            rows = [flat[0:4], flat[4:8], flat[8:12], flat[12:16]]
        else:
            rows = [[float(value) for value in row] for row in matrix]  # type: ignore[union-attr]

        if len(rows) != 4 or any(len(row) != 4 for row in rows):
            raise ValueError("matrix must be a 4x4 matrix or a flat 16-value row-major list.")
        return cls.from_rotation_translation(
            [row[:3] for row in rows[:3]],
            [rows[0][3], rows[1][3], rows[2][3]],
        )

    def inverse(self) -> "Transform":
        inv_rotation = _transpose3(self.rotation)
        rotated = _matvec3(inv_rotation, self.translation)
        return Transform(
            rotation=inv_rotation,
            translation=(-rotated[0], -rotated[1], -rotated[2]),
        )

    def compose(self, other: "Transform") -> "Transform":
        rotation = _matmul3(self.rotation, other.rotation)
        translated = _matvec3(self.rotation, other.translation)
        return Transform(
            rotation=rotation,
            translation=(
                translated[0] + self.translation[0],
                translated[1] + self.translation[1],
                translated[2] + self.translation[2],
            ),
        )

    def transform_point(self, point: Sequence[float]) -> Vector3:
        vec = _vector3(point, "point")
        rotated = _matvec3(self.rotation, vec)
        return (
            rotated[0] + self.translation[0],
            rotated[1] + self.translation[1],
            rotated[2] + self.translation[2],
        )

    def quaternion_xyzw(self) -> Quaternion:
        return matrix_to_quaternion_xyzw(self.rotation)

    def matrix4(self) -> list[list[float]]:
        return [
            [self.rotation[0][0], self.rotation[0][1], self.rotation[0][2], self.translation[0]],
            [self.rotation[1][0], self.rotation[1][1], self.rotation[1][2], self.translation[1]],
            [self.rotation[2][0], self.rotation[2][1], self.rotation[2][2], self.translation[2]],
            [0.0, 0.0, 0.0, 1.0],
        ]

    def as_yaml_fields(self) -> dict[str, list[float]]:
        return {
            "translation_m": [float(value) for value in self.translation],
            "rotation_xyzw": [float(value) for value in self.quaternion_xyzw()],
        }


def transform_from_mapping(data: dict, *, field_name: str = "transform") -> Transform:
    if "matrix" in data:
        return Transform.from_matrix4(data["matrix"])
    if "matrix4x4" in data:
        return Transform.from_matrix4(data["matrix4x4"])
    if "rotation_xyzw" in data and "translation_m" in data:
        return Transform.from_quaternion_translation(data["rotation_xyzw"], data["translation_m"])
    if "rotation_matrix" in data and "translation_m" in data:
        return Transform.from_rotation_translation(data["rotation_matrix"], data["translation_m"])
    raise ValueError(
        f"{field_name} must provide matrix/matrix4x4 or translation_m with rotation_xyzw/rotation_matrix."
    )


def rotation_angle_deg(left: Transform, right: Transform) -> float:
    relative = left.inverse().compose(right)
    trace = sum(relative.rotation[index][index] for index in range(3))
    cosine = max(-1.0, min(1.0, (trace - 1.0) * 0.5))
    return math.degrees(math.acos(cosine))


def average_quaternion_xyzw(quaternions: Iterable[Sequence[float]]) -> Quaternion:
    iterator = iter(quaternions)
    first = _normalize_quaternion_xyzw(next(iterator))
    total = [first[0], first[1], first[2], first[3]]

    for quaternion in iterator:
        current = _normalize_quaternion_xyzw(quaternion)
        dot = sum(total[index] * current[index] for index in range(4))
        sign = -1.0 if dot < 0.0 else 1.0
        for index in range(4):
            total[index] += sign * current[index]

    return _normalize_quaternion_xyzw(total)
