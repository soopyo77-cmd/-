"""예약 서버 자동 검사.  실행: .venv/bin/python -m pytest -q"""

import os
import sys
from datetime import timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    import importlib

    import app as app_module
    importlib.reload(app_module)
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
    assert "예약이 확정되었어요" in r.get_json()["sms"]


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
    # 오후 7시에 90분짜리 아트 → 8시 30분에 끝나서 안 돼요 (마감 8시)
    r = client.post("/api/bookings", json=booking(client.app_module, menu="art59", start=19 * 60))
    assert r.status_code == 400
    # 오후 7시 30분에 30분짜리 손케어 → 8시에 끝나서 돼요
    r = client.post("/api/bookings", json=booking(client.app_module, menu="handcare", start=19 * 60 + 30))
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
