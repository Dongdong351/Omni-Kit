from __future__ import annotations

from dataclasses import dataclass
import importlib
import json
import socket
import time
from types import ModuleType
from typing import Any

import numpy as np

from .config import BridgeConfig, CameraConfig, ClientConfig, DdsConfig
from .device_probe import firmware_matches


class NetworkModuleError(RuntimeError):
    """Raised when the RealSense Python modules are unavailable or incomplete."""


class NetworkConnectionError(RuntimeError):
    """Raised when the DDS device cannot be connected or streamed."""


class FrameReadError(RuntimeError):
    """Raised when a connected network device stops delivering valid frames."""


@dataclass(frozen=True)
class FrameIntrinsics:
    width: int
    height: int
    ppx: float
    ppy: float
    fx: float
    fy: float
    model: str
    coeffs: tuple[float, ...]


@dataclass(frozen=True)
class FrameExtrinsics:
    rotation: tuple[float, ...]
    translation: tuple[float, ...]


@dataclass(frozen=True)
class FrameBundle:
    color_image: np.ndarray
    depth_image: np.ndarray
    colorized_depth_image: np.ndarray | None
    aligned_depth_image: np.ndarray
    color_intrinsics: FrameIntrinsics
    depth_intrinsics: FrameIntrinsics
    depth_scale_m: float
    depth_to_color_extrinsics: FrameExtrinsics | None
    timestamp_ns: int


def load_realsense_module() -> ModuleType:
    try:
        return importlib.import_module("pyrealsense2")
    except ImportError as exc:
        raise NetworkModuleError(
            "pyrealsense2 is not installed. Rebuild librealsense with "
            "BUILD_WITH_DDS=ON and BUILD_PYTHON_BINDINGS=ON, or install an image "
            "that includes the DDS-enabled binding."
        ) from exc


def load_network_modules() -> tuple[ModuleType, ModuleType]:
    raise NetworkModuleError(
        "pyrealsense2_net network-device transport is deprecated for this project. "
        "Use DDS-enabled pyrealsense2 via load_realsense_module()."
    )


def _route_local_ip(remote_ip: str) -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((remote_ip, 9))
        return str(sock.getsockname()[0])


def _dds_interface_whitelist(bridge_config: BridgeConfig) -> tuple[str, ...]:
    if bridge_config.dds.interface_whitelist:
        return bridge_config.dds.interface_whitelist

    try:
        local_ip = _route_local_ip(bridge_config.edge_device.ip_address)
    except OSError:
        return ()
    if not local_ip or local_ip.startswith("127."):
        return ()
    return (local_ip,)


def dds_context_settings(config: BridgeConfig | DdsConfig) -> str:
    if isinstance(config, BridgeConfig):
        dds = config.dds
        interface_whitelist = _dds_interface_whitelist(config)
    else:
        dds = config
        interface_whitelist = dds.interface_whitelist

    dds_settings: dict[str, object] = {
        "enabled": True,
        "domain": dds.domain_id,
    }
    if interface_whitelist:
        dds_settings["udp"] = {
            "whitelist": list(interface_whitelist),
            "send-buffer-size": 16 * 1024 * 1024,
            "receive-buffer-size": 16 * 1024 * 1024,
            "max-message-size": 65500,
        }
    return json.dumps({"dds": dds_settings})


def pack_rgb_u32(rgb: np.ndarray) -> np.ndarray:
    rgb_u32 = rgb.astype(np.uint32, copy=False)
    return (
        (rgb_u32[:, 0] << 16)
        | (rgb_u32[:, 1] << 8)
        | rgb_u32[:, 2]
    )


def configure_pipeline_streams(config: Any, client: ClientConfig, rs_module: ModuleType) -> None:
    config.enable_stream(
        rs_module.stream.color,
        client.color.width,
        client.color.height,
        rs_module.format.rgb8,
        client.color.fps,
    )
    config.enable_stream(
        rs_module.stream.depth,
        client.depth.width,
        client.depth.height,
        rs_module.format.z16,
        client.depth.fps,
    )


def create_colorizer(client: ClientConfig, rs_module: ModuleType) -> Any | None:
    if not client.depth.colorizer.enable:
        return None
    return rs_module.colorizer()


