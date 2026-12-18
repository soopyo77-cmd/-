"""예약 서버 자동 검사.  실행: .venv/bin/python -m pytest -q"""

import os
import sys
import time
from datetime import timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


def load_app(monkeypatch, tmp_path):
    """테스트마다 깨끗한 장부로 앱을 새로 불러와요.
    TEST_DATABASE_URL이 있으면 Postgres(버셀과 같은 종류)로, 없으면 SQLite로 검사해요."""
    import importlib

    for key in ("VERCEL", "SECRET_KEY", "OWNER_PASSWORD", "DATABASE_URL", "POSTGRES_URL", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    pg = os.environ.get("TEST_DATABASE_URL")
    if pg:
        monkeypatch.setenv("DATABASE_URL", pg)
    else:
        monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    import database
    importlib.reload(database)
    if pg:
        database.init_db()
        db = database.connect()
        db.execute("TRUNCATE bookings, messages, rate_events, reviews, review_photos, design_photos, booking_changes, menu_settings, waitlist, days_off RESTART IDENTITY")
        db.close()
    import app as app_module
    return importlib.reload(app_module)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    app_module = load_app(monkeypatch, tmp_path)
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        c.app_module = app_module
        yield c


def open_day(app_module):
    """휴무가 아닌 내일 이후의 첫 날짜."""
    today = app_module.now_kst().date()
    for i in range(1, 8):
        d = today + timedelta(days=i)
        if d.weekday() != app_module.SHOP["closed_weekday"]:
            return d.isoformat()


def booking(app_module, **over):
    data = {"menu": "gel_one", "designer": "suah", "date": open_day(app_module), "start": 14 * 60,
            "name": "테스트", "phone": "010-1234-5678", "agree": True}
    data.update(over)
    return data


def login(client):
    return client.post("/api/owner/login", json={"password": "practice1234"})


def test_customer_can_book_and_gets_sms(client):
    r = client.post("/api/bookings", json=booking(client.app_module))
    assert r.status_code == 201
    assert "예약이 확정되었습니다." in r.get_json()["sms"]


def test_same_time_same_designer_is_rejected(client):
    assert client.post("/api/bookings", json=booking(client.app_module)).status_code == 201
    r = client.post("/api/bookings", json=booking(client.app_module, start=14 * 60 + 30))
    assert r.status_code == 400
    assert "다른 예약" in r.get_json()["error"]


def test_any_designer_gets_the_free_one(client):
    client.post("/api/bookings", json=booking(client.app_module))
    r = client.post("/api/bookings", json=booking(client.app_module, designer="any"))
    assert r.status_code == 201
    assert r.get_json()["booking"]["designer_name"] == "실장 하린"


def test_bad_date_and_bad_phone_are_rejected(client):
    am = client.app_module
    assert client.post("/api/bookings", json=booking(am, date="2020-01-01")).status_code == 400
    assert client.post("/api/bookings", json=booking(am, phone="12345")).status_code == 400
    assert client.post("/api/bookings", json=booking(am, agree=False)).status_code == 400


def test_must_finish_before_closing(client):
    # 오후 6시 30분에 2시간짜리 이달의 아트 6.9 → 8시 30분에 끝나서 안 돼요 (마감 8시)
    r = client.post("/api/bookings", json=booking(client.app_module, menu="art69", start=18 * 60 + 30))
    assert r.status_code == 400
    # 오후 6시에 2시간짜리 → 딱 8시에 끝나서 돼요
    r = client.post("/api/bookings", json=booking(client.app_module, menu="art69", start=18 * 60))
    assert r.status_code == 201
    # 오후 7시 30분에 20분짜리 손케어 → 7시 50분에 끝나서 돼요
    r = client.post("/api/bookings", json=booking(client.app_module, menu="handcare", designer="harin", start=19 * 60 + 30))
    assert r.status_code == 201


def test_open_every_day(client):
    assert not any(d["closed"] for d in client.app_module.open_days())


def test_owner_pages_need_login(client):
    assert client.get("/api/owner/bookings").status_code == 401
    assert client.post("/api/owner/login", json={"password": "wrong"}).status_code == 401
    assert login(client).status_code == 200
    assert client.get("/api/owner/bookings").status_code == 200


def test_customer_cannot_see_other_customers(client):
    client.post("/api/bookings", json=booking(client.app_module))
    am = client.app_module
    r = client.get(f"/api/availability?date={open_day(am)}&menu=gel_one&designer=suah")
    body = r.get_data(as_text=True)
    assert "테스트" not in body and "010" not in body


def test_owner_cancel_frees_slot_and_sends_cancel_sms(client):
    am = client.app_module
    client.post("/api/bookings", json=booking(am))
    login(client)
    b = client.get(f"/api/owner/bookings?date={open_day(am)}").get_json()["bookings"][0]
    r = client.post(f"/api/owner/bookings/{b['id']}/cancel")
    assert r.status_code == 200 and "취소" in r.get_json()["sms"]
    assert client.post("/api/bookings", json=booking(am)).status_code == 201
    msgs = client.get(f"/api/owner/bookings?date={open_day(am)}").get_json()["bookings"][0]["messages"]
    assert [m["kind"] for m in msgs] == ["confirm", "cancel"]


def test_owner_phone_booking_is_marked_phone(client):
    am = client.app_module
    login(client)
    r = client.post("/api/owner/bookings", json=booking(am))
    assert r.status_code == 201
    b = client.get(f"/api/owner/bookings?date={open_day(am)}").get_json()["bookings"][0]
    assert b["source"] == "phone"


def test_vercel_without_settings_explains_what_is_missing(tmp_path, monkeypatch):
    """버셀에 설정이 빠지면 예약·로그인을 막고, 무엇이 빠졌는지 알려줘요."""
    load_app(monkeypatch, tmp_path)
    import importlib

    import app as app_module
    monkeypatch.setenv("VERCEL", "1")
    am = importlib.reload(app_module)
    c = am.app.test_client()
    r = c.get("/api/config")
    assert r.status_code == 503 and "설정이 아직 끝나지 않았어요" in r.get_json()["error"]
    assert c.post("/api/owner/login", json={"password": "practice1234"}).status_code == 503
    health = c.get("/api/health").get_json()
    assert not health["ok"] and any("OWNER_PASSWORD" in p for p in health["problems"])

    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    monkeypatch.setenv("OWNER_PASSWORD", "real-password")
    am = importlib.reload(app_module)
    c = am.app.test_client()
    if os.environ.get("TEST_DATABASE_URL"):
        assert c.get("/api/health").get_json()["ok"]
        assert c.post("/api/owner/login", json={"password": "practice1234"}).status_code == 401
        assert c.post("/api/owner/login", json={"password": "real-password"}).status_code == 200
    else:
        assert any("데이터베이스" in p for p in c.get("/api/health").get_json()["problems"])


def test_two_bookings_at_once_only_one_wins(client):
    """두 사람이 거의 동시에 같은 선생님·같은 시간을 눌러도 한 명만 예약돼요."""
    import threading

    am = client.app_module
    results = []

    def book(name):
        with am.app.test_client() as c:
            results.append(c.post("/api/bookings", json=booking(am, name=name)).status_code)

    threads = [threading.Thread(target=book, args=(f"손님{i}",)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [201, 400, 400, 400, 400]


def test_40_minute_booking_frees_the_next_slot(client):
    """젤네일(40분)을 2시에 예약하면 2시 30분은 막히고, 3시는 비어 있어요."""
    am = client.app_module
    client.post("/api/bookings", json=booking(am, menu="gel_one", start=14 * 60))
    times = client.get(f"/api/availability?date={open_day(am)}&menu=gel_one&designer=suah").get_json()["times"]
    free = {t["start"]: t["available"] for t in times}
    assert free[14 * 60] is False and free[14 * 60 + 30] is False and free[15 * 60] is True


def test_from_price_shows_tilde(client):
    r = client.post("/api/bookings", json=booking(client.app_module, menu="art69", start=11 * 60))
    assert r.status_code == 201
    assert "69,000원~" in r.get_json()["booking"]["price"]  # 화면에는 가격이 보여요
    assert "원~" not in r.get_json()["sms"]                   # 안내 문자에는 금액을 넣지 않아요


def test_lash_menus_use_full_names_in_messages(client):
    """메뉴 칸에는 '속눈썹 연장'처럼 짧게 보여도, 문자에는 어떤 종류인지 전체 이름이 나가요."""
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am, menu="lash_personal", start=11 * 60))
    assert r.status_code == 201 and "속눈썹 연장 (퍼스널 맞춤)" in r.get_json()["sms"]
    r = client.post("/api/bookings", json=booking(am, menu="lash_pp_vital", start=13 * 60))
    assert r.status_code == 201 and "바이탈 펌 (PP래쉬)" in r.get_json()["sms"]


def test_home_and_booking_pages(client):
    landing = client.get("/").get_data(as_text=True)
    assert "TANRY" in landing and 'href="/dongtan"' in landing
    assert "디자인 둘러보기" in client.get("/dongtan").get_data(as_text=True)
    assert "시술 고르기" in client.get("/book").get_data(as_text=True)


def test_today_times_hide_customer_info_and_skip_booked(client):
    am = client.app_module
    today = am.open_days()[0]["date"]
    data = client.get("/api/today").get_json()
    assert data["date"] == today and "times" in data
    body = client.get("/api/today").get_data(as_text=True)
    assert "010" not in body


def test_shop_info_has_map_and_instagram_links(client):
    shop = client.get("/api/config").get_json()["shop"]
    assert shop["map_url"].startswith("https://map.naver.com/")
    assert shop["instagram_url"].startswith("https://www.instagram.com/")
    menu = client.get("/api/config").get_json()["menu"]
    assert all("instagram" in m for m in menu)


def test_today_times_from_morning(client, monkeypatch):
    """아침 9시에 열면 10시부터 보이고, 이미 꽉 찬 시간은 빠져요."""
    from datetime import datetime
    am = client.app_module
    morning = datetime.now(am.KST).replace(hour=9, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(am.core, "now_kst", lambda: morning)
    today = morning.date().isoformat()
    times = [t["start"] for t in client.get("/api/today").get_json()["times"]]
    assert times[0] == 10 * 60
    # 두 선생님 모두 10시에 예약하면 10시는 사라져요
    for d in ("suah", "harin"):
        r = client.post("/api/bookings", json=booking(am, date=today, designer=d, start=10 * 60, menu="gel_one"))
        assert r.status_code == 201
    times = [t["start"] for t in client.get("/api/today").get_json()["times"]]
    assert 10 * 60 not in times and 11 * 60 in times
    # 첫 화면은 영업시간 전체를 보여주고, 10시는 '불가'로 표시해요
    slots = client.get("/api/today").get_json()["slots"]
    assert slots[0] == {"start": 10 * 60, "label": "오전 10:00", "available": False}
    assert len(slots) == 20 and slots[-1]["start"] == 19 * 60 + 30


def test_real_shop_links(client):
    shop = client.get("/api/config").get_json()["shop"]
    assert shop["instagram_url"] == "https://www.instagram.com/tanry_dongtan_lake/"
    assert shop["map_url"].startswith("https://map.naver.com/p/entry/place/1217475958")
    assert shop["map_url_mobile"] == "https://m.place.naver.com/place/1217475958/home"


def test_real_address_and_phone_in_messages(client):
    shop = client.get("/api/config").get_json()["shop"]
    assert shop["phone"] == "0507-1480-1136" and "동탄순환대로 127-9" in shop["address"]
    sms_text = client.post("/api/bookings", json=booking(client.app_module)).get_json()["sms"]
    assert "0507-1480-1136" not in sms_text and "우성애비뉴타워 3층 310호" in sms_text  # 문자에는 전화번호 없음
    assert "위 링크에서 직접" in sms_text and "카카오톡 채널" in sms_text


def test_vercel_rewritten_api_path_is_restored(client):
    """버셀이 /api/config 를 /api/index?__path=config 로 바꿔 보내도 제대로 대답해요."""
    am = client.app_module
    assert client.get("/api/index?__path=config").get_json()["shop"]["phone"]
    r = client.get(f"/api/index?__path=availability&date={open_day(am)}&menu=gel_one&designer=suah")
    assert r.status_code == 200 and r.get_json()["times"]
    r = client.post("/api/index?__path=bookings", json=booking(am))
    assert r.status_code == 201
    # __path 없이 /api/index 로 와도, 원래 주소 정보가 있으면 되돌려요
    r = client.get("/api/index", headers={"X-Matched-Path": "/api/today"})
    assert r.status_code == 200 and "times" in r.get_json()


def test_cancel_message_points_to_booking_site(client):
    am = client.app_module
    client.post("/api/bookings", json=booking(am))
    login(client)
    b = client.get(f"/api/owner/bookings?date={open_day(am)}").get_json()["bookings"][0]
    text = client.post(f"/api/owner/bookings/{b['id']}/cancel").get_json()["sms"]
    assert "다시 예약하시려면 https://tnl-booking.vercel.app 를 이용해주세요." in text


def test_availability_all_matches_single_day(client):
    """14일치를 한 번에 받아도 날짜 하나씩 물어본 것과 똑같아요."""
    am = client.app_module
    client.post("/api/bookings", json=booking(am, start=14 * 60))
    all_days = client.get("/api/availability-all?menu=gel_one&designer=suah").get_json()["days"]
    d = open_day(am)
    single = client.get(f"/api/availability?date={d}&menu=gel_one&designer=suah").get_json()["times"]
    assert all_days[d] == single
    assert len(all_days) == len([x for x in am.open_days() if not x["closed"]])
    body = client.get("/api/availability-all?menu=gel_one&designer=any").get_data(as_text=True)
    assert "테스트" not in body and "010" not in body


# ===================== 보안 검사 =====================

def test_login_locks_after_5_wrong_passwords(client, monkeypatch):
    """비밀번호를 5번 틀리면 15분 동안 맞는 비밀번호로도 로그인이 안 돼요."""
    monkeypatch.setattr(time, "sleep", lambda s: None)
    for _ in range(5):
        assert client.post("/api/owner/login", json={"password": "wrong"}).status_code == 401
    r = client.post("/api/owner/login", json={"password": "practice1234"})
    assert r.status_code == 429 and "15분" in r.get_json()["error"]


def test_successful_login_resets_fail_count(client, monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    for _ in range(4):
        client.post("/api/owner/login", json={"password": "wrong"})
    assert login(client).status_code == 200
    for _ in range(4):
        assert client.post("/api/owner/login", json={"password": "wrong"}).status_code == 401


def test_booking_spam_from_same_place_is_blocked(client):
    """같은 곳에서 1시간에 6번째 예약은 막혀요 (번호가 달라도)."""
    am = client.app_module
    for i in range(5):
        r = client.post("/api/bookings", json=booking(am, phone=f"0101234{1000 + i}", start=(10 + i) * 60))
        assert r.status_code == 201, r.get_json()
    r = client.post("/api/bookings", json=booking(am, phone="01099998888", start=16 * 60))
    assert r.status_code == 429


def test_same_phone_cannot_hog_slots(client):
    """같은 번호로는 앞으로의 예약이 3건까지만 돼요."""
    am = client.app_module
    days = [d["date"] for d in am.open_days()[1:] if not d["closed"]]
    for i in range(3):
        assert client.post("/api/bookings", json=booking(am, date=days[i], start=11 * 60)).status_code == 201
    r = client.post("/api/bookings", json=booking(am, date=days[3], start=11 * 60))
    assert r.status_code == 429


def test_owner_phone_bookings_are_not_rate_limited(client):
    am = client.app_module
    login(client)
    days = [d["date"] for d in am.open_days()[1:] if not d["closed"]]
    for i in range(6):
        assert client.post("/api/owner/bookings", json=booking(am, date=days[i], start=11 * 60)).status_code == 201


def test_hidden_spam_field_blocks_bots(client):
    r = client.post("/api/bookings", json=booking(client.app_module, website="http://spam.example"))
    assert r.status_code == 400
    login(client)
    assert client.get(f"/api/owner/bookings?date={open_day(client.app_module)}").get_json()["bookings"] == []


def test_old_customer_data_is_deleted_after_3_months(client):
    """예약일로부터 3개월이 지난 손님 정보와 문자 기록은 자동으로 지워져요."""
    from datetime import timedelta
    am = client.app_module
    client.get("/api/config")  # 표가 만들어지도록 한 번 불러요
    conn = am.database.connect()
    old_date = (am.now_kst().date() - timedelta(days=91)).isoformat()
    recent_date = (am.now_kst().date() - timedelta(days=30)).isoformat()
    ids = []
    for d in (old_date, recent_date):
        ids.append(conn.insert(
            'INSERT INTO bookings (date, start, "end", designer, menu, name, phone, memo, source, status, created_at) '
            "VALUES (?, 600, 640, 'suah', 'gel_one', '옛손님', '010-1111-2222', '', 'online', 'booked', 'x')", (d,)))
        conn.execute("INSERT INTO messages (booking_id, kind, phone, text, status, sent_at) VALUES (?, 'confirm', '010-1111-2222', 't', 'practice', 'x')", (ids[-1],))
    assert am.purge_old_data(conn) == 1
    left = [r["date"] for r in conn.fetchall("SELECT date FROM bookings")]
    msgs = conn.fetchall("SELECT booking_id FROM messages")
    conn.close()
    assert left == [recent_date] and [m["booking_id"] for m in msgs] == [ids[1]]


def test_cron_purge_requires_secret_on_server(client, monkeypatch):
    am = client.app_module
    monkeypatch.setattr(am.core, "ON_SERVER", True)
    monkeypatch.delenv("CRON_SECRET", raising=False)
    assert client.get("/api/cron/purge").status_code == 403
    monkeypatch.setenv("CRON_SECRET", "s3cret-value")
    assert client.get("/api/cron/purge").status_code == 401
    r = client.get("/api/cron/purge", headers={"Authorization": "Bearer s3cret-value"})
    assert r.status_code == 200 and r.get_json()["ok"]


def test_security_headers_are_sent(client):
    for path in ("/", "/book", "/api/config"):
        h = client.get(path).headers
        assert "frame-ancestors 'none'" in h["Content-Security-Policy"]
        # 자바스크립트는 우리 파일만. (inline-speculation-rules는 '미리 불러올 화면 목록'만 허용하고, 코드는 실행 못 해요)
        assert "script-src 'self' 'inline-speculation-rules';" in h["Content-Security-Policy"]
        assert h["X-Content-Type-Options"] == "nosniff"
        assert h["X-Frame-Options"] == "DENY"


def test_requests_from_other_sites_are_blocked(client):
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am), headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/owner/login", json={"password": "practice1234"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert client.post("/api/bookings", json=booking(am), headers={"Origin": "http://localhost"}).status_code == 201


def test_logs_do_not_contain_customer_phone(client, capsys):
    client.post("/api/bookings", json=booking(client.app_module, phone="010-5555-4321"))
    out = capsys.readouterr().out
    assert "5555" not in out and "010-****-4321" in out


def test_privacy_page_and_too_big_requests(client):
    assert "개인정보처리방침" in client.get("/privacy").get_data(as_text=True)
    r = client.post("/api/bookings", data="x" * 40000, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_pages_have_no_inline_scripts():
    """화면 파일 안에 직접 쓴 스크립트가 없어야 엄격한 보안 규칙(script-src 'self')이 동작해요."""
    import pathlib
    import re
    for page in pathlib.Path(__file__).resolve().parent.parent.joinpath("public/static").glob("*.html"):
        html = page.read_text()
        # 화면 미리 불러오기 목록(speculationrules)은 코드가 아니라서 괜찮아요
        assert not re.search(r"<script(?![^>]*\bsrc=)(?![^>]*type=\"speculationrules\")[^>]*>", html), page.name
        assert not re.search(r"\son[a-z]+=", html), page.name


# ===================== 내 예약 확인 =====================

def test_booking_gives_code_link_and_sms_contains_them(client):
    r = client.post("/api/bookings", json=booking(client.app_module)).get_json()
    code, my_url = r["booking"]["code"], r["booking"]["my_url"]
    assert len(code) == 8 and my_url.startswith("/my/") and len(my_url) > 20
    assert f"예약번호: {code}" in r["sms"] and f"https://tnl-booking.vercel.app{my_url}" in r["sms"]


def test_customer_can_see_own_booking_by_link(client):
    r = client.post("/api/bookings", json=booking(client.app_module, name="홍길동", memo="비밀 요청")).get_json()
    data = client.get("/api" + r["booking"]["my_url"]).get_json()
    b = data["bookings"][0]
    assert b["status"] == "booked" and b["name"] == "홍*동" and b["phone"] == "010-****-5678"
    body = client.get("/api" + r["booking"]["my_url"]).get_data(as_text=True)
    assert "비밀 요청" not in body and "1234" not in body  # 요청사항·번호 가운데는 안 보여요


def test_lookup_with_code_only(client):
    r = client.post("/api/bookings", json=booking(client.app_module)).get_json()
    code = r["booking"]["code"]
    ok = client.post("/api/my/lookup", json={"code": code.lower()})
    assert ok.status_code == 200 and ok.get_json()["bookings"][0]["code"] == code
    assert ok.get_json()["my_url"] == r["booking"]["my_url"]
    assert client.post("/api/my/lookup", json={"code": "AAAAAAAA"}).status_code == 404
    assert client.post("/api/my/lookup", json={"code": "ABC"}).status_code == 400


def test_lookup_guessing_is_locked_after_10_tries(client):
    for i in range(10):
        assert client.get(f"/api/my/wrongtoken{i:04d}xyz").status_code == 404
    r = client.post("/api/my/lookup", json={"code": "ABCDEFGH"})
    assert r.status_code == 429


def test_canceled_booking_shows_canceled(client):
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am)).get_json()
    login(client)
    b = client.get(f"/api/owner/bookings?date={open_day(am)}").get_json()["bookings"][0]
    assert b["code"] == r["booking"]["code"]
    client.post(f"/api/owner/bookings/{b['id']}/cancel")
    assert client.get("/api" + r["booking"]["my_url"]).get_json()["bookings"][0]["status"] == "canceled"


def test_old_bookings_get_codes_and_my_page_serves(client):
    am = client.app_module
    client.get("/api/config")
    conn = am.database.connect()
    conn.insert('INSERT INTO bookings (date, start, "end", designer, menu, name, phone, memo, source, status, created_at) '
                "VALUES (?, 600, 640, 'suah', 'gel_one', '예전손님', '010-1111-2222', '', 'online', 'booked', 'x')", (open_day(am),))
    am.fill_missing_codes(conn)
    row = conn.fetchone("SELECT code, token FROM bookings WHERE name = '예전손님'")
    conn.close()
    assert row["code"] and row["token"]
    assert "내 예약 확인" in client.get("/my").get_data(as_text=True)
    assert "내 예약 확인" in client.get("/my/abc").get_data(as_text=True)


# ===================== 가게 PC 새 예약 알림 =====================

def test_new_bookings_feed(client):
    am = client.app_module
    assert client.get("/api/owner/new").status_code == 401
    login(client)
    first = client.get("/api/owner/new").get_json()
    assert first["bookings"] == []
    start_id = first["latest_id"]
    client.post("/api/bookings", json=booking(am, name="새손님"))
    data = client.get(f"/api/owner/new?after={start_id}").get_json()
    assert [b["name"] for b in data["bookings"]] == ["새손님"] and data["bookings"][0]["source"] == "online"
    assert data["latest_id"] > start_id
    assert client.get(f"/api/owner/new?after={data['latest_id']}").get_json()["bookings"] == []


def test_login_expires_after_12_hours_unless_remembered(client, monkeypatch):
    am = client.app_module
    real_time = time.time
    login(client)
    assert client.get("/api/owner/me").get_json()["owner"] is True
    monkeypatch.setattr(time, "time", lambda: real_time() + 13 * 3600)
    assert client.get("/api/owner/me").get_json()["owner"] is False
    assert client.get("/api/owner/bookings").status_code == 401
    monkeypatch.setattr(time, "time", real_time)
    assert client.post("/api/owner/login", json={"password": "practice1234", "remember": True}).get_json()["remember"]
    monkeypatch.setattr(time, "time", lambda: real_time() + 29 * 24 * 3600)
    assert client.get("/api/owner/me").get_json()["owner"] is True
    monkeypatch.setattr(time, "time", lambda: real_time() + 31 * 24 * 3600)
    assert client.get("/api/owner/me").get_json()["owner"] is False


def test_owner_month_counts(client):
    am = client.app_module
    assert client.get("/api/owner/month").status_code == 401
    login(client)
    d = open_day(am)
    client.post("/api/bookings", json=booking(am, start=11 * 60))
    client.post("/api/bookings", json=booking(am, designer="harin", phone="010-2222-3333", start=11 * 60))
    data = client.get(f"/api/owner/month?month={d[:7]}").get_json()
    assert data["counts"][d] == 2 and data["today"] == am.now_kst().date().isoformat()
    assert client.get("/api/owner/month?month=bad").status_code == 400


def test_owner_week_sales(client):
    """주간 매출: 그 주 월~일 7칸, 시술 가격 합계, 취소한 예약은 빼요."""
    am = client.app_module
    assert client.get("/api/owner/week").status_code == 401
    login(client)
    d = open_day(am)
    b = booking(am, start=11 * 60)
    client.post("/api/bookings", json=b)
    client.post("/api/bookings", json=booking(am, designer="harin", phone="010-2222-3333", start=11 * 60))
    harin = next(x for x in client.get(f"/api/owner/bookings?date={d}").get_json()["bookings"] if x["designer"] == "harin")
    assert client.post(f"/api/owner/bookings/{harin['id']}/cancel").status_code == 200
    data = client.get(f"/api/owner/week?date={d}").get_json()
    price = am.menu_of(b["menu"])["price"]
    assert len(data["days"]) == 7 and d in [x["date"] for x in data["days"]]
    assert am.datetime.strptime(data["start"], "%Y-%m-%d").weekday() == 0
    day = next(x for x in data["days"] if x["date"] == d)
    assert day["sales"] == price and day["count"] == 1
    assert data["total"] == price and data["prev_total"] == 0
    assert client.get("/api/owner/week?date=bad").status_code == 400



def test_message_templates_match_kakao_drafts(client):
    """알림톡 심사용 문장과 똑같이 나가는지 확인해요."""
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am, name="홍길동", start=14 * 60)).get_json()
    code, token = r["booking"]["code"], r["booking"]["my_url"].split("/")[-1]
    d = am.sms.date_label(open_day(am))
    assert r["sms"] == (
        "[티앤리 동탄호수점] 예약 확정 안내\n\n"
        "홍길동 고객님, 예약이 확정되었습니다.\n\n"
        f"▶ 일시: {d} 오후 2:00\n"
        "▶ 시술: 젤네일 원컬러 (원장 수아)\n"
        f"▶ 예약번호: {code}\n"
        "▶ 주소: 경기 화성시 동탄구 동탄순환대로 127-9 우성애비뉴타워 3층 310호\n\n"
        f"예약 내역 확인하기 👉🏻 https://tnl-booking.vercel.app/my/{token}\n"
        "변경·취소는 위 링크에서 직접 하실 수 있어요.\n"
        "문의는 카카오톡 채널로 남겨 주세요.")
    login(client)
    b = client.get(f"/api/owner/bookings?date={open_day(am)}").get_json()["bookings"][0]
    text = client.post(f"/api/owner/bookings/{b['id']}/remind").get_json()["sms"]
    assert text == (
        "[티앤리 동탄호수점] 방문 안내\n\n"
        f"홍길동 고객님, {d} 오후 2:00 젤네일 원컬러 예약이 있습니다.\n"
        "늦지 않게 방문 부탁드립니다.\n\n"
        f"예약 내역 확인하기 👉🏻 https://tnl-booking.vercel.app/my/{token}")


