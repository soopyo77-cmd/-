"""쉬는 날·휴가 등록 자동 검사.  실행: .venv/bin/python -m pytest -q tests/test_days_off.py"""

from datetime import timedelta

from test_app import booking, client, login  # noqa: F401  (client는 pytest 도구예요)


def day(am, n):
    return (am.now_kst().date() + timedelta(days=n)).isoformat()


def add_off(client, **over):
    body = {"start_date": day(client.app_module, 3), "end_date": day(client.app_module, 5), "designer": "", "reason": "추석 연휴"}
    body.update(over)
    return client.post("/api/owner/days-off", json=body)


def test_days_off_need_owner_login(client):
    assert client.get("/api/owner/days-off").status_code == 401
    assert add_off(client).status_code == 401
    assert client.delete("/api/owner/days-off/1").status_code == 401


def test_shop_wide_range_blocks_every_day_in_range(client):
    am = client.app_module
    login(client)
    assert add_off(client).status_code == 201
    days = {d["date"]: d for d in client.get("/api/config").get_json()["days"]}
    for n in (3, 4, 5):
        assert days[day(am, n)]["closed"] is True
    assert days[day(am, 2)]["closed"] is False and days[day(am, 6)]["closed"] is False
    assert "추석" not in client.get("/api/config").get_data(as_text=True)  # 이유는 사장님만 봐요
    # 손님 예약 시도는 막혀요 (첫날·마지막날 모두)
    for n in (3, 5):
        r = client.post("/api/bookings", json=booking(am, date=day(am, n)))
        assert r.status_code == 400 and "휴무" in r.get_json()["error"]
    assert client.post("/api/bookings", json=booking(am, date=day(am, 6))).status_code == 201
    # 빈 시간 목록에서도 빠져요
    alld = client.get("/api/availability-all?menu=gel_one&designer=any").get_json()["days"]
    assert day(am, 4) not in alld and day(am, 6) in alld
    assert client.get(f"/api/availability?date={day(am, 4)}&menu=gel_one&designer=any").get_json()["times"] == []


def test_single_day_off(client):
    am = client.app_module
    login(client)
    assert add_off(client, start_date=day(am, 2), end_date="").status_code == 201  # 끝나는 날을 비우면 하루
    days = {d["date"]: d["closed"] for d in client.get("/api/config").get_json()["days"]}
    assert days[day(am, 2)] and not days[day(am, 1)] and not days[day(am, 3)]


def test_today_closed_when_shop_off_today(client):
    am = client.app_module
    login(client)
    assert add_off(client, start_date=day(am, 0), end_date=day(am, 0)).status_code == 201
    assert client.get("/api/today").get_json()["closed"] is True


def test_designer_vacation_only_blocks_that_designer(client):
    am = client.app_module
    login(client)
    assert add_off(client, designer="suah", reason="휴가").status_code == 201
    d = day(am, 4)
    assert not next(x for x in client.get("/api/config").get_json()["days"] if x["date"] == d)["closed"]
    r = client.post("/api/bookings", json=booking(am, date=d, designer="suah"))
    assert r.status_code == 400
    # 선생님을 안 고르면 쉬지 않는 선생님으로 잡혀요
    r = client.post("/api/bookings", json=booking(am, date=d, designer="any"))
    assert r.status_code == 201 and r.get_json()["booking"]["designer_name"] == "실장 하린"
    assert client.post("/api/bookings", json=booking(am, date=d, designer="harin", start=16 * 60)).status_code == 201
    # 휴가 첫날 전·마지막날 다음에는 그대로 예약돼요
    other = dict(phone="010-9999-0000")  # 같은 번호로는 예약이 3건까지라서 번호를 바꿔요
    assert client.post("/api/bookings", json=booking(am, date=day(am, 2), designer="suah", **other)).status_code == 201
    assert client.post("/api/bookings", json=booking(am, date=day(am, 6), designer="suah", **other)).status_code == 201
    # 빈 시간 조회: 휴가인 선생님은 비어 있고, 아무나는 남아 있어요
    q = lambda who: client.get(f"/api/availability?date={d}&menu=gel_one&designer={who}").get_json()["times"]
    assert not any(t["available"] for t in q("suah"))
    assert any(t["available"] for t in q("any"))
    alld = client.get("/api/availability-all?menu=gel_one&designer=suah").get_json()["days"]
    assert not any(t["available"] for t in alld[d]) and any(t["available"] for t in alld[day(am, 6)])


