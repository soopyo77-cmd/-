"""관리자: 쉬는 날·휴가 등록 (가게 전체 또는 선생님별, 하루 또는 여러 날).

등록한 날은 손님 예약 화면에서 고를 수 없어요. 이미 들어온 예약이 있으면 확인창에서 물어봐요.
사장님이 "함께 취소"를 눌렀을 때만 그 예약을 취소하고(문자는 연습 모드라 기록만), 안 누르면 예약은 그대로 둬요.
"""

import re
from datetime import date as date_cls

from flask import Blueprint, jsonify, request

import core
import database
import sms
from booking_logic import booking_summary, load_days_off
from config import DESIGNERS, designer_of
from routes.admin_auth import owner_required


bp = Blueprint("admin_daysoff", __name__)

MAX_DAYS = 120      # 한 번에 등록할 수 있는 가장 긴 기간 (일)
MAX_ENTRIES = 100   # 한꺼번에 가질 수 있는 쉬는 날 등록 수
REASON_MAX = 30


class DaysOffError(Exception):
    pass


def parse_entry(data):
    """관리자가 보낸 값을 검사해서 (designer, start_date, end_date, reason)로 돌려줘요."""
    designer = str(data.get("designer") or "").strip()
    if designer and not designer_of(designer):
        raise DaysOffError("선생님을 다시 골라 주세요.")
    start = str(data.get("start_date") or "").strip()
    end = str(data.get("end_date") or start).strip()
    try:
        s, e = date_cls.fromisoformat(start), date_cls.fromisoformat(end)
    except ValueError:
        raise DaysOffError("날짜를 골라 주세요.")
    if not (re.match(r"^\d{4}-\d{2}-\d{2}$", start) and re.match(r"^\d{4}-\d{2}-\d{2}$", end)):
        raise DaysOffError("날짜를 골라 주세요.")
    if e < s:
        raise DaysOffError("끝나는 날이 시작하는 날보다 빠를 수 없어요.")
    if s < core.now_kst().date():
        raise DaysOffError("지난 날짜는 등록할 수 없어요.")
    if (e - s).days + 1 > MAX_DAYS:
        raise DaysOffError(f"한 번에 {MAX_DAYS}일까지만 등록할 수 있어요.")
    reason = str(data.get("reason") or "").strip()[:REASON_MAX]
    return designer, start, end, reason


def conflict_rows(conn, designer, start, end):
    """그 기간에 이미 들어온 예약 (취소·노쇼는 빼요). designer가 있으면 그 선생님 예약만."""
    sql = ('SELECT id, date, start, "end", designer, menu, name, phone FROM bookings '
           "WHERE status = 'booked' AND date >= ? AND date <= ?")
    params = [start, end]
    if designer:
        sql += " AND designer = ?"
        params.append(designer)
    return conn.fetchall(sql + " ORDER BY date, start", params)


def conflicts_for(conn, designer, start, end):
    """conflict_rows를 화면에 보여줄 모양으로 바꿔요."""
    rows = conflict_rows(conn, designer, start, end)
    out = []
    for r in rows:
        info = booking_summary(r)
        out.append({"id": r["id"], "date": r["date"], "date_label": info["date_label"], "time_label": info["time_label"],
                    "name": r["name"], "menu_name": info["menu_name"], "designer_name": info["designer_name"]})
    return out


def entry_view(conn, o):
    d = designer_of(o["designer"]) if o["designer"] else None
    return {"id": o["id"], "designer": o["designer"], "designer_name": d["name"] if d else "가게 전체",
            "start_date": o["start_date"], "end_date": o["end_date"], "reason": o["reason"],
            "booking_count": len(conflicts_for(conn, o["designer"], o["start_date"], o["end_date"]))}


@bp.get("/api/owner/days-off")
@owner_required
def api_days_off_list():
    conn = database.connect()
    try:
        return jsonify(days_off=[entry_view(conn, o) for o in load_days_off(conn)], designers=DESIGNERS)
    finally:
        conn.close()


@bp.post("/api/owner/days-off")
@owner_required
def api_days_off_add():
    """쉬는 날 등록. 이미 그 기간에 예약이 있으면 먼저 409로 목록을 보여줘요.
    관리자가 확인(confirm=true)하면 등록하고, 예약은 그대로 둬요.
    확인창에서 "함께 취소"를 골랐을 때만(cancel_ids=확인창에 보여준 예약 번호들) 그 예약을 취소해요.
    취소는 번호로 보낸 예약만, 쉬는 날 등록과 한 번에(둘 다 되거나 둘 다 안 되게) 처리해요."""
    data = request.get_json(silent=True) or {}
    conn = database.connect()
    try:
        designer, start, end, reason = parse_entry(data)
        found = conflicts_for(conn, designer, start, end)
        if found and not data.get("confirm"):
            return jsonify(error=f"그 기간에 이미 예약이 {len(found)}건 있어요.", needs_confirm=True, conflicts=found), 409
        if len(load_days_off(conn)) >= MAX_ENTRIES:
            raise DaysOffError("등록한 쉬는 날이 너무 많아요. 지난 것이나 필요 없는 것을 지워 주세요.")
        want_ids = data.get("cancel_ids")
        if want_ids is not None and (not isinstance(want_ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in want_ids)):
            raise DaysOffError("취소할 예약을 다시 골라 주세요.")
        want_ids = set(want_ids or [])
        canceled = []
        conn.begin_locked()
        new_id = conn.insert(
            "INSERT INTO days_off (designer, start_date, end_date, reason, created_at) VALUES (?, ?, ?, ?, ?)",
            (designer, start, end, reason, core.now_kst().isoformat(timespec="seconds")))
        if want_ids:
            now = core.now_kst()
            for b in conflict_rows(conn, designer, start, end):    # 잠근 뒤에 다시 읽어서, 그 사이 바뀐 예약은 건드리지 않아요
                if b["id"] not in want_ids:
                    continue
                conn.execute("UPDATE bookings SET status = 'canceled' WHERE id = ? AND status = 'booked'", (b["id"],))
                sms.send_sms(conn, b["id"], "cancel", b["phone"], sms.cancel_text(b), now)   # 연습 모드: 기록만
                canceled.append(b["id"])
        conn.commit()
        left = [c for c in conflicts_for(conn, designer, start, end)]
        return jsonify(ok=True, id=new_id, conflicts=left, canceled=len(canceled),
                       days_off=[entry_view(conn, o) for o in load_days_off(conn)]), 201
    except DaysOffError as e:
        return jsonify(error=str(e)), 400
    finally:
        conn.close()


@bp.delete("/api/owner/days-off/<int:off_id>")
@owner_required
def api_days_off_delete(off_id):
    conn = database.connect()
    try:
        if not conn.fetchone("SELECT id FROM days_off WHERE id = ?", (off_id,)):
            return jsonify(error="이미 지워졌거나 없는 쉬는 날이에요."), 404
        conn.execute("DELETE FROM days_off WHERE id = ?", (off_id,))
        return jsonify(ok=True, days_off=[entry_view(conn, o) for o in load_days_off(conn)])
    finally:
        conn.close()
