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

# 가격(price)은 비회원가, member_price는 정액권 차감가, min은 시술 시간(분)이에요.
# price_from=True 이면 "69,000원~"처럼 '부터' 가격으로 보여줘요.
# ✏️ = 가게에서 아직 알려주지 않아 예시로 넣은 값 (확인 필요)
MENU = [
    {"id": "gel_one",    "cat": "손 젤",   "name": "젤네일 원컬러",             "min": 40,  "price": 40000},
    {"id": "gel_grad",   "cat": "손 젤",   "name": "젤네일 그라데이션",         "min": 40,  "price": 40000},
    {"id": "gel_french", "cat": "손 젤",   "name": "젤네일 프렌치",             "min": 40,  "price": 40000},
    {"id": "art49",      "cat": "손 젤",   "name": "이달의 아트 4.9",           "min": 60,  "price": 49000},
    {"id": "art59",      "cat": "손 젤",   "name": "이달의 아트 5.9",           "min": 60,  "price": 59000},
    {"id": "art69",      "cat": "손 젤",   "name": "이달의 아트 6.9 이상",      "min": 120, "price": 69000, "price_from": True},
    {"id": "pedi",       "cat": "발 젤",   "name": "젤패디 원컬러",             "min": 40,  "price": 50000},
    {"id": "handcare",   "cat": "케어",    "name": "손케어",                    "min": 20,  "price": 20000},  # ✏️ 가격
    {"id": "footcare",   "cat": "케어",    "name": "풋케어 (발각질+패디케어)",  "min": 40,  "price": 50000},
    {"id": "foot",       "cat": "케어",    "name": "발케어",                    "min": 30,  "price": 50000},  # ✏️ 시간
    # 속눈썹: 종류(cat) 안에 시술이 들어가요. short는 메뉴 칸에 보이는 짧은 이름, name은 장부·문자에 쓰는 전체 이름
    {"id": "lash_pp_ext",   "cat": "속눈썹 연장 (PP래쉬)",     "short": "속눈썹 연장", "name": "속눈썹 연장 (PP래쉬)",     "min": 90, "price": 70000, "member_price": 60000},
    {"id": "lash_pp_vital", "cat": "속눈썹 연장 (PP래쉬)",     "short": "바이탈 펌",   "name": "바이탈 펌 (PP래쉬)",       "min": 40, "price": 50000, "member_price": 40000},
    {"id": "lash_personal", "cat": "속눈썹 연장 (퍼스널 맞춤)", "short": "속눈썹 연장", "name": "속눈썹 연장 (퍼스널 맞춤)", "min": 90, "price": 70000, "member_price": 60000},  # ✏️ 가격
    {"id": "wax_face",   "cat": "왁싱",    "name": "페이스 왁싱",               "min": 30,  "price": 30000},  # ✏️ 가격
]


# 메뉴 사진: public/static/menu/ 폴더에 사진을 넣고 "photo": "파일이름.jpg"를 적으면 그 사진이 보여요.
# 사진이 없으면 종류별 그림(아이콘)이 대신 보여요.
PHOTOS = {
    # 예: "gel_one": "gel_one.jpg",
}
CATEGORY_ICON = {
    "손 젤": "nail", "발 젤": "pedi", "케어": "care",
    "속눈썹 연장 (PP래쉬)": "lash", "속눈썹 연장 (퍼스널 맞춤)": "lash", "왁싱": "wax",
}
for _m in MENU:
    _m["photo"] = PHOTOS.get(_m["id"])
    _m["icon"] = CATEGORY_ICON.get(_m["cat"], "nail")


def price_text(menu):
    """가격을 '40,000원' 또는 '69,000원~' 모양의 글자로 만들어요."""
    return f"{menu['price']:,}원" + ("~" if menu.get("price_from") else "")


DESIGNERS = [
    {"id": "suah", "name": "원장 수아"},
    {"id": "harin", "name": "실장 하린"},
]

TIMEZONE = "Asia/Seoul"


def menu_of(menu_id):
    return next((m for m in MENU if m["id"] == menu_id), None)


def designer_of(designer_id):
    return next((d for d in DESIGNERS if d["id"] == designer_id), None)
