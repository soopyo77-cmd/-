# 문자 업체 끼워 넣는 법

사이트는 문자를 보낼 때 `sms.py`의 `send_sms()`만 부르고, 실제로 어디로 보낼지는 `sms_providers/` 폴더가 정해요.
그래서 업체를 정해도 **예약·취소 코드는 건드리지 않고** 파일 하나만 추가하면 돼요.

## 지금 상태
- 환경변수 `SMS_PROVIDER`가 없거나 `practice` → **연습 모드** (실제 발송 없이 기록만). 기본값이에요.
- 모르는 이름이거나 키가 비어 있어도 **연습 모드로 안전하게 돌아가요** (실수로 실제 발송 안 됨).
- 문자 보내기가 실패해도 예약은 그대로 완료되고, 기록에 `failed`로만 남아요.

## 폴더 구조
| 파일 | 하는 일 |
|---|---|
| `sms_providers/base.py` | 업체가 지켜야 할 공통 규칙 (`send_text`, `send_alimtalk`, 예약시각 `send_at`, 결과 `SendResult`) |
| `sms_providers/practice.py` | 연습 모드 (아무것도 안 보냄) |
| `sms_providers/solapi_example.py` | 솔라피 껍데기 예시 (실제 호출 없음, 아직 사용 안 됨) |
| `sms_providers/__init__.py` | `SMS_PROVIDER` 값을 보고 업체를 고르는 곳 (`REGISTRY`) |

## 새 업체 붙이는 순서
1. `solapi_example.py`를 `solapi.py`로 복사하고 `TODO` 부분에 업체 API 호출을 채워요.
   - 성공: `SendResult("sent", provider_message_id=접수번호)` / 예약 발송이면 `"scheduled"`
   - 실패: `SendResult("failed", error="짧은 이유")` — **전화번호·문자 내용은 error에 넣지 않기**
2. `sms_providers/__init__.py`의 `REGISTRY`에 한 줄 추가: `"solapi": SolapiProvider`
3. 환경변수 설정 (버셀 Settings → Environment Variables. **코드·채팅·깃허브에 적지 말기**)
   - `SMS_PROVIDER=solapi`
   - `SOLAPI_API_KEY`, `SOLAPI_API_SECRET`, `SMS_SENDER_NUMBER`(업체에 등록된 발신번호)
   - 알림톡을 쓰면 `KAKAO_PF_ID` 도
4. **실제 발송은 이 단계부터** 시작되니, 켜기 전에 꼭 사장님 본인 번호로 한 건만 시험해 보기.

## 지켜야 할 것
- 알림톡 문구는 카카오 심사받은 그대로 (`docs/kakao-alimtalk-templates.md`). 글자를 바꾸면 재심사.
- 서버 기록(로그)에는 번호를 가린 형태(`010-****-5678`)만, 문자 내용은 남기지 않아요.
- 리마인더(전날·당일 아침) 자동 발송은 이 구조 위에 따로 만들 예정이에요 (`send_at`을 쓰면 업체 예약 발송으로 가능).

## 문자가 안 나갔을 때 (사장님 화면)
- 문자가 실패하면 장부의 예약 카드에 **"문자 안 나감"** 표시가 떠요. 누르면 아래 "보낸 문자"에 이유가 보여요.
- **다시 보내기**: 같은 문자를 한 번 더 보내요 (두 번 눌러도 한 번만 나가요).
- **직접 연락했어요**: 전화 등으로 알렸으면 표시만 지워요.
- 시험하려면 환경변수 `SMS_PROVIDER=practice_fail` (실제 발송 없이 늘 실패로 기록). 운영에서는 켜지 마세요.
