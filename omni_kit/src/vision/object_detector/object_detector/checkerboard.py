from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from object_detector.transforms import Transform


DEFAULT_CHECKERBOARD_INNER_CORNERS = (15, 7)
DEFAULT_CHECKERBOARD_SQUARE_SIZE_M = 0.0155


@dataclass(frozen=True)
class CameraIntrinsics:
    camera_matrix: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
    dist_coeffs: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class CheckerboardSpec:
    columns: int
    rows: int
    square_size_m: float

    @classmethod
    def default(cls) -> "CheckerboardSpec":
        return cls(
            columns=DEFAULT_CHECKERBOARD_INNER_CORNERS[0],
            rows=DEFAULT_CHECKERBOARD_INNER_CORNERS[1],
            square_size_m=DEFAULT_CHECKERBOARD_SQUARE_SIZE_M,
        )

    @classmethod
    def from_mapping(cls, data: dict, *, base: "CheckerboardSpec | None" = None) -> "CheckerboardSpec":
        spec = base or cls.default()
        if "inner_corners" in data:
            corners = data["inner_corners"]
            if len(corners) != 2:
                raise ValueError("checkerboard.inner_corners must contain [columns, rows].")
            columns, rows = int(corners[0]), int(corners[1])
        else:
            columns = int(data.get("columns", data.get("cols", spec.columns)))
            rows = int(data.get("rows", spec.rows))

        square_size_m = float(data.get("square_size_m", data.get("square_m", spec.square_size_m)))
        if columns <= 1 or rows <= 1:
            raise ValueError("checkerboard must have at least 2x2 inner corners.")
        if square_size_m <= 0.0:
            raise ValueError("checkerboard.square_size_m must be positive.")
        return cls(columns=columns, rows=rows, square_size_m=square_size_m)

    @property
    def pattern_size(self) -> tuple[int, int]:
        return (self.columns, self.rows)


def parse_camera_intrinsics(data: dict) -> CameraIntrinsics:
    if "camera_matrix" in data:
        matrix_data = data["camera_matrix"]
        if len(matrix_data) == 9 and not isinstance(matrix_data[0], (list, tuple)):
            flat = [float(value) for value in matrix_data]
            matrix = (
                (flat[0], flat[1], flat[2]),
                (flat[3], flat[4], flat[5]),
                (flat[6], flat[7], flat[8]),
            )
        else:
            if len(matrix_data) != 3 or any(len(row) != 3 for row in matrix_data):
                raise ValueError("camera_matrix must be 3x3 or a flat 9-value row-major list.")
            matrix = tuple(tuple(float(value) for value in row) for row in matrix_data)
    else:
        fx = float(data["fx"])
        fy = float(data["fy"])
        cx = float(data["cx"])
        cy = float(data["cy"])
        matrix = ((fx, 0.0, cx), (0.0, fy, cy), (0.0, 0.0, 1.0))

    dist_coeffs = tuple(float(value) for value in data.get("dist_coeffs", data.get("distortion_coeffs", [])))
    if not dist_coeffs:
        dist_coeffs = (0.0, 0.0, 0.0, 0.0, 0.0)
    return CameraIntrinsics(camera_matrix=matrix, dist_coeffs=dist_coeffs)  # type: ignore[arg-type]


def checkerboard_object_points(spec: CheckerboardSpec) -> list[tuple[float, float, float]]:
    return [
        (col * spec.square_size_m, row * spec.square_size_m, 0.0)
        for row in range(spec.rows)
        for col in range(spec.columns)
    ]


def _require_cv2_numpy():
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError as exc:
        raise RuntimeError("OpenCV and NumPy are required for target pose estimation.") from exc
    return cv2, np


def _solvepnp_flag(cv2, flag: str | int | None):
    if flag is None:
        return cv2.SOLVEPNP_ITERATIVE
    if isinstance(flag, int):
        return flag
    name = str(flag).upper()
    if not name.startswith("SOLVEPNP_"):
        name = "SOLVEPNP_" + name
    if not hasattr(cv2, name):
        raise ValueError(f"unknown solvePnP flag: {flag!r}")
    return getattr(cv2, name)


