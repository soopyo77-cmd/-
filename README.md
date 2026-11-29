# 티앤리 동탄호수점 예약 사이트 (1단계)

네일·속눈썹·왁싱 온라인 예약 + 사장님 예약 장부 + 전화 예약 음성 입력.
문자는 아직 **연습 모드**라 실제로 보내지 않고 기록만 남겨요.

## 파일 구성

| 파일 | 하는 일 |
|---|---|
| `config.py` | 가게 정보 (영업시간, 시술 메뉴, 선생님) — 가게에 맞게 여기만 고치면 돼요 |
| `app.py` | 서버. 예약 받기, 겹치는 시간 막기, 사장님 로그인 |
| `database.py` | 예약 장부 (SQLite) |
| `sms.py` | 문자 문구와 발송. 4단계에서 문자 회사 연결 |
| `static/index.html` | 손님 예약 화면 |
| `static/owner.html` | 사장님 화면 (`/owner`) |
| `static/booking-form.js` | 손님·전화 예약이 같이 쓰는 예약 양식 |
| `tests/test_app.py` | 자동 검사 |

## 실행 방법

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

- 손님 화면: http://localhost:5000
- 사장님 화면: http://localhost:5000/owner (연습용 비밀번호 `practice1234`)

## 검사

```bash
.venv/bin/python -m pytest -q
```

## 다음 단계

2. 인터넷에 올리기 (서버 + 도메인, `OWNER_PASSWORD`·`SECRET_KEY` 설정)
3. AI로 통화 내용 → 예약 칸 자동 채우기
4. 문자 발송 회사 연결 (`sms.py`의 `send_sms`)
5. 보관 기간 지난 손님 정보 자동 삭제, 백업
