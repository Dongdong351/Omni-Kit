"""confirm_keyword — load voice.yaml `confirm_yes` / `confirm_no` 키워드.

PROJECT_BRIEF §14.3 + 시연 시나리오 v6 피드백 1: confirm_with_user 응답을
"네/아니오" 강요 없이 "어/그래/아니/싫어" 같은 자연 응답으로 매칭한다. 본
모듈은 voice.yaml에서 키워드 list를 로드하고, yaml 부재 / 비어있음 / 파싱
실패 시 본 모듈의 FALLBACK 상수로 폴백한다.

부분 문자열 매칭(`kw in norm`)이라 "어 그래" / "아니 그건 좀" 같은 자연
응답도 잡힌다. 매칭 우선순위는 호출자(tool_clients.confirm_with_user)에서
결정: cancel(no)을 yes 보다 먼저 검사 — "아니요 네" 같이 헷갈리는 발화에서
안전 측 선택.

ambiguous(yes / no 둘 다 매칭 안 됨, 예: "잘 모르겠어") 처리는 system_prompt
v4 CONFIRM RESPONSES 박스에 정의 — LLM이 ask_clarification으로 재질문.
"""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


# Fallback — voice.yaml 미존재 / 비어있음 / 파싱 실패 시 사용. 풍부한 동사형
# 진행 명령 + 영어 fallback 포함. 본 fallback은 시연 시나리오 v6 이전부터
# tool_clients.py에 박혀있던 본문이다.
#
# YES 카테고리: 긍정 단답 / 동사형 진행 명령 / 형용사 동의 / 영어 단답
FALLBACK_CONFIRM_YES: tuple[str, ...] = (
    # 긍정 단답
    # ("어" 단독은 어미 "어요"·"어떻게" 거짓 양성 위험으로 제외 —
    # "어 그래", "어 그렇게" 같은 자연 응답은 뒤따라오는 단어로 매칭됨)
    "네", "예", "응", "그래", "맞아", "맞다", "맞습니다",
    # 형용사·부사 동의
    "좋아", "좋습니다", "좋네", "그렇지", "당연",
    # 동사형 진행 명령 (사용자가 "옮겨줘" 식으로 답하는 자연 흐름)
    "해줘", "해주", "해라", "해도",
    "옮겨", "이동해", "가줘", "가자",
    "진행", "시작", "계속",
    "그렇게",
    # 영어 fallback
    "yes", "ok", "okay", "sure", "go", "confirm",
)

# NO 카테고리: 부정 단답 / 거부 동사 / 영어 단답
FALLBACK_CONFIRM_NO: tuple[str, ...] = (
    # 부정 단답
    "아니", "아냐", "안돼", "안 돼", "안 해", "안할",
    # 거부 / 다른 의도
    "취소", "그만", "싫어", "패스", "스킵",
    "말고", "다르게", "다른",
    "하지", "멈춰",  # 멈춰는 stop_keywords와 의미 일치 — bypass에서도 잡힘
    # 영어 fallback
    "no", "nope", "cancel", "stop", "skip",
)


def load_confirm_keywords(
    config_path: Path | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return (yes_tuple, no_tuple). voice.yaml 우선, fallback은 본 모듈 상수.

    yaml의 `confirm_yes` / `confirm_no` 키가 list of str이면 그대로 사용.
    한쪽만 박혀있으면 그쪽만 yaml 사용 + 다른 쪽은 fallback. 둘 다 없으면
    둘 다 fallback.
    """
    if config_path is None:
        config_path = Path(__file__).resolve().parents[5] / "omni_kit/config/voice.yaml"
    try:
        import yaml  # type: ignore
    except ImportError:
        log.warning("pyyaml missing; using confirm-keyword fallbacks")
        return FALLBACK_CONFIRM_YES, FALLBACK_CONFIRM_NO

    if not config_path.is_file():
        log.warning(
            "voice.yaml not found at %s; using confirm-keyword fallbacks",
            config_path,
        )
        return FALLBACK_CONFIRM_YES, FALLBACK_CONFIRM_NO

    try:
        data = yaml.safe_load(config_path.read_text()) or {}
    except yaml.YAMLError as exc:  # pragma: no cover
        log.warning("voice.yaml parse failed (%s); using fallbacks", exc)
        return FALLBACK_CONFIRM_YES, FALLBACK_CONFIRM_NO

    def _coerce(key: str, fallback: tuple[str, ...]) -> tuple[str, ...]:
        raw = data.get(key)
        if raw is None:
            return fallback
        if not isinstance(raw, list):
            log.warning("voice.yaml `%s` is not a list; using fallback", key)
            return fallback
        cleaned = tuple(str(k).strip() for k in raw if str(k).strip())
        if not cleaned:
            log.warning("voice.yaml `%s` is empty; using fallback", key)
            return fallback
        return cleaned

    yes = _coerce("confirm_yes", FALLBACK_CONFIRM_YES)
    no = _coerce("confirm_no", FALLBACK_CONFIRM_NO)
    return yes, no