# ===== AI 자동 채우기 =====
def fake_ai(monkeypatch, app_module, answer):
    """진짜 AI 대신 정해진 답을 돌려주고, AI에게 보낸 글을 기록해요."""
    sent = {}

    def fake(system, user, dates):
        sent["user"], sent["dates"] = user, dates
        return answer

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(app_module.ai_fill, "call_claude", fake)
    return sent


def ai_answer(**over):
    a = {"name": "", "phone_spoken": "", "menu": "", "date": "", "time": "", "memo": ""}
    a.update(over)
    return a


def test_ai_parse_needs_login(client):
    assert client.post("/api/owner/parse", json={"text": "내일 2시"}).status_code == 401


def test_parse_without_ai_key_uses_basic_fill(client):
    am = client.app_module
    login(client)
    assert client.get("/api/owner/me").get_json()["ai"] is False
    tomorrow = (am.now_kst().date() + timedelta(days=1)).isoformat()
    r = client.post("/api/owner/parse", json={"text": "내일 오후 2시 김민지 손님 젤네일 그라데이션 원장님으로 번호 010 1234 5678"})
    assert r.status_code == 200
    data = r.get_json()
    assert data["by"] == "basic" and data["missing"] == []
    assert data["fields"] == {"name": "김민지", "phone": "010-1234-5678", "menu": "gel_grad", "designer": "any",
                              "date": tomorrow, "start": 14 * 60}
    assert client.post("/api/owner/parse", json={"text": "  "}).status_code == 400


