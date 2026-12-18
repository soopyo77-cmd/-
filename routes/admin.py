"""관리자 예약 장부: 날짜별 예약, 달력·주간 매출, 새 예약 알림, 전화 예약, 취소·옮기기·노쇼."""

import re
from datetime import date as date_cls, datetime, timedelta

from flask import Blueprint, jsonify, request

import ai_fill
import call_parse
import core
import database
import sms
from booking_logic import (BookingError, available_starts, booking_summary, create_booking, free_designer,
                           load_days_off, off_busy, open_days, validate_slot)
from config import SHOP, designer_of, menu_of
from core import count_events, add_event, purge_if_due
from routes.admin_auth import owner_required
from routes.reviews import REVIEW_DAYS
from routes.waitlist import notify_waitlist, waitlist_view


bp = Blueprint("admin", __name__)


# ===== 관리자용 API =====
def row_to_dict(conn, r):
    b = dict(r)
    b.update(booking_summary(b))
    b["messages"] = conn.fetchall(
        "SELECT id, kind, phone, text, status, sent_at, error FROM messages WHERE booking_id = ? ORDER BY id", (r["id"],))
    b["sms_failed"] = sum(1 for m in b["messages"] if m["status"] == "failed")
    today = core.now_kst().date()
    b["reviewed"] = bool(conn.fetchone("SELECT id FROM reviews WHERE booking_id = ?", (r["id"],)))
    b["review_qr"] = (b["status"] == "booked" and not b["reviewed"]
                      and (today - timedelta(days=REVIEW_DAYS)).isoformat() <= b["date"] <= today.isoformat())
    b.pop("token", None)  # 확인 링크 값은 QR 그림으로만 보여줘요
    b["noshow_count"] = noshow_count(conn, r["phone"], r["id"])
    b["started"] = booking_started(b)
    return b


def noshow_count(conn, phone, exclude_id=0):
    """이 번호로 노쇼(안 온) 표시된 예약 수 (보관 기간 3개월 안)."""
    n = conn.fetchone("SELECT COUNT(*) AS n FROM bookings WHERE phone = ? AND status = 'noshow' AND id <> ?",
                      (phone, exclude_id))
    return int(n["n"]) if n else 0


def booking_started(b):
    """시술 시작 시간이 지났는지 (노쇼 표시는 이때부터 할 수 있어요)."""
    now = core.now_kst()
    return (b["date"], b["start"]) <= (now.date().isoformat(), now.hour * 60 + now.minute)


@bp.get("/api/owner/bookings")
@owner_required
def api_owner_bookings():
    date = request.args.get("date") or core.now_kst().date().isoformat()
    conn = database.connect()
    try:
        purge_if_due(conn)
        rows = conn.fetchall("SELECT * FROM bookings WHERE date = ? ORDER BY start", (date,))
        counts = {r["date"]: int(r["n"]) for r in conn.fetchall(
            "SELECT date, COUNT(*) AS n FROM bookings WHERE status = 'booked' AND date >= ? GROUP BY date",
            (core.now_kst().date().isoformat(),))}
        waits = conn.fetchall("SELECT * FROM waitlist WHERE date = ? AND status <> 'canceled' ORDER BY id", (date,))
        return jsonify(date=date, bookings=[row_to_dict(conn, r) for r in rows], counts=counts,
                       waitlist=[waitlist_view(w) for w in waits])
    finally:
        conn.close()


