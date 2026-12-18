"""문자 업체 고르는 곳.

환경변수 SMS_PROVIDER 로 고르고, 없거나 'practice'면 연습 모드(기록만)예요.
모르는 이름이거나 설정이 덜 되어 있으면 실수로 실제 발송되지 않게 연습 모드로 돌아가요.
"""

import os

from .base import SendResult, SmsProvider
from .practice import PracticeProvider
from .practice_fail import PracticeFailProvider

# 새 업체를 붙이면 여기에 한 줄 추가: "solapi": SolapiProvider
REGISTRY = {
    "practice": PracticeProvider,
    "practice_fail": PracticeFailProvider,  # 시험용: 늘 실패로 기록 (실제 발송 없음)
}

_cache = {}


def get_provider():
    name = os.environ.get("SMS_PROVIDER", "").strip().lower() or "practice"
    if name not in _cache:
        cls = REGISTRY.get(name)
        provider = None
        if cls is not None:
            try:
                provider = cls()
            except Exception as e:  # 키 누락 등 → 안전하게 연습 모드
                print(f"[문자] '{name}' 설정 오류({type(e).__name__}) → 연습 모드로 동작", flush=True)
        else:
            print(f"[문자] 알 수 없는 업체 '{name}' → 연습 모드로 동작", flush=True)
        _cache[name] = provider or PracticeProvider()
    return _cache[name]


__all__ = ["SendResult", "SmsProvider", "REGISTRY", "get_provider"]
