"""'문자 안 나감' 표시·다시 보내기·직접 연락 처리 검사."""

import sms_providers
from test_app import booking, client, login, open_day  # noqa: F401


def failing_booking(client, monkeypatch):
    sms_providers._cache.clear()
    monkeypatch.setenv("SMS_PROVIDER", "practice_fail")
    assert client.post("/api/bookings", json=booking(client.app_module)).status_code == 201
    login(client)
    return client.get(f"/api/owner/bookings?date={open_day(client.app_module)}").get_json()["bookings"][0]


def test_failed_sms_is_flagged_with_reason(client, monkeypatch):
    b = failing_booking(client, monkeypatch)
    assert b["sms_failed"] == 1
    m = b["messages"][0]
    assert m["status"] == "failed" and "연습" in m["error"]


def test_normal_practice_sms_is_not_flagged(client):
    client.post("/api/bookings", json=booking(client.app_module))
    login(client)
    b = client.get(f"/api/owner/bookings?date={open_day(client.app_module)}").get_json()["bookings"][0]
    assert b["sms_failed"] == 0


def test_handled_clears_flag_once(client, monkeypatch):
    b = failing_booking(client, monkeypatch)
    mid = b["messages"][0]["id"]
    assert client.post(f"/api/owner/messages/{mid}/handled").status_code == 200
    assert client.post(f"/api/owner/messages/{mid}/handled").status_code == 409
    b = client.get(f"/api/owner/bookings?date={open_day(client.app_module)}").get_json()["bookings"][0]
    assert b["sms_failed"] == 0 and b["messages"][0]["status"] == "handled"


def test_resend_goes_through_provider_and_never_twice(client, monkeypatch):
    b = failing_booking(client, monkeypatch)
    mid = b["messages"][0]["id"]
    sms_providers._cache.clear()
    monkeypatch.setenv("SMS_PROVIDER", "practice")  # 이제 정상 → 연습 모드로 기록만
    r = client.post(f"/api/owner/messages/{mid}/resend")
    assert r.status_code == 200 and r.get_json()["status"] == "practice"
    assert client.post(f"/api/owner/messages/{mid}/resend").status_code == 409  # 중복 발송 막기
    msgs = client.get(f"/api/owner/bookings?date={open_day(client.app_module)}").get_json()["bookings"][0]["messages"]
    assert [m["status"] for m in msgs] == ["resent", "practice"]
    assert msgs[0]["text"] == msgs[1]["text"]


def test_resend_that_fails_again_shows_again(client, monkeypatch):
    b = failing_booking(client, monkeypatch)
    mid = b["messages"][0]["id"]
    assert client.post(f"/api/owner/messages/{mid}/resend").status_code == 200
    b = client.get(f"/api/owner/bookings?date={open_day(client.app_module)}").get_json()["bookings"][0]
    assert b["sms_failed"] == 1


def test_message_actions_need_owner_login(client):
    assert client.post("/api/owner/messages/1/resend").status_code == 401
    assert client.post("/api/owner/messages/1/handled").status_code == 401


def test_no_shop_phone_in_any_customer_text(client):
    import sms
    from config import SHOP
    b = {"name": "가짜", "menu": "gel_one", "designer": "suah", "date": "2026-12-20", "start": 600, "code": "ABC123", "token": "tok"}
    w = {"name": "가짜", "date": "2026-12-20", "menu": "gel_one"}
    texts = [sms.confirm_text(b), sms.cancel_text(b), sms.change_text(b, b), sms.remind_text(b), sms.waitlist_text(w, 600), sms.waitlist_text(w)]
    for t in texts:
        assert SHOP["phone"] not in t and "tel:" not in t