def estimate_pose_from_points(
    object_points_m: Sequence[Sequence[float]],
    image_points_px: Sequence[Sequence[float]],
    camera: CameraIntrinsics,
    *,
    solvepnp_flag: str | int | None = None,
) -> tuple[Transform, float]:
    if len(object_points_m) != len(image_points_px):
        raise ValueError("object_points_m and image_points_px must contain the same number of points.")
    if len(object_points_m) < 4:
        raise ValueError("solvePnP calibration input requires at least 4 known target points.")

    cv2, np = _require_cv2_numpy()
    object_points = np.asarray(object_points_m, dtype=np.float32).reshape((-1, 3))
    image_points = np.asarray(image_points_px, dtype=np.float32).reshape((-1, 2))
    camera_matrix = np.asarray(camera.camera_matrix, dtype=np.float64)
    dist_coeffs = np.asarray(camera.dist_coeffs, dtype=np.float64)

    ok, rvec, tvec = cv2.solvePnP(
        object_points,
        image_points,
        camera_matrix,
        dist_coeffs,
        flags=_solvepnp_flag(cv2, solvepnp_flag),
    )
    if not ok:
        raise RuntimeError("solvePnP failed to estimate target pose.")

    rotation, _ = cv2.Rodrigues(rvec)
    projected, _ = cv2.projectPoints(object_points, rvec, tvec, camera_matrix, dist_coeffs)
    residual = projected.reshape((-1, 2)) - image_points
    reprojection_error_px = math.sqrt(float(np.mean(np.sum(residual * residual, axis=1))))
    transform = Transform.from_rotation_translation(rotation.tolist(), tvec.reshape(3).tolist())
    return transform, reprojection_error_px


def estimate_checkerboard_pose(
    image_path: str | Path,
    spec: CheckerboardSpec,
    camera: CameraIntrinsics,
    *,
    solvepnp_flag: str | int | None = None,
) -> tuple[Transform, float, int]:
    cv2, np = _require_cv2_numpy()
    path = Path(image_path)
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(f"unable to read checkerboard image: {path}")

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found, corners = cv2.findChessboardCorners(gray, spec.pattern_size, None)
    if not found:
        raise RuntimeError(f"checkerboard inner corners {spec.pattern_size} were not found in {path}")

    criteria = (
        cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
        30,
        0.001,
    )
    refined = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
    image_points = np.asarray(refined, dtype=np.float32).reshape((-1, 2))
    transform, reprojection_error_px = estimate_pose_from_points(
        checkerboard_object_points(spec),
        image_points.tolist(),
        camera,
        solvepnp_flag=solvepnp_flag,
    )
    return transform, reprojection_error_px, len(image_points)


def _find_checkerboard_corners(cv2: Any, gray: Any, spec: CheckerboardSpec, method: str) -> tuple[bool, Any]:
    if method == "classic":
        return cv2.findChessboardCorners(gray, spec.pattern_size, None)
    if method == "sb" and hasattr(cv2, "findChessboardCornersSB"):
        flags = cv2.CALIB_CB_NORMALIZE_IMAGE
        return cv2.findChessboardCornersSB(gray, spec.pattern_size, flags)
    return False, None


def write_checkerboard_debug_image(
    image_path: str | Path,
    output_path: str | Path,
    spec: CheckerboardSpec,
    *,
    try_swapped: bool = True,
) -> dict[str, Any]:
    """Write an OpenCV checkerboard detection overlay for field debugging."""
    cv2, _ = _require_cv2_numpy()
    path = Path(image_path)
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(f"unable to read checkerboard image: {path}")

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    attempts = []
    specs = [spec]
    if try_swapped and spec.columns != spec.rows:
        specs.append(CheckerboardSpec(columns=spec.rows, rows=spec.columns, square_size_m=spec.square_size_m))

    best: tuple[CheckerboardSpec, str, Any] | None = None
    for candidate in specs:
        for method in ("classic", "sb"):
            found, corners = _find_checkerboard_corners(cv2, gray, candidate, method)
            corner_count = int(len(corners)) if found and corners is not None else 0
            attempts.append(
                {
                    "method": method,
                    "inner_corners": list(candidate.pattern_size),
                    "found": bool(found),
                    "corner_count": corner_count,
                }
            )
            if found and corners is not None and best is None:
                best = (candidate, method, corners)

    overlay = image.copy()
    if best is not None:
        best_spec, best_method, best_corners = best
        cv2.drawChessboardCorners(overlay, best_spec.pattern_size, best_corners, True)
        status = f"FOUND {best_method} inner={best_spec.pattern_size} corners={len(best_corners)}"
        found = True
    else:
        status = f"NOT FOUND expected inner={spec.pattern_size}"
        found = False

    lines = [status]
    for attempt in attempts:
        mark = "ok" if attempt["found"] else "no"
        lines.append(f"{mark} {attempt['method']} inner={tuple(attempt['inner_corners'])} count={attempt['corner_count']}")

    panel_height = max(40, 28 * len(lines) + 12)
    canvas = cv2.copyMakeBorder(
        overlay,
        0,
        panel_height,
        0,
        0,
        cv2.BORDER_CONSTANT,
        value=(245, 245, 245),
    )
    y = overlay.shape[0] + 28
    for line in lines:
        cv2.putText(canvas, line, (16, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 4, cv2.LINE_AA)
        cv2.putText(canvas, line, (16, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 1, cv2.LINE_AA)
        y += 28

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(out), canvas):
        raise RuntimeError(f"failed to write checkerboard debug image: {out}")

    return {
        "checkerboard_detected": found,
        "debug_image_path": str(out),
        "attempts": attempts,
    }