@bp.get("/api/owner/month")
@owner_required
def api_owner_month():
    """달력용: 그 달의 날짜별 예약 수 (취소된 예약은 빼요)."""
    month = str(request.args.get("month") or core.now_kst().strftime("%Y-%m"))
    if not re.match(r"^\d{4}-\d{2}$", month):
        return jsonify(error="달 형식이 잘못됐어요."), 400
    conn = database.connect()
    try:
        rows = conn.fetchall(
            "SELECT date, COUNT(*) AS n FROM bookings WHERE status = 'booked' AND date >= ? AND date <= ? GROUP BY date",
            (month + "-01", month + "-31"))
        days_off = load_days_off(conn)
    finally:
        conn.close()
    # 등록한 쉬는 날: 가게 전체는 날짜별 이유, 선생님 휴가는 날짜별 선생님 이름
    closed_dates, designer_off = {}, {}
    for o in days_off:
        d = designer_of(o["designer"]) if o["designer"] else None
        day = max(o["start_date"], month + "-01")
        while day <= min(o["end_date"], month + "-31"):
            if d:
                designer_off.setdefault(day, []).append(d["name"])
            else:
                closed_dates[day] = o["reason"]
            day = (date_cls.fromisoformat(day) + timedelta(days=1)).isoformat()
    return jsonify(month=month, today=core.now_kst().date().isoformat(),
                   closed_weekday=SHOP["closed_weekday"], counts={r["date"]: int(r["n"]) for r in rows},
                   closed_dates=closed_dates, designer_off=designer_off)


def _week_sales(conn, monday):
    """월요일부터 7일 동안 날짜별 예상 매출과 예약 수 (취소·노쇼는 빼요)."""
    days = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    rows = conn.fetchall("SELECT date, menu FROM bookings WHERE status = 'booked' AND date >= ? AND date <= ?",
                         (days[0], days[-1]))
    sales = {d: 0 for d in days}
    count = {d: 0 for d in days}
    for r in rows:
        m = menu_of(r["menu"])
        sales[r["date"]] += int(m["price"]) if m else 0
        count[r["date"]] += 1
    return [{"date": d, "sales": sales[d], "count": count[d]} for d in days]


@bp.get("/api/owner/week")
@owner_required
def api_owner_week():
    """주간 매출 그래프용: 고른 날짜가 들어 있는 주(월~일)와 지난주 합계."""
    raw = str(request.args.get("date") or core.now_kst().date().isoformat())
    try:
        day = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return jsonify(error="날짜 형식이 잘못됐어요."), 400
    monday = day - timedelta(days=day.weekday())
    conn = database.connect()
    try:
        week = _week_sales(conn, monday)
        prev = _week_sales(conn, monday - timedelta(days=7))
    finally:
        conn.close()
    return jsonify(start=monday.isoformat(), today=core.now_kst().date().isoformat(), days=week,
                   total=sum(d["sales"] for d in week), count=sum(d["count"] for d in week),
                   prev_total=sum(d["sales"] for d in prev))


@bp.get("/api/owner/new")
@owner_required
def api_owner_new():
    """관리자 화면이 30초마다 물어봐요: '마지막으로 본 예약 다음에 새로 들어온 예약 있어요?'
    after 없이 부르면 지금 가장 최근 예약 번호만 알려줘요."""
    conn = database.connect()
    try:
        latest = conn.fetchone("SELECT MAX(id) AS m FROM bookings")
        latest_id = int(latest["m"] or 0) if latest else 0
        # 손님이 직접 바꾸거나 취소한 것도 같이 알려줘요 (after_change: 마지막으로 본 기록 번호)
        lc = conn.fetchone("SELECT MAX(id) AS m FROM booking_changes")
        latest_change = int(lc["m"] or 0) if lc else 0
        try:
            after = int(request.args.get("after", ""))
        except ValueError:
            return jsonify(latest_id=latest_id, bookings=[], latest_change_id=latest_change, changes=[])
        changes = []
        try:
            after_change = int(request.args.get("after_change", ""))
        except ValueError:
            after_change = None
        if after_change is not None:
            for c in conn.fetchall(
                    'SELECT c.id AS change_id, c.kind, c.detail, b.id AS booking_id, b.date, b.start, b."end", b.menu, b.designer, '
                    "b.name, b.phone FROM booking_changes c JOIN bookings b ON b.id = c.booking_id "
                    "WHERE c.id > ? ORDER BY c.id LIMIT 20", (after_change,)):
                info = booking_summary(c)
                changes.append({"id": c["change_id"], "kind": c["kind"], "detail": c["detail"], "booking_id": c["booking_id"],
                                "date": c["date"], "date_label": info["date_label"], "time_label": info["time_label"],
                                "name": c["name"], "menu_name": info["menu_name"]})
        rows = conn.fetchall("SELECT * FROM bookings WHERE id > ? ORDER BY id LIMIT 20", (after,))
        out = []
        for r in rows:
            info = booking_summary(r)
            out.append({"id": r["id"], "date": r["date"], "date_label": info["date_label"],
                        "time_label": info["time_label"], "name": r["name"], "menu_name": info["menu_name"],
                        "designer_name": info["designer_name"], "source": r["source"], "status": r["status"],
                        "noshow_count": noshow_count(conn, r["phone"], r["id"])})
        return jsonify(latest_id=latest_id, bookings=out, latest_change_id=latest_change, changes=changes)
    finally:
        conn.close()


