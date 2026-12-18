"""문자 업체가 지켜야 할 '공통 규칙' (인터페이스).

새 업체(솔라피 등)를 붙일 때는 SmsProvider를 이어받아 아래 두 가지를 만들면 돼요.
  - send_text     : 일반 문자(SMS/LMS) 보내기
  - send_alimtalk : 카카오 알림톡 보내기 (못 보내면 문자로 대체 발송)
둘 다 send_at(예약 시각)을 주면 그 시각에 보내도록 업체에 맡겨요.
결과는 항상 SendResult로 돌려줘요. 업체 키·발신번호는 환경변수에서만 읽어요.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class SendResult:
    status: str                              # "practice"(연습) | "sent"(접수됨) | "scheduled"(예약됨) | "failed"(실패)
    provider_message_id: Optional[str] = None  # 업체가 준 접수 번호 (있으면)
    error: Optional[str] = None                # 실패 이유 (전화번호·내용은 넣지 말 것)


class SmsProvider:
    name = "base"

    def send_text(self, phone: str, text: str, send_at: Optional[datetime] = None) -> SendResult:
        raise NotImplementedError

    def send_alimtalk(self, phone: str, template_code: str, variables: dict, fallback_text: str,
                      send_at: Optional[datetime] = None) -> SendResult:
        """알림톡. template_code와 변수는 카카오 심사받은 템플릿(docs/kakao-alimtalk-templates.md) 그대로."""
        raise NotImplementedError
