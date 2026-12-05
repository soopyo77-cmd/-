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
| `api/index.py` | 버셀이 서버를 켤 때 여는 입구 파일 |
| `vercel.json` | 버셀 주소 설정 (`/` 손님 화면, `/owner` 사장님 화면, `/api/...` 서버) |
| `public/static/` | 화면 파일 (HTML, 디자인, 글씨체) |
| `tests/test_app.py` | 자동 검사 |

## 메뉴 사진 넣는 방법

1. 사진 파일(jpg)을 `public/static/menu/` 폴더에 넣어요. 예: `gel_one.jpg`
   - 가로:세로 4:3 비율, 가로 800px 정도면 충분해요. (너무 크면 휴대폰에서 느려요)
2. `config.py`의 `PHOTOS`에 메뉴 id와 파일 이름을 적어요. 예: `"gel_one": "gel_one.jpg",`
3. 사진이 없는 메뉴는 종류별 그림(아이콘)이 대신 보여요.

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
- AI로 통화 내용 → 예약 칸 자동 채우기
- 문자 발송 회사 연결 (`sms.py`의 `send_sms`)
- 보관 기간 지난 손님 정보 자동 삭제, 백업
