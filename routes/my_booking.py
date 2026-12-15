"""손님: 내 예약 확인, 직접 변경·취소."""

import re
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request, send_from_directory

import ai_review
import core
import database
import sms
from booking_logic import BookingError, booking_summary, free_designer, load_days_off, off_busy, validate_slot
from config import SHOP
from core import (KST, STATIC_DIR, TooManyRequests, add_event, client_key, count_events, lookup_guard, mask_name)
from routes.reviews import public_review, review_problem, with_photos
from routes.waitlist import notify_waitlist


bp = Blueprint("my_booking", __name__)


def booking_finished(b):
    """예약된 시술 시간이 다 지났는지 (= 방문 완료)."""
    now = core.now_kst()
    return b["status"] == "booked" and (b["date"], b["end"]) < (now.date().isoformat(), now.hour * 60 + now.minute)


def public_booking(b, conn=None):
    """손님에게 보여줄 예약 정보 (이름·번호는 일부 가리고, 요청사항은 보여주지 않아요)."""
    info = booking_summary(b)
    status = "done" if booking_finished(b) else b["status"]
    out = {
        "code": b.get("code"), "date": b["date"], "date_label": info["date_label"], "time_label": info["time_label"],
        "menu_name": info["menu_name"], "price": info["price"], "designer_name": info["designer_name"],
        "name": mask_name(b["name"]), "phone": sms.mask_phone(b["phone"]), "status": status,
    }
    if conn is not None:
        r = conn.fetchone("SELECT * FROM reviews WHERE booking_id = ?", (b["id"],))
        problem = review_problem(b)
        out["review"] = with_photos(conn, [public_review(r)])[0] if r else None
        out["can_review"] = not problem and not r
        if out["can_review"]:
            out["review_points"] = ai_review.points_for(b["menu"])
        out["review_note"] = problem if not r else ""
        change_problem = self_change_problem(b, conn)
        out["can_change"] = not change_problem
        out["change_note"] = change_problem
        out["menu"] = b["menu"]
    return out


@bp.get("/my")
@bp.get("/my/<token>")
def my_page(token=None):
    return send_from_directory(STATIC_DIR, "my.html")


@bp.get("/api/my/<token>")
def api_my_by_token(token):
    """확인 링크로 들어왔을 때 (문자에 있는 링크)."""
    conn = database.connect()
    try:
        who, blocked = lookup_guard(conn)
        if blocked:
            return blocked
        b = conn.fetchone("SELECT * FROM bookings WHERE token = ?", (str(token)[:64],)) if token else None
        if not b:
            add_event(conn, "lookup_fail", who)
            return jsonify(error="예약을 찾을 수 없어요. 기간이 지나 정보가 지워졌거나 링크가 잘못됐을 수 있어요."), 404
        return jsonify(bookings=[public_booking(b, conn)])
    finally:
        conn.close()


@bp.post("/api/my/lookup")
def api_my_lookup():
    """예약번호 8자리로 찾기. (틀리게 여러 번 넣으면 잠시 막아서 마구 넣어보기를 막아요)"""
    data = request.get_json(silent=True) or {}
    code = re.sub(r"[^A-Za-z0-9]", "", str(data.get("code") or "")).upper()[:12]
    if len(code) != 8:
        return jsonify(error="예약번호 8자리를 확인해 주세요. 예약 확인 문자에 있어요."), 400
    conn = database.connect()
    try:
        who, blocked = lookup_guard(conn)
        if blocked:
            return blocked
        b = conn.fetchone("SELECT * FROM bookings WHERE code = ?", (code,))
        if not b:
            add_event(conn, "lookup_fail", who)
            return jsonify(error="이 예약번호로 된 예약이 없어요. 다시 확인해 주세요."), 404
        return jsonify(bookings=[public_booking(b, conn)], my_url=f"/my/{b['token']}" if b.get("token") else None)
    finally:
        conn.close()


# ===== 손님: 직접 예약 변경·취소 ('내 예약 확인' 화면, 확인 링크 token으로) =====
SELF_CHANGE_MAX_PER_HOUR = 10