def test_both_designers_off_blocks_any(client):
    am = client.app_module
    login(client)
    add_off(client, designer="suah")
    add_off(client, designer="harin")
    r = client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="any"))
    assert r.status_code == 400


def test_warns_about_existing_bookings_then_keeps_them(client):
    am = client.app_module
    client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="suah"))
    client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="harin", start=16 * 60, name="두번째"))
    login(client)
    r = add_off(client)
    assert r.status_code == 409
    body = r.get_json()
    assert body["needs_confirm"] and len(body["conflicts"]) == 2
    assert body["conflicts"][0]["date"] == day(am, 4)
    # 경고만 하고 아직 등록은 안 됐어요
    assert client.get("/api/owner/days-off").get_json()["days_off"] == []
    # 확인하면 등록하고, 이미 있던 예약은 그대로 남아요
    r = add_off(client, confirm=True)
    assert r.status_code == 201 and len(r.get_json()["conflicts"]) == 2
    listed = client.get("/api/owner/days-off").get_json()["days_off"]
    assert len(listed) == 1 and listed[0]["booking_count"] == 2
    rows = client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"]
    assert len(rows) == 2 and all(b["status"] == "booked" for b in rows)


def test_designer_warning_counts_only_that_designer(client):
    am = client.app_module
    client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="suah"))
    client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="harin", start=16 * 60))
    login(client)
    r = add_off(client, designer="suah")
    assert r.status_code == 409 and len(r.get_json()["conflicts"]) == 1
    # 취소된 예약은 경고에 안 나와요
    bid = client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"][0]["id"]
    client.post(f"/api/owner/bookings/{bid}/cancel")
    assert add_off(client, designer="suah").status_code == 201


def test_delete_reopens_the_days(client):
    am = client.app_module
    login(client)
    off_id = add_off(client).get_json()["id"]
    assert client.post("/api/bookings", json=booking(am, date=day(am, 4))).status_code == 400
    assert client.delete(f"/api/owner/days-off/{off_id}").status_code == 200
    assert client.delete(f"/api/owner/days-off/{off_id}").status_code == 404
    assert client.post("/api/bookings", json=booking(am, date=day(am, 4))).status_code == 201


def test_bad_input_is_rejected(client):
    am = client.app_module
    login(client)
    assert add_off(client, start_date="").status_code == 400
    assert add_off(client, start_date="내일").status_code == 400
    assert add_off(client, start_date=day(am, 5), end_date=day(am, 3)).status_code == 400   # 거꾸로
    assert add_off(client, start_date=day(am, -2), end_date=day(am, 1)).status_code == 400  # 지난 날짜
    assert add_off(client, start_date=day(am, 1), end_date=day(am, 400)).status_code == 400  # 너무 긴 기간
    assert add_off(client, designer="없는사람").status_code == 400
    assert client.get("/api/owner/days-off").get_json()["days_off"] == []
    assert len(add_off(client, reason="가" * 100).get_json()["days_off"][0]["reason"]) == 30


def test_customer_change_and_owner_move_cannot_land_on_off_day(client):
    am = client.app_module
    r = client.post("/api/bookings", json=booking(am, date=day(am, 2), designer="suah"))
    url = r.get_json()["booking"]["my_url"]  # /my/<token>
    token = url.rsplit("/", 1)[1]
    login(client)
    add_off(client, start_date=day(am, 4), end_date=day(am, 4), designer="suah", reason="휴가", confirm=True)
    add_off(client, start_date=day(am, 5), end_date=day(am, 5), confirm=True)
    # 손님이 선생님 휴가일로 옮기려 하면: 같은 시간에 빈 하린 선생님으로 배정되거나, 가게 휴무일이면 거절
    r = client.post(f"/api/my/{token}/change", json={"menu": "gel_one", "date": day(am, 5), "start": 15 * 60})
    assert r.status_code == 400 and "휴무" in r.get_json()["error"]
    r = client.post(f"/api/my/{token}/change", json={"menu": "gel_one", "date": day(am, 4), "start": 15 * 60})
    assert r.status_code == 200
    rows = client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"]
    assert rows[0]["designer"] == "harin"  # 쉬는 수아가 아니라 하린으로
    bid = rows[0]["id"]
    r = client.post(f"/api/owner/bookings/{bid}/move", json={"date": day(am, 5), "start": 15 * 60})
    assert r.status_code == 400