@bp.post("/api/owner/bookings")
@owner_required
def api_owner_create():
    try:
        b, text = create_booking(request.get_json(silent=True) or {}, "phone")
    except BookingError as e:
        return jsonify(error=str(e)), e.status
    return jsonify(booking=booking_summary(b), sms=text), 201


AI_MAX_PER_HOUR = 60   # AI 자동 채우기: 1시간에 60번까지 (요금이 너무 나오지 않게)
AI_MAX_PER_DAY = 300


@bp.post("/api/owner/parse")
@owner_required
def api_owner_parse():
    """통화 내용(글자)을 읽고 예약 칸에 넣을 값을 돌려줘요. 저장은 하지 않아요.
    AI 키가 있으면 AI가, 없으면 기본 채우기(call_parse)가 읽어요."""
    text = str((request.get_json(silent=True) or {}).get("text") or "")
    today = core.now_kst().date().isoformat()
    if not ai_fill.enabled():
        if not text.strip():
            return jsonify(error="통화 내용을 먼저 붙여넣거나 말해 주세요."), 400
        if len(text) > ai_fill.MAX_TEXT:
            return jsonify(error=f"통화 내용이 너무 길어요. {ai_fill.MAX_TEXT}자 안으로 줄여 주세요."), 400
        return jsonify({**call_parse.parse(text, today, open_days()), "by": "basic"})
    conn = database.connect()
    try:
        if (count_events(conn, "ai_parse", None, 3600) >= AI_MAX_PER_HOUR
                or count_events(conn, "ai_parse", None, 24 * 3600) >= AI_MAX_PER_DAY):
            return jsonify(error="AI 자동 채우기를 너무 많이 썼어요. 잠시 뒤 다시 해 주세요."), 429
        if text.strip():
            add_event(conn, "ai_parse", "owner")
    finally:
        conn.close()
    try:
        result = ai_fill.parse_call(text, sms.date_label(today) + f" ({today})", open_days())
    except ai_fill.AiError as e:
        return jsonify(error=str(e)), e.status
    return jsonify(result)


def load_booking(conn, booking_id):
    return conn.fetchone("SELECT * FROM bookings WHERE id = ?", (booking_id,))


@bp.post("/api/owner/bookings/<int:booking_id>/cancel")
@owner_required
def api_cancel(booking_id):
    conn = database.connect()
    try:
        conn.begin_locked()
        b = load_booking(conn, booking_id)
        if not b or b["status"] != "booked":
            conn.rollback()
            return jsonify(error="취소할 수 있는 예약이 아니에요."), 400
        conn.execute("UPDATE bookings SET status = 'canceled' WHERE id = ?", (booking_id,))
        text = sms.cancel_text(b)
        sms.send_sms(conn, booking_id, "cancel", b["phone"], text, core.now_kst())
        notified = notify_waitlist(conn, b["date"])
        conn.commit()
        return jsonify(ok=True, sms=text, waitlist_notified=notified)
    finally:
        conn.close()


