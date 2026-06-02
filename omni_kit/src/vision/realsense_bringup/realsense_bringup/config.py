from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import os
from pathlib import Path

import yaml


SUPPORTED_CAMERA_MODEL = "d415"
SUPPORTED_EDGE_MODEL = "jetson_orin_nano"
SUPPORTED_TRANSPORT = "dds_adapter"
DEFAULT_D415_FIRMWARE_VERSION = "5.17.0.10"
DEFAULT_CONFIG_ENV = "REALSENSE_BRIDGE_CONFIG"
DEFAULT_CONFIG_RELATIVE = Path("omni_kit/config/network/realsense_bridge.yaml")


class ConfigError(RuntimeError):
    """Raised when the RealSense bridge configuration is missing or invalid."""


@dataclass(frozen=True)
class EdgeDeviceConfig:
    model: str
    ethernet_interface: str
    ip_cidr: str
    gateway: str

    @property
    def ip_address(self) -> str:
        return str(ipaddress.ip_interface(self.ip_cidr).ip)


@dataclass(frozen=True)
class CameraConfig:
    model: str
    serial_no: str
    firmware_version: str


@dataclass(frozen=True)
class ServerConfig:
    adapter_binary: str
    sniffer_binary: str
    enumerate_binary: str
    respawn_delay_s: float


@dataclass(frozen=True)
class DdsConfig:
    domain_id: int
    interface_whitelist: tuple[str, ...] = ()


@dataclass(frozen=True)
class StreamConfig:
    width: int
    height: int
    fps: int


@dataclass(frozen=True)
class ColorizerConfig:
    enable: bool


@dataclass(frozen=True)
class DepthConfig:
    width: int
    height: int
    fps: int
    colorizer: ColorizerConfig


@dataclass(frozen=True)
class FrameIdsConfig:
    color: str
    depth: str
    pointcloud: str


@dataclass(frozen=True)
class PointCloudConfig:
    enable: bool
    max_hz: float


@dataclass(frozen=True)
class ClientConfig:
    namespace: str
    connect_timeout_s: float
    retry_interval_s: float
    qos_profile: str
    color: StreamConfig
    depth: DepthConfig
    frame_ids: FrameIdsConfig
    pointcloud: PointCloudConfig


@dataclass(frozen=True)
class BridgeConfig:
    path: Path
    transport: str
    edge_device: EdgeDeviceConfig
    camera: CameraConfig
    dds: DdsConfig
    server: ServerConfig
    client: ClientConfig


