"""빈자리 알림: 손님 신청, 자리가 나면 문자 보내기, 관리자가 신청 지우기."""

from flask import Blueprint, jsonify, request

import core
import database
import sms
from booking_logic import BookingError, available_starts, busy_ranges, open_days
from config import SHOP, menu_of
from core import add_event, client_key, count_events, normalize_phone
from routes.admin_auth import owner_required


bp = Blueprint("waitlist", __name__)


# ===== 빈자리 알림 =====
WAITLIST_MAX_PER_HOUR = 5      # 같은 곳에서 1시간에 신청 5번까지
WAITLIST_MAX_PER_PHONE = 3     # 한 번호로 기다리는 신청 3개까지


def waitlist_view(w):
    m = menu_of(w["menu"])
    return {"id": w["id"], "date": w["date"], "date_label": sms.date_label(w["date"]),
            "time_label": sms.time_label(w["start"]) if w["start"] is not None else "아무 시간이나",
            "menu_name": m["name"] if m else w["menu"], "name": w["name"], "phone": w["phone"],
            "status": w["status"], "notified_at": w.get("notified_at")}


def notify_waitlist(conn, date):
    """자리가 났을 수 있을 때(취소·변경) 그날 빈자리를 기다리는 손님에게 문자를 보내요. 보낸 수를 돌려줘요."""
    if date < core.now_kst().date().isoformat():
        return 0
    waits = conn.fetchall("SELECT * FROM waitlist WHERE date = ? AND status = 'waiting' ORDER BY id", (date,))
    if not waits:
        return 0
    busy = busy_ranges(conn, date)
    now = core.now_kst()
    sent = 0
    for w in waits:
        m = menu_of(w["menu"])
        if not m or m.get("hidden"):
            continue
        times = available_starts(None, date, w["menu"], "any", busy)
        free = [t["start"] for t in times if t["available"]]
        if w["start"] is not None:
            free = [t for t in free if t == w["start"]]
        if not free:
            continue
        text = sms.waitlist_text(w, free[0] if w["start"] is not None else None)
        sms.send_sms(conn, 0, "waitlist", w["phone"], text, now)
        conn.execute("UPDATE waitlist SET status = 'notified', notified_at = ? WHERE id = ?",
                     (now.isoformat(timespec="seconds"), w["id"]))
        sent += 1
    return sent


@bp.post("/api/waitlist")
def api_waitlist():
    """원하는 날(·시간)이 꽉 찼을 때 빈자리 알림 신청."""
    data = request.get_json(silent=True) or {}
    if str(data.get("website") or "").strip():
        return jsonify(error="신청하지 못했어요. 새로고침 후 다시 시도해 주세요."), 400
    menu = menu_of(data.get("menu"))
    if not menu or menu.get("hidden"):
        return jsonify(error="시술을 골라 주세요."), 400
    date = str(data.get("date") or "")
    day = next((d for d in open_days() if d["date"] == date), None)
    if not day or day["closed"]:
        return jsonify(error="신청할 수 없는 날짜예요."), 400
    start = data.get("start")
    if start in (None, "", "any"):
        start = None
    else:
        try:
            start = int(start)
        except (TypeError, ValueError):
            return jsonify(error="시간을 다시 골라 주세요."), 400
        if start < SHOP["open"] or start % SHOP["step"] or start + menu["min"] > SHOP["close"]:
            return jsonify(error="시간을 다시 골라 주세요."), 400
    name = str(data.get("name") or "").strip()[:20]
    if not name:
        return jsonify(error="이름을 적어 주세요."), 400
    try:
        phone = normalize_phone(data.get("phone"))
    except BookingError as e:
        return jsonify(error=str(e)), 400
    if not data.get("agree"):
        return jsonify(error="개인정보 수집과 문자 수신에 동의해 주세요."), 400
    conn = database.connect()
    try:
        who = client_key()
        if count_events(conn, "waitlist", who, 3600) >= WAITLIST_MAX_PER_HOUR:
            return jsonify(error="잠시 후 다시 신청해 주세요."), 429
        same = conn.fetchone(
            "SELECT id FROM waitlist WHERE phone = ? AND date = ? AND menu = ? AND status = 'waiting' AND "
            + ("start IS NULL" if start is None else "start = ?"),
            (phone, date, menu["id"]) + (() if start is None else (start,)))
        if same:
            return jsonify(ok=True, already=True)
        n = conn.fetchone("SELECT COUNT(*) AS n FROM waitlist WHERE phone = ? AND status = 'waiting' AND date >= ?",
                          (phone, core.now_kst().date().isoformat()))
        if n and int(n["n"]) >= WAITLIST_MAX_PER_PHONE:
            return jsonify(error=f"빈자리 알림은 한 번호로 {WAITLIST_MAX_PER_PHONE}개까지 신청할 수 있어요."), 400
        # 지금 바로 예약할 수 있는 자리면 신청할 필요가 없어요
        free = [t["start"] for t in available_starts(conn, date, menu["id"], "any") if t["available"]]
        if (start in free) if start is not None else free:
            return jsonify(error="지금 바로 예약할 수 있는 시간이에요. 위에서 시간을 골라 예약해 주세요."), 400
        add_event(conn, "waitlist", who)
        conn.insert("INSERT INTO waitlist (date, menu, start, name, phone, status, created_at) VALUES (?, ?, ?, ?, ?, 'waiting', ?)",
                    (date, menu["id"], start, name, phone, core.now_kst().isoformat(timespec="seconds")))
        return jsonify(ok=True), 201
    finally:
        conn.close()


@bp.delete("/api/owner/waitlist/<int:wait_id>")
@owner_required
def api_owner_waitlist_delete(wait_id):
    conn = database.connect()
    try:
        conn.execute("DELETE FROM waitlist WHERE id = ?", (wait_id,))
        return jsonify(ok=True)
    finally:
        conn.close()