def test_basic_fill_rules():
    from datetime import date
    import call_parse as cp
    today = date(2026, 12, 7)  # 월요일
    days = [{"date": (today + timedelta(days=i)).isoformat(), "closed": False} for i in range(30)]
    P = lambda t: cp.parse(t, today.isoformat(), days)["fields"]
    f = P("12월 10일 세 시 반 이서연 고객님 속눈썹 펌 공일공 구팔칠육 오사삼이 실장님")
    assert f["date"] == "2026-12-10" and f["start"] == 15 * 60 + 30 and f["name"] == "이서연"
    assert f["menu"] == "lash_pp_vital" and f["phone"] == "010-9876-5432"
    assert P("다음 주 토요일 11시 패디 해 주세요")["date"] == "2026-12-19"
    assert P("토요일 오전 11시")["date"] == "2026-12-12" and P("토요일 오전 11시")["start"] == 11 * 60
    assert P("모레 7시 이달의 아트 5.9")["menu"] == "art59" and P("모레 7시")["start"] == 19 * 60
    assert P("내일모레 2시")["date"] == "2026-12-09"
    f = P("2시로 했다가 4시로 바꿨어요 15일")
    assert f["start"] == 16 * 60 and f["date"] == "2026-12-15"
    assert "start" not in P("오후 9시")  # 영업시간 밖
    assert "start" not in P("2시 15분")  # 30분 단위만
    assert "name" not in P("원장님 예약이요")
    assert P("한 시 반 예약")["start"] == 13 * 60 + 30
    assert P("네 시술은 젤네일이요 다섯 시")["start"] == 17 * 60


