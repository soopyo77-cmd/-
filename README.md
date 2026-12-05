# 티앤리 동탄호수점 예약 사이트

네일·속눈썹·왁싱 온라인 예약 + 사장님 예약 장부 + 전화 예약 음성 입력.
문자는 아직 **연습 모드**라 실제로 보내지 않고 기록만 남겨요.

## 파일 구성

| 파일 | 하는 일 |
|---|---|
| `config.py` | 가게 정보 (영업시간, 시술 메뉴, 선생님) — 가게에 맞게 여기만 고치면 돼요 |
| `app.py` | 서버. 예약 받기, 겹치는 시간 막기, 사장님 로그인 |
| `database.py` | 예약 장부. 내 컴퓨터에서는 SQLite 파일, 버셀에서는 Postgres(Neon) |
| `sms.py` | 문자 문구와 발송. 나중에 문자 회사 연결 |
| `ai_fill.py` | AI 자동 채우기: 통화 내용 글자 → 예약 칸 (Claude) |
| `api/index.py` | 버셀이 서버를 켤 때 여는 입구 파일 |
| `vercel.json` | 버셀 주소 설정 (`/` 첫 화면, `/book` 예약, `/owner` 사장님 화면, `/api/...` 서버) |
| `public/static/home.html` | 첫 화면 (가게 소개, 오늘 예약 가능 시간, 지도·인스타그램, 예약하러 가기) |
| `public/static/book.html` | 예약 화면 (`/book`) |
| `public/static/my.html` | 손님 내 예약 확인 (`/my`, 문자 속 링크 `/my/비밀값`) |
| `public/static/` | 그 밖의 화면 파일 (사장님 화면, 디자인, 글씨체) |
| `tests/test_app.py` | 자동 검사 |

## 첫 화면 정보 바꾸기 (`config.py`)

- `SHOP["event"]`: 이벤트 한 줄
- `SHOP["instagram"]`: 가게 인스타그램 아이디 (예: `tnl_nail`)
- `SHOP["address"]`, `SHOP["phone"]`: 주소와 전화번호
- `SHOP["map_url"]`: 지도 주소 (비워두면 네이버 지도에서 가게 이름으로 찾아요)
- `MENU_INSTAGRAM`: 메뉴별 '사진 보기'가 열 인스타그램 주소 (게시물·하이라이트). 없으면 가게 인스타그램으로 가요

## 버셀에 올리는 방법

1. [vercel.com](https://vercel.com)에서 **Continue with GitHub**로 가입해요.
2. **Add New → Project**에서 이 GitHub 저장소를 골라 **Import**해요. 설정은 건드리지 않아도 돼요.
3. 첫 배포는 실패해도 괜찮아요. 아래 설정을 넣은 뒤 다시 배포해요.
4. 프로젝트의 **Storage** 탭 → **Neon (Postgres)** 추가 → 이 프로젝트에 연결(Connect)해요.
   `DATABASE_URL`이 자동으로 들어가요.
5. **Settings → Environment Variables**에 두 개를 넣어요.
   - `OWNER_PASSWORD`: 사장님 화면 비밀번호 (남이 추측하기 어려운 것으로)
   - `SECRET_KEY`: 길고 무작위인 문자열 (로그인 상태를 지키는 열쇠)
6. **Deployments**에서 최신 배포의 **⋯ → Redeploy**를 눌러요.
7. 버셀이 알려주는 주소(`xxx.vercel.app`)로 들어가서 예약해 보고, `주소/owner`에서 장부를 확인해요.

설정이 빠지면 서버가 일부러 켜지지 않아요. (연습용 비밀번호로 인터넷에 열리는 걸 막기 위해서예요)

## AI 자동 채우기 켜기 (선택)

0. 지금은 버튼이 숨겨져 있어요. `public/static/owner.js`의 `SHOW_AI_BUTTON`을 `true`로 바꿔요.
1. [platform.claude.com](https://platform.claude.com)에 가입하고 **크레딧**을 조금(예: 5달러) 충전해요.
2. **API Keys**에서 열쇠를 하나 만들어요. (열쇠는 다른 사람에게 보여주지 않아요)
3. 버셀 **Settings → Environment Variables**에 `ANTHROPIC_API_KEY` 이름으로 넣고 **Redeploy**해요.
4. 사장님 화면에서 통화 내용을 붙여넣고 **✨ AI 자동 채우기**를 눌러요. 확인 후 동의 체크 → **예약하기**.

- 한 번 쓸 때 대략 20~40원 정도예요. 너무 많이 쓰지 않게 1시간 60번, 하루 300번까지만 돼요.
- 손님 휴대폰 번호는 AI에게 보내기 전에 서버에서 가려요.
- 열쇠를 넣지 않으면 버튼만 꺼져 있고, 나머지는 그대로 돼요.

## 보안

| 기능 | 내용 |
|---|---|
| 로그인 잠금 | 같은 곳에서 사장님 비밀번호를 5번 틀리면 15분 잠금 (여러 곳에서 합쳐 15분에 50번이면 전체 잠금) |
| 가짜 예약 막기 | 같은 곳에서 1시간에 5건, 같은 번호로 1시간에 3건, 같은 번호로 앞으로의 예약 3건까지. 숨은 칸으로 자동 프로그램 차단 |
| 자동 파기 | 예약일로부터 3개월 지난 손님 정보·문자 기록 삭제 (매일 새벽 3시 + 사장님이 장부를 열 때) |
| 기록(로그) | 손님 번호는 가리고(010-****-1234) 문자 내용은 남기지 않음 |
| 보안 머리글 | 다른 사이트에 끼워 넣기 금지, 허용된 파일만 실행, HTTPS 강제 |
| 다른 사이트 요청 차단 | 다른 사이트에서 보낸 예약·로그인 요청 거절 |
| 내 예약 확인 | 문자 속 개인 링크, 또는 휴대폰 번호 + 예약번호 8자리가 둘 다 맞아야 보여요. 이름·번호는 일부 가리고 요청사항은 안 보여요. 10번 틀리면 15분 잠금 |
| 개인정보처리방침 | `/privacy` (초안 — 실제 운영 전 전문가 확인 권장) |

매일 밤 자동 정리를 쓰려면 버셀 **환경 변수**에 `CRON_SECRET`(아무 글자 30자 이상)을 넣어 주세요.
넣지 않아도 사장님이 장부를 열 때 6시간에 한 번씩 정리돼요.

## 내 컴퓨터에서 실행

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python app.py
```

- 손님 화면: http://localhost:5000
- 사장님 화면: http://localhost:5000/owner (연습용 비밀번호 `practice1234`)

## 검사

```bash
.venv/bin/python -m pytest -q
# Postgres로도 검사하려면:
TEST_DATABASE_URL=postgresql://... .venv/bin/python -m pytest -q
```

## 다음 단계

- 새 예약 알림 소리, 캘린더 연동
- 문자 발송 회사 연결 (`sms.py`의 `send_sms`)
- 보관 기간 지난 손님 정보 자동 삭제, 백업