def _colorize_depth_frame(depth_frame: Any, colorizer: Any | None) -> np.ndarray | None:
    if colorizer is None:
        return None

    if hasattr(colorizer, "colorize"):
        colorized_frame = colorizer.colorize(depth_frame)
    else:
        colorized_frame = colorizer.process(depth_frame)
    return np.asanyarray(colorized_frame.get_data()).copy()


@dataclass(frozen=True)
class DdsDeviceSelection:
    name: str
    serial_no: str
    firmware_version: str


def _device_info(device: Any, rs_module: ModuleType, field_name: str) -> str:
    info = getattr(rs_module.camera_info, field_name, None)
    if info is None:
        return ""
    try:
        if hasattr(device, "supports") and not device.supports(info):
            return ""
        return str(device.get_info(info)).strip()
    except Exception:
        return ""


def _query_devices(context: Any) -> list[Any]:
    if hasattr(context, "query_devices"):
        return list(context.query_devices())
    if hasattr(context, "devices"):
        return list(context.devices)
    return []


def _select_dds_device(
    devices: list[Any],
    *,
    camera: CameraConfig,
    rs_module: ModuleType,
) -> DdsDeviceSelection:
    matches: list[DdsDeviceSelection] = []
    for device in devices:
        name = _device_info(device, rs_module, "name")
        serial_no = _device_info(device, rs_module, "serial_number")
        firmware_version = _device_info(device, rs_module, "firmware_version")
        if camera.model.lower() not in name.lower():
            continue
        if camera.serial_no and serial_no != camera.serial_no:
            continue
        matches.append(
            DdsDeviceSelection(
                name=name or "Intel RealSense",
                serial_no=serial_no,
                firmware_version=firmware_version,
            )
        )

    if not matches:
        raise NetworkConnectionError(
            f"No remote {camera.model.upper()} DDS device discovered."
        )
    if not camera.serial_no and len(matches) != 1:
        summary = ", ".join(
            f"{device.name} serial={device.serial_no or 'unknown'}" for device in matches
        )
        raise NetworkConnectionError(
            "DDS discovery returned multiple matching RealSense devices; set "
            f"camera.serial_no in realsense_bridge.yaml. Discovered: {summary}"
        )

    selection = matches[0]
    if camera.firmware_version and selection.firmware_version and not firmware_matches(
        selection.firmware_version,
        camera.firmware_version,
    ):
        raise NetworkConnectionError(
            f"{selection.name} firmware {selection.firmware_version or 'unknown'} does not "
            f"match required {camera.firmware_version}."
        )
    return selection


def wait_for_dds_device(
    context: Any,
    *,
    camera: CameraConfig,
    rs_module: ModuleType,
    timeout_s: float,
) -> DdsDeviceSelection:
    deadline = time.monotonic() + timeout_s

    while True:
        try:
            devices = _query_devices(context)
            return _select_dds_device(devices, camera=camera, rs_module=rs_module)
        except NetworkConnectionError as exc:
            if "No remote" not in str(exc):
                raise
            if time.monotonic() >= deadline:
                raise NetworkConnectionError(
                    f"DDS discovery timed out after {timeout_s:.1f}s: {exc}"
                ) from exc
            time.sleep(0.5)


