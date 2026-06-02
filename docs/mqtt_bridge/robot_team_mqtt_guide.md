# MQTT EC2 통합 가이드 — 로봇팀

> EC2 서버의 Mosquitto 브로커 하나로 통합합니다.  
> 로컬 Mosquitto를 내리고, `web_bridge`가 EC2로 직접 연결되도록 코드를 수정합니다.

---

## 브로커 접속 정보

| 항목 | 값 |
|------|----|
| Host | `k14s303.p.ssafy.io` |
| Port | `443` |
| Path | `/mqtt` |
| Transport | `websockets` (WSS) |
| Username | `omnikit` |
| Password | `qZbzmmAom9snpYD6DI4ijJPbN6mKXSJQ` |

---

## 수정 파일 목록

```
omni_kit/src/web/web_bridge/
├── config/web_bridge_params.yaml      ← 브로커 주소·인증 변경
├── web_bridge/mqtt_link.py            ← WebSocket transport 지원 추가
├── web_bridge/node.py                 ← 새 파라미터 선언 + MqttLink 전달
└── launch/web_bridge.launch.py        ← 새 launch arg 추가
```

---

## 1. 로컬 Mosquitto 종료

```bash
# Docker로 띄운 경우
docker stop mosquitto

# systemd 서비스인 경우
sudo systemctl stop mosquitto
```

---

## 2. `config/web_bridge_params.yaml` 수정

```yaml
web_bridge_node:
  ros__parameters:
    broker_host: k14s303.p.ssafy.io
    broker_port: 443
    mqtt_username: 'omnikit'
    mqtt_password: 'qZbzmmAom9snpYD6DI4ijJPbN6mKXSJQ'
    mqtt_transport: websockets
    mqtt_ws_path: /mqtt
    mqtt_keepalive_sec: 30
    robot_id: 2019350996
    # 이하 기존 설정 그대로 유지
```

---

## 3. `web_bridge/mqtt_link.py` 수정

`__init__` 시그니처에 `transport`, `ws_path` 파라미터를 추가하고 WebSocket 설정 블록을 삽입합니다.

```python
def __init__(
    self,
    host: str,
    port: int,
    client_id: str,
    keepalive: int = 30,
    username: str = "",
    password: str = "",
    clean_session: bool = True,
    transport: str = "tcp",      # 추가
    ws_path: str = "/mqtt",      # 추가
):
    self._host = host
    self._port = port
    self._keepalive = keepalive
    self._client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
        client_id=client_id,
        clean_session=clean_session,
        transport=transport,         # 추가
    )
    if transport == "websockets":    # 추가 (아래 3줄)
        self._client.ws_set_options(path=ws_path)
        self._client.tls_set()
    if username:
        self._client.username_pw_set(username, password)
```

---

## 4. `web_bridge/node.py` 수정

### 4-1. `declare_parameter` 목록에 추가

```python
self.declare_parameter("mqtt_transport", "tcp")
self.declare_parameter("mqtt_ws_path", "/mqtt")
```

### 4-2. MqttLink 생성 시 파라미터 전달

```python
self._mqtt = MqttLink(
    host=self._broker_host,
    port=self._broker_port,
    client_id=client_id,
    keepalive=self._mqtt_keepalive,
    username=self._mqtt_username,
    password=self._mqtt_password,
    transport=p("mqtt_transport").value,   # 추가
    ws_path=p("mqtt_ws_path").value,       # 추가
)
```

---

## 5. `launch/web_bridge.launch.py` 수정

### 5-1. launch argument 추가

```python
DeclareLaunchArgument("mqtt_transport", default_value="tcp"),
DeclareLaunchArgument("mqtt_ws_path", default_value="/mqtt"),
```

### 5-2. Node parameters에 추가

```python
parameters=[
    LaunchConfiguration("params_file"),
    {
        "broker_host":    LaunchConfiguration("broker_host"),
        "broker_port":    LaunchConfiguration("broker_port"),
        "robot_id":       LaunchConfiguration("robot_id"),
        "mqtt_username":  LaunchConfiguration("mqtt_username"),
        "mqtt_password":  LaunchConfiguration("mqtt_password"),
        "mqtt_transport": LaunchConfiguration("mqtt_transport"),   # 추가
        "mqtt_ws_path":   LaunchConfiguration("mqtt_ws_path"),     # 추가
    },
],
```

---

## 6. web_bridge 재시작

```bash
ros2 launch web_bridge web_bridge.launch.py
```

정상 연결 시 로그에 아래 메시지가 출력됩니다.

```
[web_bridge_node]: connecting mqtt://k14s303.p.ssafy.io:443 client_id=omnikit-bridge-2019350996
[web_bridge_node]: mqtt connected: k14s303.p.ssafy.io:443
[web_bridge_node]: subscribed: omnikit/2019350996/cmd/+
```

---

## 참고 — 변경하지 않아도 되는 것

| 항목 | 이유 |
|------|------|
| MQTT 토픽 구조 | `omnikit/2019350996/...` 그대로 유지 |
| ACL 권한 | EC2 `omnikit` 계정이 `omnikit/#`, `system/#` readwrite 허용 |
| 핸들러 코드 | `robot.py`, `job.py`, `gripper.py` 변경 없음 |
| envelope 포맷 | 서버-클라이언트 간 메시지 구조 동일 |

---

## 문의

인프라/서버 담당에게 문의하세요.