def test_owner_month_shows_off_days(client):
    am = client.app_module
    login(client)
    add_off(client, start_date=day(am, 1), end_date=day(am, 2), reason="휴가철")
    add_off(client, start_date=day(am, 1), end_date=day(am, 1), designer="harin")
    month = day(am, 1)[:7]
    data = client.get(f"/api/owner/month?month={month}").get_json()
    # 달이 바뀌는 경우에는 다음 달에도 남은 날이 들어 있어요
    if day(am, 2)[:7] == month:
        assert data["closed_dates"][day(am, 2)] == "휴가철"
    assert data["closed_dates"][day(am, 1)] == "휴가철"
    assert data["designer_off"][day(am, 1)] == ["실장 하린"]


def test_old_days_off_are_purged(client):
    am = client.app_module
    am.database.init_db()
    db = am.database.connect()
    db.execute("INSERT INTO days_off (designer, start_date, end_date, reason, created_at) VALUES ('', ?, ?, '', 'x')",
               (day(am, -9), day(am, -8)))
    am.purge_old_data(db)
    assert db.fetchall("SELECT id FROM days_off") == []
    db.close()


def sms_kinds(am, bid):
    db = am.database.connect()
    try:
        return [r["kind"] for r in db.fetchall("SELECT kind FROM messages WHERE booking_id = ?", (bid,))]
    finally:
        db.close()


def _two_bookings(client, am):
    client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="suah"))
    client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="harin", start=16 * 60, name="두번째"))
    login(client)
    return client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"]


def test_cancel_ids_cancels_only_after_confirm_and_logs_sms(client):
    am = client.app_module
    rows = _two_bookings(client, am)
    ids = [b["id"] for b in rows]
    # 확인 전에는 아무것도 취소되지 않아요 (cancel_ids만 보내도 confirm 없이는 409)
    r = add_off(client, cancel_ids=ids)
    assert r.status_code == 409
    assert all(b["status"] == "booked" for b in client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"])
    assert client.get("/api/owner/days-off").get_json()["days_off"] == []
    # 확인 + 취소 선택
    r = add_off(client, confirm=True, cancel_ids=ids)
    assert r.status_code == 201 and r.get_json()["canceled"] == 2 and r.get_json()["conflicts"] == []
    after = client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"]
    assert all(b["status"] == "canceled" for b in after)
    assert all("cancel" in sms_kinds(am, i) for i in ids)       # 문자는 연습 모드 기록만
    assert client.get("/api/owner/days-off").get_json()["days_off"][0]["booking_count"] == 0


def test_confirm_without_cancel_ids_keeps_bookings(client):
    am = client.app_module
    rows = _two_bookings(client, am)
    r = add_off(client, confirm=True)
    assert r.status_code == 201 and r.get_json()["canceled"] == 0
    assert all(b["status"] == "booked" for b in client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"])
    assert all("cancel" not in sms_kinds(am, b["id"]) for b in rows)


def test_cancel_ids_only_cancels_listed_bookings(client):
    am = client.app_module
    rows = _two_bookings(client, am)
    r = add_off(client, confirm=True, cancel_ids=[rows[0]["id"]])
    assert r.status_code == 201 and r.get_json()["canceled"] == 1 and len(r.get_json()["conflicts"]) == 1
    status = {b["id"]: b["status"] for b in client.get(f"/api/owner/bookings?date={day(am, 4)}").get_json()["bookings"]}
    assert status[rows[0]["id"]] == "canceled" and status[rows[1]["id"]] == "booked"


def test_cancel_ids_ignores_bookings_outside_range_or_designer(client):
    am = client.app_module
    client.post("/api/bookings", json=booking(am, date=day(am, 4), designer="harin"))
    client.post("/api/bookings", json=booking(am, date=day(am, 8), designer="suah", phone="010-9999-0000"))
    login(client)
    ids = [b["id"] for d in (4, 8) for b in client.get(f"/api/owner/bookings?date={day(am, d)}").get_json()["bookings"]]
    # 수아 휴가(3~5일)에 하린 예약·기간 밖 예약 번호를 섞어 보내도 취소되지 않아요
    r = add_off(client, designer="suah", confirm=True, cancel_ids=ids)
    assert r.status_code == 201 and r.get_json()["canceled"] == 0
    for d in (4, 8):
        assert all(b["status"] == "booked" for b in client.get(f"/api/owner/bookings?date={day(am, d)}").get_json()["bookings"])


def test_bad_cancel_ids_rejected_and_nothing_saved(client):
    am = client.app_module
    _two_bookings(client, am)
    assert add_off(client, confirm=True, cancel_ids="all").status_code == 400
    assert add_off(client, confirm=True, cancel_ids=["1"]).status_code == 400
    assert client.get("/api/owner/days-off").get_json()["days_off"] == []