class DdsDeviceSession:
    def __init__(
        self,
        bridge_config: BridgeConfig,
        rs_module: ModuleType,
    ) -> None:
        self._bridge_config = bridge_config
        self._client = bridge_config.client
        self._camera = bridge_config.camera
        self._dds = bridge_config.dds
        self._rs = rs_module
        self._context: Any | None = None
        self._device: DdsDeviceSelection | None = None
        self._pipeline: Any | None = None
        self._align: Any | None = None
        self._colorizer: Any | None = None
        self._pipeline_profile: Any | None = None
        self._depth_scale_m = 0.001

    @classmethod
    def connect(
        cls,
        bridge_config: BridgeConfig,
        rs_module: ModuleType,
    ) -> "DdsDeviceSession":
        session = cls(bridge_config=bridge_config, rs_module=rs_module)
        session._open()
        return session

    def close(self) -> None:
        if self._pipeline is not None:
            try:
                self._pipeline.stop()
            except Exception:
                pass
        self._context = None
        self._device = None
        self._pipeline = None
        self._align = None
        self._colorizer = None
        self._pipeline_profile = None

    def _open(self) -> None:
        try:
            self._context = self._rs.context(dds_context_settings(self._bridge_config))
            self._device = wait_for_dds_device(
                self._context,
                camera=self._camera,
                rs_module=self._rs,
                timeout_s=self._client.connect_timeout_s,
            )
            self._pipeline = self._rs.pipeline(self._context)
            self._align = self._rs.align(self._rs.stream.color)
            self._colorizer = create_colorizer(self._client, self._rs)

            config = self._rs.config()
            configure_pipeline_streams(config, self._client, self._rs)
            if self._camera.serial_no:
                config.enable_device(self._camera.serial_no)

            self._pipeline_profile = self._pipeline.start(config)
            self._depth_scale_m = (
                self._pipeline_profile.get_device().first_depth_sensor().get_depth_scale()
            )
            self.wait_for_frames(timeout_ms=int(self._client.connect_timeout_s * 1000))
        except Exception as exc:
            self.close()
            raise NetworkConnectionError(
                f"failed to connect to RealSense DDS device on domain {self._dds.domain_id}: {exc}"
            ) from exc

    def wait_for_frames(self, timeout_ms: int) -> FrameBundle:
        if self._pipeline is None or self._align is None:
            raise FrameReadError("DDS device session is not connected.")

        try:
            frames = self._pipeline.wait_for_frames(timeout_ms)
            aligned_frames = self._align.process(frames)
            color_frame = frames.get_color_frame()
            depth_frame = frames.get_depth_frame()
            aligned_depth_frame = aligned_frames.get_depth_frame()
        except Exception as exc:
            raise FrameReadError(f"failed to read frames from DDS device: {exc}") from exc

        if not color_frame or not depth_frame or not aligned_depth_frame:
            raise FrameReadError("DDS device returned incomplete color/depth frames.")

        color_image = np.asanyarray(color_frame.get_data()).copy()
        depth_image = np.asanyarray(depth_frame.get_data()).copy()
        colorized_depth_image = _colorize_depth_frame(depth_frame, self._colorizer)
        aligned_depth_image = np.asanyarray(aligned_depth_frame.get_data()).copy()
        depth_to_color_extrinsics = _try_depth_to_color_extrinsics(depth_frame, color_frame)

        return FrameBundle(
            color_image=color_image,
            depth_image=depth_image,
            colorized_depth_image=colorized_depth_image,
            aligned_depth_image=aligned_depth_image,
            color_intrinsics=_intrinsics_from_frame(color_frame),
            depth_intrinsics=_intrinsics_from_frame(depth_frame),
            depth_scale_m=float(self._depth_scale_m),
            depth_to_color_extrinsics=depth_to_color_extrinsics,
            timestamp_ns=int(frames.get_timestamp() * 1_000_000),
        )


def _try_depth_to_color_extrinsics(depth_frame: Any, color_frame: Any) -> FrameExtrinsics | None:
    try:
        depth_profile = depth_frame.profile.as_video_stream_profile()
        color_profile = color_frame.profile.as_video_stream_profile()
        return _frame_extrinsics_from_rs(depth_profile.get_extrinsics_to(color_profile))
    except Exception:
        return None


def _frame_extrinsics_from_rs(extrinsics: Any) -> FrameExtrinsics:
    rotation = tuple(float(value) for value in extrinsics.rotation)
    translation = tuple(float(value) for value in extrinsics.translation)
    if len(rotation) != 9:
        raise ValueError("RealSense extrinsics rotation must contain 9 values.")
    if len(translation) != 3:
        raise ValueError("RealSense extrinsics translation must contain 3 values.")
    return FrameExtrinsics(rotation=rotation, translation=translation)


def _intrinsics_from_frame(frame: Any) -> FrameIntrinsics:
    intrinsics = frame.profile.as_video_stream_profile().get_intrinsics()
    model = getattr(intrinsics.model, "name", str(intrinsics.model))
    return FrameIntrinsics(
        width=int(intrinsics.width),
        height=int(intrinsics.height),
        ppx=float(intrinsics.ppx),
        ppy=float(intrinsics.ppy),
        fx=float(intrinsics.fx),
        fy=float(intrinsics.fy),
        model=str(model),
        coeffs=tuple(float(value) for value in intrinsics.coeffs),
    )