def test_ai_parse_fills_fields_and_hides_phone(client, monkeypatch):
    m = client.app_module
    day = open_day(m)
    sent = fake_ai(monkeypatch, m, ai_answer(name="김민지", menu="gel_one",
                                              date=day, time="14:00", memo="제거 필요"))
    login(client)
    assert client.get("/api/owner/me").get_json()["ai"] is True
    r = client.post("/api/owner/parse", json={"text": "내일 오후 2시 김민지 젤네일 원장님, 번호 010 9876 5432 제거 필요"})
    assert r.status_code == 200
    data = r.get_json()
    assert data["fields"] == {"name": "김민지", "phone": "010-9876-5432", "menu": "gel_one", "designer": "any",
                              "date": day, "start": 14 * 60, "memo": "제거 필요"}
    assert data["missing"] == []
    # 휴대폰 번호는 AI에게 보내지 않아요
    assert "9876" not in sent["user"] and "[전화번호]" in sent["user"]
    assert day in sent["dates"]


def test_ai_parse_drops_bad_values(client, monkeypatch):
    m = client.app_module
    fake_ai(monkeypatch, m, ai_answer(name="박수진", phone_spoken="공일공", menu="nope",
                                      date="1999-01-01", time="19:30"))
    login(client)
    data = client.post("/api/owner/parse", json={"text": "박수진입니다"}).get_json()
    assert data["fields"] == {"name": "박수진", "designer": "any", "start": 19 * 60 + 30}
    assert data["missing"] == ["휴대폰 번호", "시술", "날짜"]


def test_ai_parse_spoken_phone_and_late_time(client, monkeypatch):
    m = client.app_module
    # 19:30 시작 + 젤네일 40분 → 20:00 넘어서 시간은 비워요
    fake_ai(monkeypatch, m, ai_answer(phone_spoken="01055556666", menu="gel_one", time="19:30"))
    login(client)
    f = client.post("/api/owner/parse", json={"text": "공일공 오오오오 육육육육"}).get_json()["fields"]
    assert f["phone"] == "010-5555-6666"
    assert "start" not in f


def test_ai_parse_empty_and_too_long(client, monkeypatch):
    fake_ai(monkeypatch, client.app_module, ai_answer())
    login(client)
    assert client.post("/api/owner/parse", json={"text": "  "}).status_code == 400
    assert client.post("/api/owner/parse", json={"text": "가" * 4001}).status_code == 400


def test_ai_parse_error_message(client, monkeypatch):
    m = client.app_module

    def broken(system, user, dates):
        raise m.ai_fill.AiError("AI 서버에 잠깐 문제가 있어요. 조금 뒤 다시 눌러 주세요.")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(m.ai_fill, "call_claude", broken)
    login(client)
    r = client.post("/api/owner/parse", json={"text": "내일 2시"})
    assert r.status_code == 502
    assert "AI 서버" in r.get_json()["error"]


