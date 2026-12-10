"""Gate write-tool execution on an explicit action in the current user turn."""

import re

from langchain_core.messages import HumanMessage

_ACTIONS = {
    "sync_sec_companies": (
        r"(?:기업|회사)\s*(?:목록|디렉터리).*?(?:동기화|갱신)(?:해|해줘|해주세요|하라|$)",
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:sync|synchronize|refresh|update)\s+(?:the\s+)?(?:sec\s+)?(?:company\s+)?directory\b",
    ),
    "sync_sec_company_filings": (
        r"(?:공시|보고서|10-[KQ]).*?(?:수집|동기화|다운로드|최신성?\s*확인)(?:해|해줘|해주세요|하라|$)",
        r"최신\s*(?:SEC\s*)?공시.*?(?:SEC에서\s*확인|재확인)(?:해|하라|$)",
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:collect|download|sync|synchronize|refresh|recheck)\b.*\b(?:filings?|10-[kq])\b",
    ),
    "sync_all_sec_company_filings": (
        r"(?:전체\s*기업|모든\s*기업|전\s*종목).*?(?:수집|동기화)(?:해|해줘|해주세요|하라|$)",
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:collect|sync|synchronize)\b.*\b(?:all\s+(?:sec\s+)?companies|whole\s+universe)\b",
    ),
    "start_sec_modeling": (
        r"(?:모델(?:링)?\s*[123]|[123]\s*단계|모델링).*?(?:실행|시작)(?:해|해줘|해주세요|하라|$)",
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:start|run|execute|launch)\b.*\b(?:model(?:ing)?\b|stage\s*[123]\b)",
    ),
    "retry_sec_modeling_run": (
        r"재시도(?:해|해줘|해주세요|하라|$)|다시\s*(?:실행|시작)(?:해|해줘|해주세요|하라|$)",
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:retry|rerun|re-run)\s+(?:the\s+)?(?:failed\s+|cancelled\s+)?(?:model(?:ing)?\b|run\b|job\b|[0-9a-f]{8}-)",
    ),
    "cancel_sec_modeling_run": (
        r"취소(?:해|해줘|해주세요|하라|$)",
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?cancel\s+(?:the\s+)?(?:model(?:ing)?\b|run\b|job\b|[0-9a-f]{8}-)",
    ),
}
_FORBID = re.compile(
    r"\b(?:do not|don't|never|without|how to|what if)\b|하지\s*마|하지\s*않|어떻게|방법",
    re.IGNORECASE,
)


def sec_write_authorized(name, messages):
    if name not in _ACTIONS:
        return True
    current = next(
        (
            message.text.strip().rstrip(".!?")
            for message in reversed(messages)
            if isinstance(message, HumanMessage)
        ),
        "",
    )
    return not _FORBID.search(current) and any(
        re.search(pattern, current, re.IGNORECASE) for pattern in _ACTIONS[name]
    )
