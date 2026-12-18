"""솔라피 연결 '껍데기 예시' — 실제 호출은 하나도 없고, 아직 사용되지 않아요.

나중에 솔라피를 쓰기로 정하면:
  1) 이 파일을 solapi.py로 복사하고, 아래 TODO 부분에 솔라피 API 호출을 채워요.
  2) __init__.py의 REGISTRY에 "solapi" 한 줄을 추가해요.
  3) 환경변수 SMS_PROVIDER=solapi 와 아래 키들을 설정해요 (코드·채팅에 적지 말 것).
자세한 순서는 docs/sms-provider.md 를 보세요.
"""

import os

from .base import SendResult, SmsProvider


class SolapiProvider(SmsProvider):
    name = "solapi"

    def __init__(self):
        # 키는 환경변수에서만 읽어요. 없으면 시작할 때 바로 알려 줘요.
        self.api_key = os.environ.get("SOLAPI_API_KEY", "")
        self.api_secret = os.environ.get("SOLAPI_API_SECRET", "")
        self.sender = os.environ.get("SMS_SENDER_NUMBER", "")      # 업체에 등록된 발신번호
        self.pf_id = os.environ.get("KAKAO_PF_ID", "")             # 알림톡 채널 ID (알림톡 쓸 때만)
        if not (self.api_key and self.api_secret and self.sender):
            raise RuntimeError("솔라피 환경변수(SOLAPI_API_KEY, SOLAPI_API_SECRET, SMS_SENDER_NUMBER)가 비어 있어요")

    def send_text(self, phone, text, send_at=None):
        # TODO: 솔라피 '메시지 발송' API 호출. send_at이 있으면 업체의 예약 발송 기능 사용.
        # 성공 → SendResult("sent" 또는 "scheduled", provider_message_id=업체 접수번호)
        # 실패 → SendResult("failed", error="짧은 이유")  ※ 전화번호·문자 내용은 error에 넣지 않기
        raise NotImplementedError("아직 연결하지 않았어요")

    def send_alimtalk(self, phone, template_code, variables, fallback_text, send_at=None):
        # TODO: 솔라피 알림톡 발송 (templateId=template_code, variables=variables,
        #       실패 시 문자로 대체 발송하도록 fallback_text 전달)
        raise NotImplementedError("아직 연결하지 않았어요")
