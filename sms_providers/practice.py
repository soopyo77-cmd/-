"""연습 모드: 실제로는 아무것도 보내지 않아요. (기본값)"""

from .base import SendResult, SmsProvider


class PracticeProvider(SmsProvider):
    name = "practice"

    def send_text(self, phone, text, send_at=None):
        return SendResult(status="practice")

    def send_alimtalk(self, phone, template_code, variables, fallback_text, send_at=None):
        return SendResult(status="practice")