@bp.post("/api/owner/bookings/<int:booking_id>/remind")
@owner_required
def api_remind(booking_id):
    conn = database.connect()
    try:
        b = load_booking(conn, booking_id)
        if not b or b["status"] != "booked":
            return jsonify(error="알림을 보낼 수 있는 예약이 아니에요."), 400
        text = sms.remind_text(b)
        sms.send_sms(conn, booking_id, "remind", b["phone"], text, core.now_kst())
        return jsonify(ok=True, sms=text)
    finally:
        conn.close()


def _failed_message(conn, message_id):
    return conn.fetchone("SELECT * FROM messages WHERE id = ?", (message_id,))


@bp.post("/api/owner/messages/<int:message_id>/handled")
@owner_required
def api_message_handled(message_id):
    """'문자 안 나감'을 사장님이 직접 연락해서 처리했다고 표시해요."""
    conn = database.connect()
    try:
        done = conn.execute("UPDATE messages SET status = 'handled' WHERE id = ? AND status = 'failed'", (message_id,)).rowcount
        if not done:
            return jsonify(error="이미 처리됐거나 실패한 문자가 아니에요."), 409
        return jsonify(ok=True)
    finally:
        conn.close()


@bp.post("/api/owner/messages/<int:message_id>/resend")
@owner_required
def api_message_resend(message_id):
    """안 나간 문자를 한 번 다시 보내요. 먼저 '다시 보냄'으로 바꿔 둬서 두 번 눌러도 한 번만 나가요."""
    conn = database.connect()
    try:
        m = _failed_message(conn, message_id)
        claimed = conn.execute("UPDATE messages SET status = 'resent' WHERE id = ? AND status = 'failed'", (message_id,)).rowcount
        if not m or not claimed:
            return jsonify(error="이미 처리됐거나 실패한 문자가 아니에요."), 409
        status = sms.send_sms(conn, m["booking_id"], m["kind"], m["phone"], m["text"], core.now_kst())
        return jsonify(ok=True, status=status)
    finally:
        conn.close()


@bp.delete("/api/owner/bookings/<int:booking_id>")
@owner_required
def api_delete(booking_id):
    conn = database.connect()
    try:
        b = load_booking(conn, booking_id)
        if not b or b["status"] != "canceled":
            return jsonify(error="취소된 예약만 기록을 지울 수 있어요."), 400
        conn.execute("DELETE FROM messages WHERE booking_id = ?", (booking_id,))
        conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
        return jsonify(ok=True)
    finally:
        conn.close()


# ===== 관리자: 예약 시간 옮기기 =====
def slots_excluding(conn, menu_id, booking_id):
    """이 예약을 빼고 본 14일치 빈 시간 (예약을 옮길 때)."""
    days = [d for d in open_days() if not d["closed"]]
    if not days:
        return {}
    rows = conn.fetchall(
        'SELECT date, designer, start, "end" FROM bookings WHERE date >= ? AND date <= ? AND status = \'booked\' AND id <> ?',
        (days[0]["date"], days[-1]["date"], booking_id))
    days_off = load_days_off(conn)
    busy_by_date = {}
    for r in rows:
        busy_by_date.setdefault(r["date"], []).append((r["designer"], r["start"], r["end"]))
    for d in days:
        busy_by_date.setdefault(d["date"], []).extend(off_busy(days_off, d["date"]))
    return {d["date"]: available_starts(None, d["date"], menu_id, "any", busy_by_date.get(d["date"], [])) for d in days}


