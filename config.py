"""가게 정보 — 실제 가게에 맞게 이 파일만 고치면 돼요. ✏️ 표시는 아직 예시 값이에요."""

SHOP = {
    "name": "티앤리 동탄호수점",
    "address": "경기 화성시 동탄구 동탄순환대로 127-9 우성애비뉴타워 3층 310호",
    "phone": "0507-1480-1136",
    "site_url": "https://tnl-booking.vercel.app",  # 예약 사이트 주소 (취소 문자에 들어가요)
    # 손님이 '내 예약 확인'에서 직접 변경·취소할 수 있는 시간: 예약 시작 몇 시간 전까지 (그 뒤엔 가게로 연락)
    "self_change_hours": 3,
    "self_change_max": 3,  # 한 예약을 손님이 직접 바꿀 수 있는 횟수
    "open": 10 * 60,         # 오전 10시 (하루를 '분'으로 계산해요: 10시 = 600분)
    "close": 20 * 60,        # 오후 8시
    "closed_weekday": None,  # 쉬는 요일 없음 (쉬는 날이 생기면 월요일=0, 화요일=1 … 일요일=6)
    "step": 30,              # 30분 단위로 예약
    "booking_days": 14,      # 오늘부터 며칠 뒤까지 예약 받을지
    # ---- 첫 화면(소개 페이지)에 보이는 정보 ----
    "event": "이달의 아트 4.9 · 5.9 · 6.9 진행 중 ✨\n정액권 회원은 속눈썹 차감가 적용",  # ✏️ 이벤트 문구 (\n 자리에서 줄이 바뀌어요)
    # 카카오톡 채널 주소 (오른쪽 위 카톡 버튼). 예: "https://pf.kakao.com/_abcde" — 비워두면 버튼이 안 보여요
    "kakao_channel": "",
    "instagram": "tanry_dongtan_lake",  # 가게 인스타그램 아이디 ('디자인 보러가기', 메뉴별 '사진 보기'가 여기로 가요)
    # 네이버 지도 가게 페이지 ('지도 보기' 버튼)
    # 휴대폰: 네이버 플레이스 모바일 페이지 (map.naver.com 주소는 휴대폰에서 가게 대신 내 위치로 열릴 때가 있어요)
    # 네이버 플레이스 방문자 리뷰 (동탄호수점 첫 화면 [네이버 리뷰 보기], 리뷰 다 쓴 뒤 [네이버에도 남기기])
    "naver_review_url": "https://m.place.naver.com/nailshop/1217475958/review/visitor?reviewItem=0&entry=pll&bk_query=%ED%8B%B0%EC%95%A4%EB%A6%AC",
    "map_url_mobile": "https://m.place.naver.com/place/1217475958/home",
    # 컴퓨터: 네이버 지도
    "map_url": "https://map.naver.com/p/entry/place/1217475958?c=15.00,0,0,0,dh&placePath=%2Fhome%3Ffrom%3Dmap%26fromPanelNum%3D1%26additionalHeight%3D76%26timestamp%3D202612052131%26locale%3Dko%26svcName%3Dmap_pcv5",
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


# 메뉴별 인스타그램 사진 주소: 메뉴 id와 그 시술 사진이 있는 인스타 주소(게시물·하이라이트·해시태그)를 적어요.
# 적지 않은 메뉴는 가게 인스타그램 첫 화면으로 연결돼요.
# 메뉴별 '사진 보기' 링크. 여기 없는 메뉴는 '사진 보기'가 안 보여요.
ART_PHOTOS = "https://www.instagram.com/p/DgNJD8IIMQH/?img_index=1"
MENU_INSTAGRAM = {
    "gel_one":       "https://www.instagram.com/p/DgZzSiYPK96/",
    "gel_grad":      "https://www.instagram.com/p/Deit_16v7AW/",
    "gel_french":    "https://www.instagram.com/p/Dc-PxDrz_cM/",
    "art49":         ART_PHOTOS,
    "art59":         ART_PHOTOS,
    "art69":         ART_PHOTOS,
    "lash_pp_ext":   "https://www.instagram.com/p/DgRpSrevlnh/",
    "lash_pp_vital": "https://www.instagram.com/p/DgRhx9OvCvt/",
    "lash_personal": "https://www.instagram.com/p/DgGpFkthEHP/",
}
for _m in MENU:
    _url = MENU_INSTAGRAM.get(_m["id"], "")
    _m["instagram"] = _url if _url.startswith("https://www.instagram.com/") else ""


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
