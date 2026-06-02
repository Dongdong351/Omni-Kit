-- 매 테스트 직전 truncate. 스키마는 유지, 데이터만 비운다.
-- 외래키 의존 역순으로 비우고, RESTART IDENTITY CASCADE 로 시퀀스 리셋.
TRUNCATE TABLE
    alert_receiver,
    alert,
    recipe_log,
    user_log,
    robot_recipe,
    recipe,
    waypoint,
    robot_status,
    gripper_status,
    robot_gripper_assignment,
    gripper,
    robot,
    gripper_model,
    robot_model,
    user_group,
    mfa_recovery_code,
    mfa_factor,
    login_session,
    device,
    "user",
    "group",
    site
RESTART IDENTITY CASCADE;
