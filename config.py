"""가게 정보 (예시) — 실제 가게에 맞게 이 파일만 고치면 돼요."""

SHOP = {
    "name": "티앤리 동탄호수점",
    "address": "○○시 ○○구 ○○로 12, 2층",
    "phone": "02-000-0000",
    "open": 10 * 60,         # 오전 10시 (하루를 '분'으로 계산해요: 10시 = 600분)
    "close": 20 * 60,        # 오후 8시
    "closed_weekday": None,  # 쉬는 요일 없음 (쉬는 날이 생기면 월요일=0, 화요일=1 … 일요일=6)
    "step": 30,              # 30분 단위로 예약
    "booking_days": 14,      # 오늘부터 며칠 뒤까지 예약 받을지
}

# 가격(price)은 비회원가, member_price는 정액권 차감가예요.
# ✅ = 가게 가격표 기준 / ✏️ = 가격표에 없어서 예시로 넣은 값 (확인 필요)
# 소요 시간(min)은 모두 예시예요.
MENU = [
    {"id": "gel_one",    "cat": "손 젤",   "name": "젤네일 원컬러",               "min": 60, "price": 40000},  # ✅
    {"id": "gel_grad",   "cat": "손 젤",   "name": "젤네일 그라데이션",           "min": 60, "price": 40000},  # ✅ 원컬러와 같은 가격
    {"id": "gel_french", "cat": "손 젤",   "name": "젤네일 프렌치",               "min": 60, "price": 40000},  # ✅ 원컬러와 같은 가격
    {"id": "art49",      "cat": "손 젤",   "name": "이달의 아트 4.9",             "min": 90, "price": 49000},  # ✅ 이름 기준
    {"id": "art59",      "cat": "손 젤",   "name": "이달의 아트 5.9",             "min": 90, "price": 59000},  # ✅ 이름 기준
    {"id": "pedi",       "cat": "발 젤",   "name": "젤패디 원컬러",               "min": 60, "price": 50000},  # ✅
    {"id": "handcare",   "cat": "케어",    "name": "손케어",                      "min": 30, "price": 20000},  # ✏️
    {"id": "footcare",   "cat": "케어",    "name": "풋케어 (발각질+패디케어)",    "min": 60, "price": 50000},  # ✅
    {"id": "foot",       "cat": "케어",    "name": "발케어",                      "min": 30, "price": 50000},  # ✅ 풋케어와 같은 가격
    {"id": "lash_perm",  "cat": "속눈썹",  "name": "속눈썹펌",                    "min": 60, "price": 50000, "member_price": 40000},  # ✅
    {"id": "lash_ext",   "cat": "속눈썹",  "name": "속눈썹 연장 (PP래쉬)",        "min": 90, "price": 70000, "member_price": 60000},  # ✅
    {"id": "wax_face",   "cat": "왁싱",    "name": "페이스 왁싱",                 "min": 30, "price": 30000},  # ✏️
]

DESIGNERS = [
    {"id": "suah", "name": "원장 수아"},
    {"id": "harin", "name": "실장 하린"},
]

TIMEZONE = "Asia/Seoul"


def menu_of(menu_id):
    return next((m for m in MENU if m["id"] == menu_id), None)


def designer_of(designer_id):
    return next((d for d in DESIGNERS if d["id"] == designer_id), None)
