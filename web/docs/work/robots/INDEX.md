<!-- index_updated: 2026-04-29 ; spec_files: API명세서.md ERD명세서.md schema_postgres.sql 화면명세서.md 프론트엔드_개발가이드.md -->

# robots

> Domain: robot control · models · features · tools · I/O · external devices · current status · safety limits · preset positions · Free Drive · SIMULATED adapter
>
> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`에만 있다. 라인이 어긋나면 헤더 텍스트로 grep:
> `grep -nE "^### (ROBOT|MODEL|FEATURE|TOOL|IO|DEVICE|SAFETY|PRESET)-[0-9]" spec/API명세서.md`

---

## SPEC SOURCES

```
SPEC      FILE                          PRIMARY_RANGES
api       spec/API명세서.md             §4 Robots L1270..L2719 ; §13 MQTT (HELD) L4399
erd       spec/ERD명세서.md             §4.4..4.12 ; §4.34 ; §4.46..4.47
ddl       spec/schema_postgres.sql      L274..L317 ; L319..L391 ; L590..L618 ; L733..L774
screens   spec/화면명세서.md            WS-002 / WS-003 / WS-019 / mobile
guide     spec/프론트엔드_개발가이드.md  §9 control UI · §10 3D monitoring
```

---

## API ENDPOINTS — `spec/API명세서.md` §4 Robots (L1270 start)

GROUP abbreviations: `ROBOT`=robot control · `MODEL`=robotModels · `FEATURE`=robotFeatures · `MAP`=robotModelFeatures · `TOOL`=robotTools · `TCONF`=toolConfigurations · `IO`=robotIoSignals · `DEVICE`=externalDevices · `IOMAP`=ioSignalMappings · `SAFETY`=robotSafetyLimits · `PRESET`=robotPresetPositions

```
GROUP   EP_ID              METHOD  PATH                                              LINE   NOTE
ROBOT   ROBOT-001          GET     /robots                                           1338   list
ROBOT   ROBOT-002          GET     /robots/{robotId}                                 1379   detail
ROBOT   ROBOT-003          GET     /robots/{robotId}/status                          1390   current status
ROBOT   ROBOT-004          POST    /robots/{robotId}/commands                        1450   ★ core control
ROBOT   ROBOT-005          POST    /robots/{robotId}/gripper/commands                1470   gripper
ROBOT   ROBOT-006          POST    /robots/{robotId}/stop                            1491   ★ stop (lock bypass)
ROBOT   ROBOT-007          POST    /robots                                           1612   link to user
ROBOT   ROBOT-008          PUT     /robots/{robotId}                                 1674   update
ROBOT   ROBOT-009          DELETE  /robots/{robotId}                                 1709   delete
ROBOT   ROBOT-010          POST    /admin/robots                                     1723   master register (admin)
ROBOT   ROBOT-011          PUT     /admin/robots/{robotId}                           1767   master update
ROBOT   ROBOT-012          POST    /robots/batch/commands                            1523   batch control
ROBOT   ROBOT-013          POST    /robots/batch/stop                                1573   ★ batch stop
ROBOT   ROBOT-014          POST    /admin/robots/simulated                           1808   SIMULATED register
ROBOT   ROBOT-015          POST    /robots/{robotId}/free-drive/enable               1858   ★ free drive ON (Idempotency)
ROBOT   ROBOT-016          POST    /robots/{robotId}/free-drive/disable              1922   free drive OFF
ROBOT   ROBOT-017          GET     /robots/{robotId}/free-drive                      1960   FD status
MODEL   MODEL-001          GET     /robot-models                                     1997   list
MODEL   MODEL-002          GET     /robot-models/{robotModelId}                      2058   detail
MODEL   MODEL-003          POST    /admin/robot-models                               2078   create (admin)
MODEL   MODEL-004          PUT     /admin/robot-models/{robotModelId}                2110   update
MODEL   MODEL-005          DELETE  /admin/robot-models/{robotModelId}                2123   delete
FEATURE FEATURE-001        GET     /robot-features                                   2132   list
FEATURE FEATURE-002        POST    /admin/robot-features                             2143   create
FEATURE FEATURE-003        PUT     /admin/robot-features/{robotFeatureId}            2161   update
FEATURE FEATURE-004        DELETE  /admin/robot-features/{robotFeatureId}            2170   delete
MAP     MODEL-FEATURE-001  PUT     /admin/robot-models/{robotModelId}/features       2178   model↔feature mapping
TOOL    TOOL-001           GET     /robots/{robotId}/tools                           2231   list applicable tools
TOOL    TOOL-002           POST    /admin/robot-tools                                2240   master register
TOOL    TOOL-003           POST    /robot-tools/{toolId}/configurations              2254   add TCP/Payload/CoG
TOOL    TOOL-004           GET     /admin/robot-tools                                2276   master list
TOOL    TOOL-005           GET     /robot-tools/{toolId}                             2286   detail
TOOL    TOOL-006           PUT     /admin/robot-tools/{toolId}                       2289   update
TOOL    TOOL-007           DELETE  /admin/robot-tools/{toolId}                       2294   delete
TCONF   TOOL-CONFIG-001    GET     /robot-tools/{toolId}/configurations              2301   list configs
TCONF   TOOL-CONFIG-002    PUT     /tool-configurations/{configurationId}            2304   update config
TCONF   TOOL-CONFIG-003    DELETE /tool-configurations/{configurationId}             2309   delete config
IO      IO-001             GET     /robots/{robotId}/io                              2315   list signals
IO      IO-002             PATCH   /robots/{robotId}/io/{signalId}                   2326   write OUTPUT
IO      IO-003             POST    /admin/robots/{robotId}/io-signals                2338   register signal
IO      IO-004             PUT     /admin/io-signals/{signalId}                      2354   update
IO      IO-005             DELETE  /admin/io-signals/{signalId}                      2359   delete
DEVICE  DEVICE-001         GET     /admin/external-devices                           2366   list
DEVICE  DEVICE-002         POST    /admin/external-devices                           2375   register
DEVICE  DEVICE-003         PUT     /admin/external-devices/{deviceId}                2389   update
DEVICE  DEVICE-004         DELETE  /admin/external-devices/{deviceId}                2394   delete
IOMAP   IO-MAP-001         POST    /admin/io-mappings                                2401   create mapping
IOMAP   IO-MAP-002         PUT     /admin/io-mappings/{mappingId}                    2416   update
IOMAP   IO-MAP-003         DELETE  /admin/io-mappings/{mappingId}                    2431   delete
SAFETY  SAFETY-001         GET     /robots/{robotId}/safety-limits                   2435   list
SAFETY  SAFETY-002         POST    /robots/{robotId}/safety-limits                   2470   register
SAFETY  SAFETY-003         GET     /safety-limits/{limitId}                          2514   detail
SAFETY  SAFETY-004         PUT     /safety-limits/{limitId}                          2520   update
SAFETY  SAFETY-005         PATCH   /safety-limits/{limitId}/enable                   2540   enable
SAFETY  SAFETY-006         PATCH   /safety-limits/{limitId}/disable                  2556   disable
SAFETY  SAFETY-007         DELETE  /safety-limits/{limitId}                          2569   delete
PRESET  PRESET-001         GET     /robots/{robotId}/preset-positions                2578   list
PRESET  PRESET-002         POST    /robots/{robotId}/preset-positions                2609   register
PRESET  PRESET-003         GET     /preset-positions/{presetId}                      2644   detail
PRESET  PRESET-004         PUT     /preset-positions/{presetId}                      2647   update
PRESET  PRESET-005         DELETE  /preset-positions/{presetId}                      2653   delete
PRESET  PRESET-006         POST    /preset-positions/{presetId}/recall               2657   ★ recall (Idempotency)
PRESET  PRESET-007         POST    /robots/{robotId}/preset-positions/{presetId}/teach 2697 overwrite from current
```

`★` = WS-003 실시간 제어에서 가장 자주 호출. Idempotency-Key 필수 EP는 NOTE에 명시.

---

## ERD ENTITIES — `spec/ERD명세서.md`

```
ENTITY                  SECTION    LINE   PK/FK_NOTES
robots                  §4.4       1035   PK id ; FK siteId,userId→siteMembers ; FK groupId→workerGroups ; soft delete deletedAt
robotModels             §4.5       1064   master ; soft delete deletedAt
robotFeatures           §4.6       1089   master enum (PICK/MOVE/GRIPPER_CONTROL/...)
robotModelFeatures      §4.7       1104   M2M (robotModelId × robotFeatureId) ; enabled flag
robotTools              §4.8       1122   per-model tools
toolConfigurations      §4.9       1138   TCP/Payload/CoG ; isDefault per tool
robotIoSignals          §4.10      1161   per-robot IO ports ; UNIQUE (robotId, portName)
externalDevices         §4.11      1177   CNC/CONVEYOR/SENSOR/PLC/CUSTOM
ioSignalMappings        §4.12      1193   robotIoSignal × externalDevice
robotCurrentStatus      §4.34      1585   PK robotId (1:1) ; freeDriveActive + 3 cols (NULL when inactive)
robotSafetyLimits       §4.46      1846   6 limit_type × 3 enforcement
robotPresetPositions    §4.47      1876   per-robot ; partial UNIQUE (robotId WHERE isHome=true)
```

---

## DDL TABLES — `spec/schema_postgres.sql`

```
TABLE                          LINE
robot_models                   274
robot_features                 291
robots                         300
robot_model_features           319
robot_tools                    328
tool_configurations            339
robot_io_signals               356
external_devices               370
io_signal_mappings             381
robot_current_status           590
robot_safety_limits            733
robot_preset_positions         750
```

---

## FRONTEND SCREENS — `spec/화면명세서.md`

```
SCREEN_ID  TITLE                          LINE   ROLE                       WS_EVENTS
WS-002     메인 대시보드                  132    all                        robot.status.updated
WS-003     실시간 제어 ★ heaviest         152    admin/manager/worker       robot.status.updated
WS-019     Tool · I/O 설정                439    admin                      -
mobile     로봇 선택 + 정지               470    admin (site) / mgr (group) robot.status.updated
```

---

## POLICIES (treat as rules, not suggestions)

```
P-ROB-01  MQTT held in MVP-1 → SIMULATED adapter mocks robotCurrentStatus and broadcasts via WebSocket
P-ROB-02  connectionMode IN ('REAL','SIMULATED') ; SIM serial prefix 'SIM-' ; visible badge
P-ROB-03  Job execute target MUST satisfy robots.userId == requester (admin/manager NO override)
P-ROB-04  Manager stop/announce scope = robots.groupId == manager.siteMembers.groupId
P-ROB-05  Per-robot advisory lock (pg_try_advisory_xact_lock(robotId)) on motion APIs ; stop bypasses
P-ROB-06  Free Drive active → reject JOB_EXECUTE / ROBOT_COMMAND / GRIPPER_COMMAND with ROBOT_010 ; single-user
P-ROB-07  Both TCP coords AND joint angles NOT NULL ; server fills missing via FK/IK ; execution prefers joint angles
P-ROB-08  ROBOT-015 (FD enable) requires Idempotency-Key + confirmText="ENABLE_FREE_DRIVE"
P-ROB-09  PRESET-006 (recall) requires Idempotency-Key (scope=PRESET_RECALL) + safety re-check
P-ROB-10  SAFETY-002 rejects with SAFETY_002 if limit exceeds robotModels spec maxima
P-ROB-11  PHONE device_type rejected on robot motion EPs with CLIENT_006 (e.g. ROBOT-004/005/015/016) ; full whitelist authoritative in clients/INDEX.md
```

---

## ERROR CODES

```
ROBOT_001  not found                ROBOT_002  command rejected
ROBOT_003  no running execution     ROBOT_004  serial not in master DB
ROBOT_005  already linked           ROBOT_006  model not found
ROBOT_007  feature not found        ROBOT_008  unreachable (IK fail)
ROBOT_009  FD not supported         ROBOT_010  FD precondition failed
ROBOT_011  FD already active        ROBOT_012  FD not active
TOOL_001/002 · IO_001..003 · SAFETY_001/002 · PRESET_001
```

---

## STATUS (2026-04-29)

```
BE                  not started         ~60..90h
SIMULATED adapter   not started         ~8..12h (MVP-1 critical)
MQTT                HELD                +15..20h when team aligns
FE                  wireframe only      ~16..24h (WS-003 alone)
owner               이지언
```

---

## CROSS-REFS

```
jobs           execute on assigned robot only ; jointAngles preferred at runtime
executions     SIMULATED adapter advances step logs + WS broadcast
stt            voiceCommandLogs is robots-cross
alerts         errorCode RB-* / GR-* domain codes (separate from HTTP error.code)
websocket      robot.status.updated event
common         idempotency scopes + advisory lock + IK/FK service
```