@bp.get("/api/owner/bookings/<int:booking_id>/slots")
@owner_required
def api_owner_slots(booking_id):
    conn = database.connect()
    try:
        b = load_booking(conn, booking_id)
        if not b or b["status"] != "booked":
            return jsonify(error="옮길 수 있는 예약이 아니에요."), 400
        menu_id = request.args.get("menu") or b["menu"]
        m = menu_of(menu_id)
        if not m or (m.get("hidden") and menu_id != b["menu"]):
            return jsonify(days={})
        return jsonify(days=slots_excluding(conn, menu_id, booking_id))
    finally:
        conn.close()


@bp.post("/api/owner/bookings/<int:booking_id>/move")
@owner_required
def api_owner_move(booking_id):
    """손님이 전화로 '시간 바꿔 주세요' 할 때: 취소하고 새로 넣지 않고 그대로 옮겨요 (예약번호·링크 그대로)."""
    data = request.get_json(silent=True) or {}
    conn = database.connect()
    try:
        conn.begin_locked()
        b = load_booking(conn, booking_id)
        if not b or b["status"] != "booked":
            raise BookingError("옮길 수 있는 예약이 아니에요.")
        menu, date, start = validate_slot({"menu": data.get("menu") or b["menu"], **{k: data.get(k) for k in ("date", "start")}},
                                          keep_menu=b["menu"])
        end = start + menu["min"]
        if (date, start, menu["id"]) == (b["date"], b["start"], b["menu"]):
            raise BookingError("지금 예약과 같아요. 바꿀 날짜·시간을 골라 주세요.")
        others = conn.fetchall(
            'SELECT designer, start, "end" FROM bookings WHERE date = ? AND status = \'booked\' AND id <> ?', (date, b["id"]))
        busy = [(r["designer"], r["start"], r["end"]) for r in others] + off_busy(load_days_off(conn), date)
        designer = free_designer(busy, b["designer"], start, end) or free_designer(busy, "any", start, end)
        if not designer:
            raise BookingError("그 시간에는 빈 선생님이 없어요. 다른 시간을 골라 주세요.")
        old = dict(b)
        conn.execute('UPDATE bookings SET date = ?, start = ?, "end" = ?, designer = ?, menu = ? WHERE id = ?',
                     (date, start, end, designer, menu["id"], b["id"]))
        b.update(date=date, start=start, end=end, designer=designer, menu=menu["id"])
        now = core.now_kst()
        text = sms.change_text(b, old)
        sms.send_sms(conn, b["id"], "change", b["phone"], text, now)
        notified = notify_waitlist(conn, old["date"])
        conn.commit()
        return jsonify(ok=True, sms=text, booking=booking_summary(b), date=date, waitlist_notified=notified)
    except BookingError as e:
        conn.rollback()
        return jsonify(error=str(e)), e.status
    finally:
        conn.close()


# ===== 관리자: 노쇼 표시 =====
@bp.post("/api/owner/bookings/<int:booking_id>/noshow")
@owner_required
def api_owner_noshow(booking_id):
    """on=true: 안 온 손님으로 표시 / on=false: 표시 취소 (다시 '예약')."""
    on = bool((request.get_json(silent=True) or {}).get("on", True))
    conn = database.connect()
    try:
        b = load_booking(conn, booking_id)
        if not b:
            return jsonify(error="예약을 찾을 수 없어요."), 404
        if on:
            if b["status"] != "booked":
                return jsonify(error="노쇼로 표시할 수 있는 예약이 아니에요."), 400
            if not booking_started(b):
                return jsonify(error="예약 시간이 지난 뒤에 노쇼로 표시할 수 있어요."), 400
            conn.execute("UPDATE bookings SET status = 'noshow' WHERE id = ?", (booking_id,))
        else:
            if b["status"] != "noshow":
                return jsonify(error="노쇼 표시가 된 예약이 아니에요."), 400
            conn.execute("UPDATE bookings SET status = 'booked' WHERE id = ?", (booking_id,))
        return jsonify(ok=True, noshow_count=noshow_count(conn, b["phone"]))
    finally:
        conn.close()
