"""연습용 '일부러 실패' 모드: 실제로는 아무것도 보내지 않고, 늘 '안 나감'으로 기록해요.
사장님 화면의 '문자 안 나감' 표시를 시험·촬영할 때만 SMS_PROVIDER=practice_fail 로 켜세요.
"""

from .base import SendResult, SmsProvider


class PracticeFailProvider(SmsProvider):
    name = "practice_fail"

    def send_text(self, phone, text, send_at=None):
        return SendResult(status="failed", error="연습: 일부러 실패시킨 문자예요 (실제 문제 아님)")

    def send_alimtalk(self, phone, template_code, variables, fallback_text, send_at=None):
        return self.send_text(phone, fallback_text, send_at)
