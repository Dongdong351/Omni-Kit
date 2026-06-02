# LLM 대화 + 연산 진행 상태. STT 입력(user) + LLM 발화/상태(assistant) 둘 다 사용.
# llm_agent_node가 /llm/conversation에 publish → web_bridge가
# omnikit/{robot_id}/evt/conversation으로 forward → backend → frontend 대화창.

string role                          # "user" | "assistant"
string content                       # 텍스트 본문 (status=thinking/idle이면 "")
uint32 turn_id                       # 세션 식별자 — adapter 프로세스 1회 실행 동안 고정
string status                        # "thinking" | "final" | "idle"
builtin_interfaces/Time timestamp    # node clock 기준