def _normalize_slug(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def _normalize_namespace(value: str) -> str:
    return value.strip().strip("/")


def _coerce_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off", ""}:
            return False
    return bool(value)


def _coerce_string_tuple(value: object) -> tuple[str, ...]:
    if value in (None, ""):
        return ()
    if isinstance(value, str):
        return (value.strip(),) if value.strip() else ()
    if isinstance(value, (list, tuple)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return (str(value).strip(),) if str(value).strip() else ()


def default_config_path() -> Path:
    env_value = os.environ.get(DEFAULT_CONFIG_ENV, "").strip()
    if env_value:
        return Path(env_value).expanduser().resolve()

    for parent in Path(__file__).resolve().parents:
        candidate = parent / DEFAULT_CONFIG_RELATIVE
        if candidate.is_file():
            return candidate.resolve()

    raise ConfigError(
        "Could not locate realsense_bridge.yaml. Set REALSENSE_BRIDGE_CONFIG "
        "or create omni_kit/config/network/realsense_bridge.yaml."
    )


def load_bridge_config(config_file: str | Path | None = None) -> BridgeConfig:
    path = (
        default_config_path()
        if config_file in (None, "")
        else Path(config_file).expanduser().resolve()
    )
    if not path.is_file():
        raise ConfigError(f"Bridge config not found: {path}")

    with path.open(encoding="utf-8") as handle:
        payload = yaml.safe_load(handle) or {}

    edge_payload = payload.get("edge_device") or {}
    camera_payload = payload.get("camera") or {}
    dds_payload = payload.get("dds") or {}
    server_payload = payload.get("server") or {}
    client_payload = payload.get("client") or {}
    color_payload = client_payload.get("color") or {}
    depth_payload = client_payload.get("depth") or {}
    depth_colorizer_payload = depth_payload.get("colorizer") or {}
    frame_payload = client_payload.get("frame_ids") or {}
    pointcloud_payload = client_payload.get("pointcloud") or {}

    transport = _normalize_slug(str(payload.get("transport", "")))

    edge = EdgeDeviceConfig(
        model=_normalize_slug(str(edge_payload.get("model", ""))),
        ethernet_interface=str(edge_payload.get("ethernet_interface", "")).strip(),
        ip_cidr=str(edge_payload.get("ip_cidr", "")).strip(),
        gateway=str(edge_payload.get("gateway", "")).strip(),
    )
    camera = CameraConfig(
        model=_normalize_slug(str(camera_payload.get("model", ""))),
        serial_no=str(camera_payload.get("serial_no", "")).strip(),
        firmware_version=str(
            camera_payload.get("firmware_version", DEFAULT_D415_FIRMWARE_VERSION)
        ).strip(),
    )
    dds = DdsConfig(
        domain_id=int(dds_payload.get("domain_id", 0)),
        interface_whitelist=_coerce_string_tuple(dds_payload.get("interface_whitelist")),
    )
    server = ServerConfig(
        adapter_binary=str(server_payload.get("adapter_binary", "")).strip(),
        sniffer_binary=str(server_payload.get("sniffer_binary", "")).strip(),
        enumerate_binary=str(server_payload.get("enumerate_binary", "")).strip(),
        respawn_delay_s=float(server_payload.get("respawn_delay_s", 0.0)),
    )
    client = ClientConfig(
        namespace=_normalize_namespace(str(client_payload.get("namespace", ""))),
        connect_timeout_s=float(client_payload.get("connect_timeout_s", 0.0)),
        retry_interval_s=float(client_payload.get("retry_interval_s", 0.0)),
        qos_profile=_normalize_slug(str(client_payload.get("qos_profile", ""))),
        color=StreamConfig(
            width=int(color_payload.get("width", 0)),
            height=int(color_payload.get("height", 0)),
            fps=int(color_payload.get("fps", 0)),
        ),
        depth=DepthConfig(
            width=int(depth_payload.get("width", 0)),
            height=int(depth_payload.get("height", 0)),
            fps=int(depth_payload.get("fps", 0)),
            colorizer=ColorizerConfig(
                enable=_coerce_bool(depth_colorizer_payload.get("enable", False)),
            ),
        ),
        frame_ids=FrameIdsConfig(
            color=str(frame_payload.get("color", "")).strip(),
            depth=str(frame_payload.get("depth", "")).strip(),
            pointcloud=str(frame_payload.get("pointcloud", "")).strip(),
        ),
        pointcloud=PointCloudConfig(
            enable=_coerce_bool(pointcloud_payload.get("enable", True)),
            max_hz=float(pointcloud_payload.get("max_hz", 10.0)),
        ),
    )

    _validate_config(path, transport, edge, camera, dds, server, client)
    return BridgeConfig(
        path=path,
        transport=transport,
        edge_device=edge,
        camera=camera,
        dds=dds,
        server=server,
        client=client,
    )


def _validate_config(
    path: Path,
    transport: str,
    edge: EdgeDeviceConfig,
    camera: CameraConfig,
    dds: DdsConfig,
    server: ServerConfig,
    client: ClientConfig,
) -> None:
    if transport != SUPPORTED_TRANSPORT:
        raise ConfigError(
            f"{path}: transport must be '{SUPPORTED_TRANSPORT}', got '{transport}'."
        )

    if edge.model != SUPPORTED_EDGE_MODEL:
        raise ConfigError(
            f"{path}: edge_device.model must be '{SUPPORTED_EDGE_MODEL}', got '{edge.model}'."
        )
    if not edge.ethernet_interface:
        raise ConfigError(f"{path}: edge_device.ethernet_interface is required.")
    if not edge.ip_cidr:
        raise ConfigError(f"{path}: edge_device.ip_cidr is required.")
    try:
        ipaddress.ip_interface(edge.ip_cidr)
    except ValueError as exc:
        raise ConfigError(f"{path}: edge_device.ip_cidr must be a valid CIDR address.") from exc
    if not edge.gateway:
        raise ConfigError(f"{path}: edge_device.gateway is required.")
    if edge.gateway != "0.0.0.0":
        try:
            ipaddress.ip_address(edge.gateway)
        except ValueError as exc:
            raise ConfigError(f"{path}: edge_device.gateway must be a valid IP address.") from exc

    if camera.model != SUPPORTED_CAMERA_MODEL:
        raise ConfigError(
            f"{path}: camera.model must be '{SUPPORTED_CAMERA_MODEL}', got '{camera.model}'."
        )
    if not camera.firmware_version:
        raise ConfigError(f"{path}: camera.firmware_version is required.")

    if dds.domain_id < 0 or dds.domain_id > 232:
        raise ConfigError(f"{path}: dds.domain_id must be in range 0..232.")
    for address in dds.interface_whitelist:
        try:
            ipaddress.ip_address(address)
        except ValueError as exc:
            raise ConfigError(
                f"{path}: dds.interface_whitelist entries must be valid IP addresses."
            ) from exc

    if not server.adapter_binary:
        raise ConfigError(f"{path}: server.adapter_binary is required.")
    if not server.sniffer_binary:
        raise ConfigError(f"{path}: server.sniffer_binary is required.")
    if not server.enumerate_binary:
        raise ConfigError(f"{path}: server.enumerate_binary is required.")
    if server.respawn_delay_s <= 0:
        raise ConfigError(f"{path}: server.respawn_delay_s must be > 0.")

    if not client.namespace:
        raise ConfigError(f"{path}: client.namespace is required.")
    if client.connect_timeout_s <= 0:
        raise ConfigError(f"{path}: client.connect_timeout_s must be > 0.")
    if client.retry_interval_s <= 0:
        raise ConfigError(f"{path}: client.retry_interval_s must be > 0.")
    if client.qos_profile not in {"sensor_data", "system_default"}:
        raise ConfigError(
            f"{path}: client.qos_profile must be 'sensor_data' or 'system_default'."
        )

    for stream_name, stream in (("color", client.color), ("depth", client.depth)):
        if stream.width <= 0:
            raise ConfigError(f"{path}: client.{stream_name}.width must be > 0.")
        if stream.height <= 0:
            raise ConfigError(f"{path}: client.{stream_name}.height must be > 0.")
        if stream.fps <= 0:
            raise ConfigError(f"{path}: client.{stream_name}.fps must be > 0.")

    if not client.frame_ids.color:
        raise ConfigError(f"{path}: client.frame_ids.color is required.")
    if not client.frame_ids.depth:
        raise ConfigError(f"{path}: client.frame_ids.depth is required.")
    if not client.frame_ids.pointcloud:
        raise ConfigError(f"{path}: client.frame_ids.pointcloud is required.")
    if client.pointcloud.max_hz <= 0:
        raise ConfigError(f"{path}: client.pointcloud.max_hz must be > 0.")