def test_ai_parse_rate_limit(client, monkeypatch):
    m = client.app_module
    fake_ai(monkeypatch, m, ai_answer())
    monkeypatch.setattr(m.admin, "AI_MAX_PER_HOUR", 2)
    login(client)
    codes = [client.post("/api/owner/parse", json={"text": "내일"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_ai_schema_and_prompt_use_real_menu(client):
    ai = client.app_module.ai_fill
    s = ai.schema(["2026-12-06"])
    assert "gel_one" in s["properties"]["menu"]["enum"]
    assert s["properties"]["date"]["enum"] == ["2026-12-06", ""]
    assert "10:00" in s["properties"]["time"]["enum"] and "20:00" not in s["properties"]["time"]["enum"]
    assert "젤네일 원컬러" in ai.system_prompt() and "designer" not in s["properties"]


def test_menu_photo_links(client):
    menu = {m["id"]: m["instagram"] for m in client.get("/api/config").get_json()["menu"]}
    assert menu["gel_one"] == "https://www.instagram.com/p/DgZzSiYPK96/"
    assert menu["art49"] == menu["art59"] == menu["art69"] == "https://www.instagram.com/p/DgNJD8IIMQH/?img_index=1"
    assert menu["lash_personal"] == "https://www.instagram.com/p/DgGpFkthEHP/"
    for no_photo in ("pedi", "handcare", "footcare", "foot", "wax_face"):
        assert menu[no_photo] == ""


def test_kakao_channel_link(client, monkeypatch):
    m = client.app_module
    assert client.get("/api/config").get_json()["shop"]["kakao_url"] == ""  # 비워두면 버튼 숨김
    monkeypatch.setitem(m.SHOP, "kakao_channel", "https://pf.kakao.com/_abc")
    assert client.get("/api/config").get_json()["shop"]["kakao_url"] == "https://pf.kakao.com/_abc"
    monkeypatch.setitem(m.SHOP, "kakao_channel", "https://evil.example/")
    assert client.get("/api/config").get_json()["shop"]["kakao_url"] == ""


# ===== 손님 리뷰 =====
def past_booking(am, token="tok_past_visit_123456", name="김민지", days_ago=1, phone="010-1111-2222", start=600, end=640, code="ABCDEFGH"):
    """며칠 전(기본: 어제) 다녀간 손님의 예약을 장부에 바로 넣어요."""
    day = (am.now_kst().date() - timedelta(days=days_ago)).isoformat()
    conn = am.database.connect()
    conn.insert(
        'INSERT INTO bookings (date, start, "end", designer, menu, name, phone, memo, source, status, created_at, code, token) '
        "VALUES (?, ?, ?, 'suah', 'gel_one', ?, ?, '', 'online', 'booked', 'x', ?, ?)",
        (day, start, end, name, phone, code, token))
    conn.close()
    return token


def test_customer_can_review_after_visit(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert b["status"] == "done" and b["can_review"] is True and b["review"] is None

    r = client.post("/api/reviews", json={"agree": True, "token": token, "rating": 5, "text": "  너무 예뻐요!\n\n\n\n또 올게요  "})
    assert r.status_code == 200
    assert r.get_json()["review"]["text"] == "너무 예뻐요!\n\n또 올게요"
    assert client.post("/api/reviews", json={"agree": True, "token": token, "rating": 4, "text": "한 번 더 써요"}).status_code == 409

    data = client.get("/api/reviews").get_json()
    assert data["count"] == 1 and data["average"] == 5.0 and data["more"] is False
    rv = data["reviews"][0]
    assert rv["name"] == "김*지" and rv["menu_name"] and "hidden" not in rv and "phone" not in rv

    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert b["can_review"] is False and b["review"]["rating"] == 5

    # 손님이 자기 리뷰를 지울 수 있어요
    assert client.post("/api/reviews/delete", json={"token": token}).status_code == 200
    assert client.get("/api/reviews").get_json()["count"] == 0


def test_review_needs_finished_visit_and_valid_input(client):
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am))
    future_token = r.get_json()["booking"]["my_url"].split("/")[-1]
    r = client.post("/api/reviews", json={"agree": True, "token": future_token, "rating": 5, "text": "미리 써 볼게요"})
    assert r.status_code == 400 and "시술을 받은 뒤" in r.get_json()["error"]

    token = past_booking(am)
    assert client.post("/api/reviews", json={"agree": True, "token": token, "rating": 0, "text": "별점 없음"}).status_code == 400
    assert client.post("/api/reviews", json={"agree": True, "token": token, "rating": 6, "text": "별점 너무 큼"}).status_code == 400
    assert client.post("/api/reviews", json={"agree": True, "token": token, "rating": 5, "text": "짧음"}).status_code == 400
    assert client.post("/api/reviews", json={"agree": True, "token": token, "rating": 5, "text": "가" * 501}).status_code == 400
    assert client.post("/api/reviews", json={"agree": True, "token": "wrong_token_value", "rating": 5, "text": "없는 예약이에요"}).status_code == 400
    assert client.get("/api/reviews").get_json()["count"] == 0


def test_canceled_booking_cannot_be_reviewed(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    conn = am.database.connect()
    conn.execute("UPDATE bookings SET status = 'canceled' WHERE token = ?", (token,))
    conn.close()
    assert client.get(f"/api/my/{token}").get_json()["bookings"][0]["can_review"] is False
    assert client.post("/api/reviews", json={"agree": True, "token": token, "rating": 5, "text": "취소했는데 써요"}).status_code == 400


def test_owner_can_hide_and_delete_reviews(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    client.post("/api/reviews", json={"agree": True, "token": token, "rating": 2, "text": "별로였어요 그냥"})
    assert client.get("/api/owner/reviews").status_code == 401
    login(client)
    rid = client.get("/api/owner/reviews").get_json()["reviews"][0]["id"]

    assert client.post(f"/api/owner/reviews/{rid}/hidden", json={"hidden": True}).get_json()["hidden"] is True
    assert client.get("/api/reviews").get_json() == {"count": 0, "average": None, "reviews": [], "more": False}
    assert client.get("/api/owner/reviews").get_json()["reviews"][0]["hidden"] is True
    assert client.get(f"/api/my/{token}").get_json()["bookings"][0]["review"]["hidden"] is True

    client.post(f"/api/owner/reviews/{rid}/hidden", json={"hidden": False})
    assert client.get("/api/reviews").get_json()["count"] == 1
    assert client.delete(f"/api/owner/reviews/{rid}").status_code == 200
    assert client.get("/api/owner/reviews").get_json()["reviews"] == []


def test_reviews_page_and_paging(client):
    am = client.app_module
    assert client.get("/reviews").status_code == 200
    client.get("/api/config")
    for i in range(am.REVIEW_PAGE + 2):
        client.post("/api/reviews", json={"agree": True, "token": past_booking(am, token=f"tok_paging_{i:04d}xx"), "rating": 4, "text": f"리뷰 번호 {i}"})
        am_conn = am.database.connect(); am_conn.execute("DELETE FROM rate_events"); am_conn.close()
    first = client.get("/api/reviews").get_json()
    assert first["count"] == am.REVIEW_PAGE + 2 and len(first["reviews"]) == am.REVIEW_PAGE and first["more"] is True
    assert first["reviews"][0]["text"] == f"리뷰 번호 {am.REVIEW_PAGE + 1}"  # 최신순
    rest = client.get(f"/api/reviews?offset={am.REVIEW_PAGE}").get_json()
    assert len(rest["reviews"]) == 2 and rest["more"] is False


def test_review_stays_after_booking_is_purged(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    client.post("/api/reviews", json={"agree": True, "token": token, "rating": 5, "text": "오래 남는 리뷰"})
    conn = am.database.connect()
    conn.execute("DELETE FROM bookings")
    conn.close()
    assert client.get("/api/reviews").get_json()["count"] == 1


def test_review_only_within_7_days(client):
    am = client.app_module
    client.get("/api/config")
    old = past_booking(am, token="tok_eight_days_ago_1", days_ago=8)
    ok = past_booking(am, token="tok_seven_days_ago_1", days_ago=7)
    b = client.get(f"/api/my/{old}").get_json()["bookings"][0]
    assert b["can_review"] is False and "7일" in b["review_note"]
    r = client.post("/api/reviews", json={"agree": True, "token": old, "rating": 5, "text": "늦게 쓰는 리뷰"})
    assert r.status_code == 400 and "7일" in r.get_json()["error"]
    assert client.post("/api/reviews", json={"agree": True, "token": ok, "rating": 5, "text": "딱 7일째 리뷰"}).status_code == 200


def test_review_allowed_once_treatment_started(client, monkeypatch):
    """QR은 시술이 끝나자마자 찍으니까, 예약 끝나는 시간 전이라도 시술이 시작됐으면 쓸 수 있어요."""
    from datetime import datetime
    am = client.app_module
    client.get("/api/config")
    now = datetime.now(am.KST).replace(hour=14, minute=30, second=0, microsecond=0)
    monkeypatch.setattr(am.core, "now_kst", lambda: now)
    started = past_booking(am, token="tok_started_today_1", days_ago=0, start=14 * 60, end=15 * 60)
    later = past_booking(am, token="tok_later_today_01", days_ago=0, start=16 * 60, end=17 * 60)
    assert client.post("/api/reviews", json={"agree": True, "token": started, "rating": 5, "text": "방금 끝났어요"}).status_code == 200
    r = client.post("/api/reviews", json={"agree": True, "token": later, "rating": 5, "text": "아직 시작 전"})
    assert r.status_code == 400 and "시술을 받은 뒤" in r.get_json()["error"]


def test_review_with_booking_code_only(client):
    am = client.app_module
    assert client.get("/review").status_code == 200
    client.get("/api/config")
    past_booking(am, token="tok_counter_qr_0001", phone="010-5555-6666", name="최수빈", code="KM7P3QXA")
    past_booking(am, token="tok_counter_qr_old1", phone="010-5555-6666", days_ago=10, code="OLDVISIT")

    assert client.post("/api/reviews/find", json={"code": "abc"}).status_code == 400
    assert client.post("/api/reviews/find", json={"code": "ZZZZZZZZ"}).status_code == 404
    r = client.post("/api/reviews/find", json={"code": "OLDVISIT"})
    assert r.status_code == 400 and "7일" in r.get_json()["error"]
    r = client.post("/api/reviews/find", json={"code": " km7p-3qxa "})  # 소문자·띄어쓰기도 괜찮아요
    assert r.status_code == 200
    found = r.get_json()["bookings"]
    assert len(found) == 1 and found[0]["name"] == "최*빈" and "token" not in found[0] and "phone" not in found[0]
    ticket = found[0]["ticket"]

    # 표를 고치면 안 돼요
    bad = ticket[:-1] + ("0" if ticket[-1] != "0" else "1")
    assert client.post("/api/reviews", json={"agree": True, "ticket": bad, "rating": 5, "text": "가짜 표로 쓰기"}).status_code == 400
    assert client.post("/api/reviews", json={"agree": True, "ticket": ticket, "rating": 5, "text": "번호만 넣고 썼어요"}).status_code == 200
    # 표로는 리뷰를 지울 수 없어요 (지우기는 손님 확인 링크로만)
    assert client.post("/api/reviews/delete", json={"ticket": ticket}).status_code == 400
    assert client.get("/api/reviews").get_json()["count"] == 1

    r = client.post("/api/reviews/find", json={"code": "KM7P3QXA"})
    assert r.status_code == 409 and r.get_json()["all_done"] is True


def test_owner_review_qr_images(client):
    am = client.app_module
    client.get("/api/config")
    past_booking(am, token="tok_owner_qr_00001")
    assert client.get("/api/owner/review-qr.svg").status_code == 401
    login(client)
    yesterday = (am.now_kst().date() - timedelta(days=1)).isoformat()
    b = client.get(f"/api/owner/bookings?date={yesterday}").get_json()["bookings"][0]
    assert b["review_qr"] is True and b["reviewed"] is False and "token" not in b
    r = client.get(f"/api/owner/bookings/{b['id']}/review-qr.svg")
    assert r.status_code == 200 and r.mimetype == "image/svg+xml" and b"<svg" in r.data
    r = client.get("/api/owner/review-qr.svg")
    assert r.status_code == 200 and b"<svg" in r.data
    assert client.get("/api/owner/bookings/99999/review-qr.svg").status_code == 404


# ===== 리뷰 터치로 쓰기 =====
def test_review_points_match_booked_menu(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)  # gel_one (손 젤)
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert "색감이 예뻐요" in b["review_points"] and "컬이 예뻐요" not in b["review_points"]
    conn = am.database.connect()
    conn.execute("UPDATE bookings SET menu = 'lash_pp_ext' WHERE token = ?", (token,))
    conn.close()
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert "컬이 예뻐요" in b["review_points"] and "색감이 예뻐요" not in b["review_points"]
    found = client.post("/api/reviews/find", json={"code": "ABCDEFGH"}).get_json()["bookings"][0]
    assert found["review_points"] == b["review_points"]


def test_review_draft_without_ai_key_uses_basic_sentence(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    r = client.post("/api/reviews/draft", json={"token": token, "rating": 5,
                                                 "likes": ["색감이 예뻐요", "친절해요", "또 올게요", "<script>지어낸 항목"]})
    data = r.get_json()
    assert r.status_code == 200 and data["by"] == "basic"
    assert data["text"] == "젤네일 원컬러 받았는데 색감이 예쁘고 친절하셔서 다음에도 또 올게요!"
    # 초안은 저장되지 않아요
    assert client.get("/api/reviews").get_json()["count"] == 0
    assert client.post("/api/reviews/draft", json={"token": token, "rating": 0, "likes": ["친절해요"]}).status_code == 400
    assert client.post("/api/reviews/draft", json={"token": token, "rating": 4, "likes": []}).status_code == 400
    assert client.post("/api/reviews/draft", json={"token": "wrong_token_value", "rating": 4, "likes": ["친절해요"]}).status_code == 400


def test_review_draft_with_ai(client, monkeypatch):
    am = client.app_module
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    seen = {}

    def fake_ask(menu_name, rating, likes, note):
        seen.update(menu=menu_name, rating=rating, likes=likes, note=note)
        return "색감이 정말 예쁘고 친절하게 해 주셨어요."
    monkeypatch.setattr(am.ai_review, "ask", fake_ask)
    client.get("/api/config")
    token = past_booking(am)
    r = client.post("/api/reviews/draft", json={"token": token, "rating": 5, "likes": ["친절해요", "색감이 예뻐요"], "note": "  결혼식   앞두고 했어요 "})
    assert r.get_json() == {"text": "색감이 정말 예쁘고 친절하게 해 주셨어요.", "by": "ai"}
    # 화면 순서대로 정리되고, 이름·번호는 AI에 가지 않아요
    assert seen == {"menu": "젤네일 원컬러", "rating": 5, "likes": ["색감이 예뻐요", "친절해요"], "note": "결혼식 앞두고 했어요"}

    def broken(*a):
        raise am.ai_fill.AiError("AI 서버 문제")
    monkeypatch.setattr(am.ai_review, "ask", broken)
    r = client.post("/api/reviews/draft", json={"token": token, "rating": 3, "likes": ["매장이 깨끗해요"]})
    assert r.get_json() == {"by": "basic", "text": "젤네일 원컬러 받았는데 매장도 깨끗했어요."}


def test_review_draft_after_review_is_refused(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    client.post("/api/reviews", json={"agree": True, "token": token, "rating": 5, "text": "이미 쓴 리뷰예요"})
    assert client.post("/api/reviews/draft", json={"token": token, "rating": 5, "likes": ["친절해요"]}).status_code == 409


def test_basic_review_sentence_joins_points_naturally():
    import ai_review
    t = ai_review.template
    assert t("이달의 아트 5.9", 5, ["디자인이 마음에 들어요", "마감이 깔끔해요", "친절해요", "또 올게요"], "") == \
        "이달의 아트 5.9 받았는데 디자인이 마음에 들고 마감이 깔끔해요. 친절하셔서 다음에도 또 올게요!"
    assert t("속눈썹 연장 (PP래쉬)", 5, ["자연스러워요", "눈이 편했어요"], "") == \
        "속눈썹 연장 (PP래쉬) 받았는데 자연스럽고 눈도 편했어요."
    assert t("페이스 왁싱", 4, ["또 올게요"], "") == "페이스 왁싱 받았는데 만족스러워서 다음에도 또 올게요!"
    assert t("손케어", 3, [], "조금 기다렸어요") == "손케어 받았어요. 조금 기다렸어요"
    # 모든 버튼에 이어 쓰는 모양이 있어야 해요
    for kind in ai_review.BY_KIND.values():
        for p in kind + ai_review.COMMON:
            assert p in ai_review.FORMS, p


def jpeg_with_gps(size=(2400, 1600)):
    """위치 정보(GPS EXIF)가 들어간 큰 사진을 만들어요."""
    import io
    from PIL import Image
    im = Image.new("RGB", size, (200, 120, 160))
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (37.0, 12.0, 0.0)}  # GPS
    exif[0x0110] = "TestPhone"
    out = io.BytesIO()
    im.save(out, "JPEG", exif=exif)
    return out.getvalue()


def post_review_with_photos(client, token, files, text="사진이랑 같이 남겨요"):
    import io
    import json as _json
    data = {"data": _json.dumps({"token": token, "rating": 5, "text": text, "agree": True}),
            "photos": [(io.BytesIO(b), f"p{i}.jpg") for i, b in enumerate(files)]}
    return client.post("/api/reviews", data=data, content_type="multipart/form-data")


def test_review_with_photos_strips_location_and_resizes(client):
    import io
    from PIL import Image
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    raw = jpeg_with_gps()
    assert b"TestPhone" in raw
    r = post_review_with_photos(client, token, [raw, raw])
    assert r.status_code == 200, r.get_json()
    pics = r.get_json()["review"]["photos"]
    assert len(pics) == 2

    listed = client.get("/api/reviews").get_json()["reviews"][0]["photos"]
    assert [p["url"] for p in listed] == [p["url"] for p in pics]
    img = client.get(pics[0]["url"])
    assert img.status_code == 200 and img.mimetype == "image/jpeg"
    assert "public" in img.headers["Cache-Control"]
    with Image.open(io.BytesIO(img.data)) as im:
        assert max(im.size) == 1280 and not im.getexif()  # 줄이고, 위치·기종 정보 없음
    assert b"TestPhone" not in img.data

    # 내 예약 확인 화면에도 사진이 보여요
    assert len(client.get(f"/api/my/{token}").get_json()["bookings"][0]["review"]["photos"]) == 2


def test_review_photo_rules(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    small = jpeg_with_gps((300, 200))
    r = post_review_with_photos(client, token, [small] * 4)
    assert r.status_code == 400 and "3장" in r.get_json()["error"]
    r = post_review_with_photos(client, token, [b"<script>alert(1)</script>"])
    assert r.status_code == 400 and "사진" in r.get_json()["error"]
    assert client.get("/api/reviews").get_json()["count"] == 0  # 사진이 잘못되면 리뷰도 저장 안 해요
    r = post_review_with_photos(client, token, [b"x" * (7 * 1024 * 1024)])
    assert r.status_code == 413
    # 글만 있는 리뷰도 그대로 돼요
    r = client.post("/api/reviews", json={"agree": True, "token": token, "rating": 5, "text": "사진 없이 써요"})
    assert r.status_code == 200 and r.get_json()["review"]["photos"] == []


def test_hidden_review_photos_and_deletes(client):
    am = client.app_module
    client.get("/api/config")
    token = past_booking(am)
    pics = post_review_with_photos(client, token, [jpeg_with_gps((300, 200))] * 2).get_json()["review"]["photos"]
    login(client)
    rid = client.get("/api/owner/reviews").get_json()["reviews"][0]["id"]
    client.post(f"/api/owner/reviews/{rid}/hidden", json={"hidden": True})
    assert client.get(pics[0]["url"]).status_code == 200  # 사장님은 숨긴 리뷰 사진도 봐요
    client.post("/api/owner/logout")
    assert client.get(pics[0]["url"]).status_code == 404  # 손님은 못 봐요

    login(client)
    assert client.delete(f"/api/owner/reviews/photos/{pics[0]['id']}").status_code == 200
    assert len(client.get("/api/owner/reviews").get_json()["reviews"][0]["photos"]) == 1
    client.delete(f"/api/owner/reviews/{rid}")
    conn = am.database.connect()
    assert conn.fetchone("SELECT COUNT(*) AS n FROM review_photos")["n"] == 0  # 리뷰를 지우면 사진도 지워져요
    conn.close()


def test_review_gallery_and_book_this_design(client):
    am = client.app_module
    client.get("/api/config")
    assert client.get("/api/reviews/gallery").get_json() == {"photos": [], "more": False}
    t1 = past_booking(am, token="tok_gallery_00001", code="GALLERY1")
    post_review_with_photos(client, t1, [jpeg_with_gps((300, 200))] * 2)
    t2 = past_booking(am, token="tok_gallery_00002", code="GALLERY2", start=700, end=740)
    conn = am.database.connect()
    conn.execute("UPDATE bookings SET menu = 'gel_grad' WHERE token = ?", (t2,))
    conn.execute("DELETE FROM rate_events")
    conn.close()
    post_review_with_photos(client, t2, [jpeg_with_gps((300, 200))])

    g = client.get("/api/reviews/gallery").get_json()
    assert len(g["photos"]) == 3 and g["more"] is False
    first = g["photos"][0]  # 최신 리뷰 사진이 먼저
    assert first["menu"] == "gel_grad" and first["menu_name"] == "젤네일 그라데이션" and first["rating"] == 5
    assert client.get(first["url"]).status_code == 200
    assert client.get("/api/reviews").get_json()["reviews"][0]["menu"] == "gel_grad"

    # 메뉴에서 빠진 시술이면 예약하기 버튼용 id가 없어요
    conn = am.database.connect()
    conn.execute("UPDATE reviews SET menu = 'old_menu' WHERE booking_id = (SELECT id FROM bookings WHERE token = ?)", (t2,))
    conn.close()
    assert client.get("/api/reviews/gallery").get_json()["photos"][0]["menu"] is None

    # 숨긴 리뷰의 사진은 갤러리에 안 나와요
    login(client)
    for r in client.get("/api/owner/reviews").get_json()["reviews"]:
        client.post(f"/api/owner/reviews/{r['id']}/hidden", json={"hidden": True})
    assert client.get("/api/reviews/gallery").get_json()["photos"] == []


def test_config_has_naver_review_url(client):
    url = client.get("/api/config").get_json()["shop"]["naver_review_url"]
    assert url.startswith("https://m.place.naver.com/") and "1217475958" in url


def post_design(client, raw, menu=""):
    import io
    return client.post("/api/owner/designs", data={"menu": menu, "photo": (io.BytesIO(raw), "d.jpg")}, content_type="multipart/form-data")


def test_owner_design_photos_and_home_slides(client):
    import io
    from PIL import Image
    am = client.app_module
    client.get("/api/config")
    assert client.get("/api/designs").get_json() == {"slides": []}
    assert post_design(client, jpeg_with_gps()).status_code == 401  # 사장님만
    login(client)
    assert post_design(client, jpeg_with_gps(), menu="no_such_menu").status_code == 400
    assert post_design(client, b"not a photo").status_code == 400
    assert post_design(client, jpeg_with_gps(), menu="gel_grad").status_code == 200
    assert post_design(client, jpeg_with_gps((400, 300))).status_code == 200

    # 손님 후기 사진은 디자인 사진 뒤에 붙어요
    token = past_booking(am)
    post_review_with_photos(client, token, [jpeg_with_gps((300, 200))])
    slides = client.get("/api/designs").get_json()["slides"]
    assert [s["kind"] for s in slides] == ["design", "design", "review"]
    assert slides[0]["menu"] is None and slides[1]["menu"] == "gel_grad" and slides[1]["menu_name"] == "젤네일 그라데이션"
    img = client.get(slides[1]["url"])
    assert img.status_code == 200 and "public" in img.headers["Cache-Control"]
    with Image.open(io.BytesIO(img.data)) as im:
        assert max(im.size) == 1280 and not im.getexif()

    owner = client.get("/api/owner/designs").get_json()
    assert len(owner["designs"]) == 2 and owner["max"] == am.designs.DESIGN_MAX
    assert client.delete(f"/api/owner/designs/{slides[0]['id']}").status_code == 200
    assert client.get(slides[0]["url"]).status_code == 404
    assert [s["kind"] for s in client.get("/api/designs").get_json()["slides"]] == ["design", "review"]


def test_design_photo_limit(client, monkeypatch):
    am = client.app_module
    monkeypatch.setattr(am.designs, "DESIGN_MAX", 2)
    login(client)
    small = jpeg_with_gps((200, 200))
    assert post_design(client, small).status_code == 200
    assert post_design(client, small).status_code == 200
    r = post_design(client, small)
    assert r.status_code == 400 and "2장" in r.get_json()["error"]


# ===== 손님이 직접 예약 변경·취소 =====
def days_ahead(am, n):
    return [d["date"] for d in am.open_days() if not d["closed"]][n]


def make_future(client, **over):
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am, date=days_ahead(am, 2), **over))
    assert r.status_code == 201, r.get_json()
    return r.get_json()["booking"]["my_url"].split("/")[-1]


def test_customer_cancels_own_booking(client):
    am = client.app_module
    token = make_future(client)
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert b["can_change"] is True and b["change_note"] == "" and b["menu"] == "gel_one"
    assert client.post("/api/my/wrong_token_123/cancel").status_code == 404
    r = client.post(f"/api/my/{token}/cancel")
    assert r.status_code == 200 and "취소" in r.get_json()["sms"]
    assert r.get_json()["bookings"][0]["status"] == "canceled"
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert b["can_change"] is False and "취소된" in b["change_note"]
    assert client.post(f"/api/my/{token}/cancel").status_code == 400  # 두 번 취소는 안 돼요
    # 취소한 시간은 다시 비어요
    times = client.get(f"/api/availability?date={days_ahead(am, 2)}&menu=gel_one&designer=suah").get_json()["times"]
    assert next(t for t in times if t["start"] == 14 * 60)["available"] is True


def test_customer_changes_own_booking(client):
    am = client.app_module
    token = make_future(client)
    code = client.get(f"/api/my/{token}").get_json()["bookings"][0]["code"]
    new_day = days_ahead(am, 3)
    # 내 예약 시간은 변경할 때 빈 시간으로 보여요 (다른 사람에겐 찬 시간)
    day2 = days_ahead(am, 2)
    mine = client.get(f"/api/availability-all?menu=gel_one&designer=any&change={token}").get_json()["days"][day2]
    assert next(t for t in mine if t["start"] == 14 * 60)["available"] is True
    assert client.post(f"/api/my/{token}/change", json={"menu": "gel_one", "date": day2, "start": 14 * 60}).status_code == 400  # 같은 시간
    r = client.post(f"/api/my/{token}/change", json={"menu": "gel_grad", "date": new_day, "start": 16 * 60})
    assert r.status_code == 200, r.get_json()
    assert "변경 전" in r.get_json()["sms"] and "변경 후" in r.get_json()["sms"]
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert b["date"] == new_day and b["menu_name"] == "젤네일 그라데이션" and b["code"] == code  # 예약번호는 그대로
    assert b["time_label"].startswith("오후 4:00")
    # 꽉 찬 시간으로는 못 바꿔요
    client.post("/api/bookings", json=booking(am, date=new_day, start=11 * 60, designer="suah", phone="010-2222-3333"))
    client.post("/api/bookings", json=booking(am, date=new_day, start=11 * 60, designer="harin", phone="010-2222-4444"))
    r = client.post(f"/api/my/{token}/change", json={"menu": "gel_grad", "date": new_day, "start": 11 * 60})
    assert r.status_code == 400 and "다른 시간" in r.get_json()["error"]


def test_self_change_limits(client, monkeypatch):
    am = client.app_module
    token = make_future(client)
    for i, start in enumerate([11 * 60, 12 * 60, 13 * 60]):
        assert client.post(f"/api/my/{token}/change", json={"menu": "gel_one", "date": days_ahead(am, 2), "start": start}).status_code == 200
    r = client.post(f"/api/my/{token}/change", json={"menu": "gel_one", "date": days_ahead(am, 2), "start": 15 * 60})
    assert r.status_code == 400 and "3번까지" in r.get_json()["error"]
    assert client.get(f"/api/my/{token}").get_json()["bookings"][0]["can_change"] is False


def test_no_self_change_close_to_start(client, monkeypatch):
    am = client.app_module
    token = make_future(client)
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    start = am.booking_start_dt({"date": days_ahead(am, 2), "start": 14 * 60})
    monkeypatch.setattr(am.core, "now_kst", lambda: start - timedelta(hours=2))
    b = client.get(f"/api/my/{token}").get_json()["bookings"][0]
    assert b["can_change"] is False and "3시간 전" in b["change_note"]
    r = client.post(f"/api/my/{token}/cancel")
    assert r.status_code == 400 and "가게로 연락" in r.get_json()["error"]


def test_owner_is_told_about_customer_changes(client):
    am = client.app_module
    token = make_future(client)
    login(client)
    first = client.get("/api/owner/new").get_json()
    seen = first["latest_change_id"]
    client.post(f"/api/my/{token}/change", json={"menu": "gel_one", "date": days_ahead(am, 3), "start": 15 * 60})
    client.post(f"/api/my/{token}/cancel")
    data = client.get(f"/api/owner/new?after={first['latest_id']}&after_change={seen}").get_json()
    kinds = [c["kind"] for c in data["changes"]]
    assert kinds == ["change", "cancel"] and data["changes"][0]["name"] == "테스트" and "→" in data["changes"][0]["detail"]
    assert data["latest_change_id"] == data["changes"][-1]["id"]


# ===== 관리자: 예약 옮기기 · 노쇼 · 메뉴 고치기 · 빈자리 알림 =====
def owner_booking_id(client, date):
    return client.get(f"/api/owner/bookings?date={date}").get_json()["bookings"][0]["id"]


def test_owner_moves_booking_keeps_code(client):
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am)).get_json()
    login(client)
    day = open_day(am)
    bid = owner_booking_id(client, day)
    slots = client.get(f"/api/owner/bookings/{bid}/slots").get_json()["days"]
    assert any(t["start"] == 14 * 60 and t["available"] for t in slots[day])  # 자기 자리는 비어 있는 걸로 봐요
    mv = client.post(f"/api/owner/bookings/{bid}/move", json={"date": day, "start": 16 * 60})
    assert mv.status_code == 200 and "예약 변경 안내" in mv.get_json()["sms"]
    b = client.get(f"/api/owner/bookings?date={day}").get_json()["bookings"][0]
    assert b["start"] == 16 * 60 and b["code"] == r["booking"]["code"]
    assert client.post(f"/api/owner/bookings/{bid}/move", json={"date": day, "start": 16 * 60}).status_code == 400


def test_owner_move_rejects_full_slot(client):
    am = client.app_module
    client.post("/api/bookings", json=booking(am, designer="suah"))
    client.post("/api/bookings", json=booking(am, designer="harin", start=16 * 60, phone="010-2222-3333"))
    client.post("/api/bookings", json=booking(am, designer="suah", start=16 * 60, phone="010-4444-5555"))
    login(client)
    day = open_day(am)
    first = [b for b in client.get(f"/api/owner/bookings?date={day}").get_json()["bookings"] if b["start"] == 14 * 60][0]
    r = client.post(f"/api/owner/bookings/{first['id']}/move", json={"date": day, "start": 16 * 60})
    assert r.status_code == 400


def test_noshow_mark_and_count(client, monkeypatch):
    am = client.app_module
    day = open_day(am)
    client.post("/api/bookings", json=booking(am))
    client.post("/api/bookings", json=booking(am, start=17 * 60, designer="harin"))
    login(client)
    rows = client.get(f"/api/owner/bookings?date={day}").get_json()["bookings"]
    first = rows[0]
    assert client.post(f"/api/owner/bookings/{first['id']}/noshow", json={"on": True}).status_code == 400  # 아직 시간 전
    later = am.now_kst() + timedelta(days=10)
    monkeypatch.setattr(am.core, "now_kst", lambda: later)
    assert client.post(f"/api/owner/bookings/{first['id']}/noshow", json={"on": True}).status_code == 200
    rows = client.get(f"/api/owner/bookings?date={day}").get_json()["bookings"]
    other = [b for b in rows if b["id"] != first["id"]][0]
    assert other["noshow_count"] == 1
    assert [b for b in rows if b["id"] == first["id"]][0]["status"] == "noshow"
    assert client.post(f"/api/owner/bookings/{first['id']}/noshow", json={"on": False}).status_code == 200
    rows = client.get(f"/api/owner/bookings?date={day}").get_json()["bookings"]
    assert all(b["noshow_count"] == 0 for b in rows)


def test_owner_edits_menu_price_and_hides(client):
    am = client.app_module
    assert client.get("/api/owner/menu").status_code == 401
    login(client)
    menu = {m["id"]: m for m in client.get("/api/owner/menu").get_json()["menu"]}
    gel = menu["gel_one"]
    r = client.put("/api/owner/menu/gel_one", json={**gel, "price": 45000, "min": 50})
    assert r.status_code == 200
    cfg = {m["id"]: m for m in client.get("/api/config").get_json()["menu"]}
    assert cfg["gel_one"]["price"] == 45000 and cfg["gel_one"]["min"] == 50
    b = client.post("/api/bookings", json=booking(am)).get_json()
    assert b["booking"]["price"] == "45,000원"
    # 숨기면 손님 화면에서 빠지고 예약도 안 돼요
    client.put("/api/owner/menu/gel_one", json={**gel, "hidden": True})
    assert "gel_one" not in {m["id"] for m in client.get("/api/config").get_json()["menu"]}
    assert client.post("/api/bookings", json=booking(am, start=17 * 60)).status_code == 400
    # 처음 값으로 되돌리기
    client.post("/api/owner/menu/gel_one/restore")
    cfg = {m["id"]: m for m in client.get("/api/config").get_json()["menu"]}
    assert cfg["gel_one"]["price"] == 40000
    # 새 메뉴 추가 (같은 종류 뒤에 붙어요)
    r = client.post("/api/owner/menu", json={"name": "젤 제거", "cat": "손 젤", "min": 20, "price": 10000})
    assert r.status_code == 200
    ids = [m["id"] for m in client.get("/api/config").get_json()["menu"]]
    new_id = [i for i in ids if i.startswith("m_")][0]
    assert ids.index(new_id) == ids.index("art69") + 1
    assert client.post("/api/bookings", json=booking(am, menu=new_id, start=17 * 60)).status_code == 201
    assert client.put("/api/owner/menu/gel_one", json={**gel, "price": "abc"}).status_code == 400
    assert client.put("/api/owner/menu/gel_one", json={**gel, "name": ""}).status_code == 400


def test_waitlist_notified_on_cancel(client):
    am = client.app_module
    day = open_day(am)
    # 14시를 두 선생님 모두 채워요
    client.post("/api/bookings", json=booking(am, designer="suah"))
    client.post("/api/bookings", json=booking(am, designer="harin", phone="010-2222-3333"))
    w = {"menu": "gel_one", "date": day, "start": 14 * 60, "name": "대기손님", "phone": "010-7777-8888", "agree": True}
    assert client.post("/api/waitlist", json=w).status_code == 201
    assert client.post("/api/waitlist", json=w).get_json().get("already")
    assert client.post("/api/waitlist", json={**w, "agree": False}).status_code == 400
    login(client)
    data = client.get(f"/api/owner/bookings?date={day}").get_json()
    assert data["waitlist"][0]["status"] == "waiting" and data["waitlist"][0]["time_label"] == "오후 2:00"
    r = client.post(f"/api/owner/bookings/{data['bookings'][0]['id']}/cancel")
    assert r.get_json()["waitlist_notified"] == 1
    data = client.get(f"/api/owner/bookings?date={day}").get_json()
    assert data["waitlist"][0]["status"] == "notified"
    db = am.database.connect()
    try:
        msg = db.fetchone("SELECT text FROM messages WHERE kind = 'waitlist'")
    finally:
        db.close()
    assert "빈자리가 생겼어요" in msg["text"] and f"date={day}" in msg["text"]


def test_waitlist_rejects_free_slot(client):
    am = client.app_module
    day = open_day(am)
    w = {"menu": "gel_one", "date": day, "name": "대기", "phone": "010-7777-8888", "agree": True}
    assert client.post("/api/waitlist", json=w).status_code == 400              # 빈 시간이 있는 날 '아무 시간이나'
    assert client.post("/api/waitlist", json={**w, "start": 15 * 60}).status_code == 400  # 비어 있는 시간


def test_waitlist_limit_per_phone(client):
    am = client.app_module
    days = [d["date"] for d in client.get("/api/config").get_json()["days"] if not d["closed"]][1:5]
    for i, d in enumerate(days):
        db = am.database.connect()
        try:  # 14시를 꽉 채워 둬요 (예약 횟수 제한을 피하려고 장부에 바로 넣어요)
            for des in ("suah", "harin"):
                db.execute('INSERT INTO bookings (date, start, "end", designer, menu, name, phone, source, status, created_at) '
                           "VALUES (?, 840, 880, ?, 'gel_one', '꽉', '010-2000-0001', 'phone', 'booked', '2026-01-01')", (d, des))
        finally:
            db.close()
        r = client.post("/api/waitlist", json={"menu": "gel_one", "date": d, "start": 840, "name": "대기", "phone": "010-7777-8888", "agree": True})
        assert r.status_code == (201 if i < 3 else 400), r.get_json()


def test_review_needs_public_agreement(client):
    am = client.app_module
    client.get("/api/config")  # 장부(표)를 먼저 만들어요
    token = past_booking(am)
    r = client.post("/api/reviews", json={"token": token, "rating": 5, "text": "동의 안 하고 써요"})
    assert r.status_code == 400 and "동의" in r.get_json()["error"]
    assert client.post("/api/reviews", json={"token": token, "rating": 5, "text": "동의 하고 써요", "agree": True}).status_code == 200
