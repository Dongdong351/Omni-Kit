# v4 티칭 흐름의 sub-job step. compose_program이 종합해 program으로 저장한다.
# kind에 따라 사용 필드가 달라짐 — 다른 필드는 default(0 / 빈 문자열) 박음.
#
# 단위 정책 (PROJECT_BRIEF §8 정합): 길이 mm, 힘 N. 사람·LLM 친화 단위.
# LLM tool은 cm 입력 → 핸들러에서 mm 변환 후 본 step에 박음.

uint32 subjob_id
string kind                    # "grasp" | "relative_move" | "vision_correct" |
                               # "release" | "move_to_waypoint"

# kind = "grasp" / "vision_correct" / "move_to_waypoint" 사용
string reference_waypoint

# kind = "relative_move" 사용 (tool frame 기준)
string direction               # "up" | "down" | "left" | "right" | "forward" | "back"
float64 distance_mm

# kind = "grasp" / "release" 사용 (옵션 — 0이면 template default)
float64 width_mm
float64 force_n