def booking_start_dt(b):
    d = datetime.fromisoformat(b["date"])
    return d.replace(hour=b["start"] // 60, minute=b["start"] % 60, tzinfo=KST)


def self_change_problem(b, conn=None):
    """손님이 직접 바꾸거나 취소할 수 없는 이유 (되면 빈 글자)."""
    if b["status"] == "noshow":
        return "이미 지난 예약이에요."
    if b["status"] != "booked":
        return "취소된 예약이에요."
    hours = SHOP.get("self_change_hours", 3)
    left = booking_start_dt(b) - core.now_kst()
    if left.total_seconds() <= 0:
        return "이미 지난 예약이에요."
    if left < timedelta(hours=hours):
        return f"예약 {hours}시간 전부터는 변경·취소를 가게로 연락 주세요."
    if conn is not None:
        n = conn.fetchone("SELECT COUNT(*) AS n FROM booking_changes WHERE booking_id = ? AND kind = 'change'", (b["id"],))
        if n and int(n["n"]) >= SHOP.get("self_change_max", 3):
            return f"예약 변경은 {SHOP.get('self_change_max', 3)}번까지 할 수 있어요. 더 바꾸려면 가게로 연락 주세요."
    return ""


def self_change_start(conn, token):
    """잠금 → 손님 예약 찾기 → 바꿀 수 있는지 확인. 문제가 있으면 BookingError."""
    who = client_key()
    if count_events(conn, "self_change", who, 3600) >= SELF_CHANGE_MAX_PER_HOUR:
        raise TooManyRequests("잠시 후 다시 시도하거나 가게로 연락 주세요.")
    add_event(conn, "self_change", who)
    conn.begin_locked()
    b = conn.fetchone("SELECT * FROM bookings WHERE token = ?", (str(token)[:64],)) if len(str(token)) >= 10 else None
    if not b:
        err = BookingError("예약을 찾을 수 없어요.")
        err.status = 404
        raise err
    problem = self_change_problem(b, conn)
    if problem:
        raise BookingError(problem)
    return b


@bp.post("/api/my/<token>/cancel")
def api_my_cancel(token):
    conn = database.connect()
    try:
        b = self_change_start(conn, token)
        conn.execute("UPDATE bookings SET status = 'canceled' WHERE id = ?", (b["id"],))
        now = core.now_kst()
        conn.execute("INSERT INTO booking_changes (booking_id, kind, detail, at) VALUES (?, 'cancel', '', ?)",
                     (b["id"], now.isoformat(timespec="seconds")))
        text = sms.cancel_text(b)
        sms.send_sms(conn, b["id"], "cancel", b["phone"], text, now)
        notify_waitlist(conn, b["date"])
        conn.commit()
        b["status"] = "canceled"
        return jsonify(ok=True, sms=text, bookings=[public_booking(b, conn)])
    except BookingError as e:
        conn.rollback()
        return jsonify(error=str(e)), e.status
    finally:
        conn.close()


@bp.post("/api/my/<token>/change")
def api_my_change(token):
    """손님이 직접 날짜·시간(·시술)을 바꿔요. 예약번호와 확인 링크는 그대로예요."""
    data = request.get_json(silent=True) or {}
    conn = database.connect()
    try:
        b = self_change_start(conn, token)
        menu, date, start = validate_slot(data)
        end = start + menu["min"]
        if (date, start, menu["id"]) == (b["date"], b["start"], b["menu"]):
            raise BookingError("지금 예약과 같은 시간이에요. 다른 시간을 골라 주세요.")
        others = conn.fetchall(
            'SELECT designer, start, "end" FROM bookings WHERE date = ? AND status = \'booked\' AND id <> ?', (date, b["id"]))
        busy = [(r["designer"], r["start"], r["end"]) for r in others] + off_busy(load_days_off(conn), date)
        # 되도록 같은 선생님으로, 안 되면 빈 선생님으로
        designer = free_designer(busy, b["designer"], start, end) or free_designer(busy, "any", start, end)
        if not designer:
            raise BookingError("방금 다른 예약이 들어왔어요. 다른 시간을 골라 주세요.")
        old = dict(b)
        conn.execute('UPDATE bookings SET date = ?, start = ?, "end" = ?, designer = ?, menu = ? WHERE id = ?',
                     (date, start, end, designer, menu["id"], b["id"]))
        now = core.now_kst()
        detail = f"{sms.date_label(old['date'])} {sms.time_label(old['start'])} → {sms.date_label(date)} {sms.time_label(start)}"
        conn.execute("INSERT INTO booking_changes (booking_id, kind, detail, at) VALUES (?, 'change', ?, ?)",
                     (b["id"], detail, now.isoformat(timespec="seconds")))
        b.update(date=date, start=start, end=end, designer=designer, menu=menu["id"])
        text = sms.change_text(b, old)
        sms.send_sms(conn, b["id"], "change", b["phone"], text, now)
        notify_waitlist(conn, old["date"])
        conn.commit()
        return jsonify(ok=True, sms=text, booking=booking_summary(b), my_url=f"/my/{b['token']}")
    except BookingError as e:
        conn.rollback()
        return jsonify(error=str(e)), e.status
    finally:
        conn.close()
