"""티앤리 예약 서버 (1단계).

실행:  .venv/bin/python app.py   →  http://localhost:5000  (손님)  /  http://localhost:5000/owner  (사장님)
"""

import hmac
import os
import re
import secrets
import time
from datetime import datetime, timedelta
from functools import wraps
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request, send_from_directory, session

import database
import sms
from config import DESIGNERS, MENU, SHOP, TIMEZONE, designer_of, menu_of

KST = ZoneInfo(TIMEZONE)

app = Flask(__name__, static_folder="static", static_url_path="/static")

# ===== 비밀 설정 (실제 운영 때는 꼭 환경변수로 바꿔요) =====
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD", "practice1234")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",  # 인터넷에 올릴 때(HTTPS) 1로
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
)

PHONE_RE = re.compile(r"^01[016789]\d{7,8}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class BookingError(Exception):
    """손님에게 그대로 보여줄 수 있는 오류 문구."""


# ===== 날짜·시간 도우미 =====
def now_kst():
    return datetime.now(KST)


def open_days():
    """오늘부터 예약 가능한 날짜 목록."""
    today = now_kst().date()
    days = []
    for i in range(SHOP["booking_days"]):
        d = today + timedelta(days=i)
        days.append({
            "date": d.isoformat(),
            "label": sms.date_label(d.isoformat()),
            "weekday": sms.WEEK[d.weekday()],
            "day": d.day,
            "closed": d.weekday() == SHOP["closed_weekday"],
        })
    return days


def normalize_phone(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    if not PHONE_RE.match(digits):
        raise BookingError("휴대폰 번호를 다시 확인해 주세요. (예: 010-1234-5678)")
    return f"{digits[:3]}-{digits[3:-4]}-{digits[-4:]}"


# ===== 빈 시간 계산 =====
def busy_ranges(conn, date):
    rows = conn.execute(
        "SELECT designer, start, end FROM bookings WHERE date = ? AND status = 'booked'", (date,)
    ).fetchall()
    return [(r["designer"], r["start"], r["end"]) for r in rows]


def free_designer(busy, wanted, start, end):
    """wanted가 'any'면 비어 있는 첫 번째 선생님, 아니면 그 선생님이 비어 있을 때만."""
    candidates = [d["id"] for d in DESIGNERS] if wanted == "any" else [wanted]
    for d in candidates:
        if not any(bd == d and bs < end and start < be for bd, bs, be in busy):
            return d
    return None


def available_starts(conn, date, menu_id, designer):
    menu = menu_of(menu_id)
    now = now_kst()
    busy = busy_ranges(conn, date)
    now_min = now.hour * 60 + now.minute if date == now.date().isoformat() else -1
    out = []
    for t in range(SHOP["open"], SHOP["close"], SHOP["step"]):
        end = t + menu["min"]
        ok = end <= SHOP["close"] and t > now_min and free_designer(busy, designer, t, end) is not None
        out.append({"start": t, "label": sms.time_label(t), "available": ok})
    return out


# ===== 예약 만들기 (손님 / 전화 공통) =====
def validate(data):
    menu = menu_of(data.get("menu"))
    if not menu:
        raise BookingError("시술을 골라 주세요.")
    designer = data.get("designer") or "any"
    if designer != "any" and not designer_of(designer):
        raise BookingError("선생님을 다시 골라 주세요.")
    date = str(data.get("date") or "")
    day = next((d for d in open_days() if d["date"] == date), None) if DATE_RE.match(date) else None
    if not day:
        raise BookingError("예약할 수 없는 날짜예요. 다시 골라 주세요.")
    if day["closed"]:
        raise BookingError("휴무일이에요. 다른 날짜를 골라 주세요.")
    try:
        start = int(data.get("start"))
    except (TypeError, ValueError):
        raise BookingError("시간을 골라 주세요.")
    if start < SHOP["open"] or start % SHOP["step"] or start + menu["min"] > SHOP["close"]:
        raise BookingError("영업시간 안에 끝나지 않는 시간이에요.")
    name = str(data.get("name") or "").strip()[:20]
    if not name:
        raise BookingError("이름을 적어 주세요.")
    if not data.get("agree"):
        raise BookingError("개인정보 수집과 문자 수신에 동의해 주세요.")
    return {
        "menu": menu["id"], "designer": designer, "date": date, "start": start,
        "end": start + menu["min"], "name": name, "phone": normalize_phone(data.get("phone")),
        "memo": str(data.get("memo") or "").strip()[:200],
    }


def create_booking(data, source):
    b = validate(data)
    now = now_kst()
    if b["date"] == now.date().isoformat() and b["start"] <= now.hour * 60 + now.minute:
        raise BookingError("이미 지난 시간이에요. 다른 시간을 골라 주세요.")
    conn = database.connect()
    try:
        # BEGIN IMMEDIATE: 두 사람이 동시에 같은 시간을 눌러도 한 명만 예약되게 장부를 잠가요
        conn.execute("BEGIN IMMEDIATE")
        designer = free_designer(busy_ranges(conn, b["date"]), b["designer"], b["start"], b["end"])
        if not designer:
            conn.execute("ROLLBACK")
            raise BookingError("방금 다른 예약이 들어왔어요. 다른 시간을 골라 주세요.")
        b["designer"] = designer
        cur = conn.execute(
            "INSERT INTO bookings (date, start, end, designer, menu, name, phone, memo, source, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?)",
            (b["date"], b["start"], b["end"], designer, b["menu"], b["name"], b["phone"], b["memo"],
             source, now.isoformat(timespec="seconds")),
        )
        b["id"] = cur.lastrowid
        text = sms.confirm_text(b)
        sms.send_sms(conn, b["id"], "confirm", b["phone"], text, now)
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return b, text


def booking_summary(b):
    menu = menu_of(b["menu"])
    return {
        "date_label": sms.date_label(b["date"]),
        "time_label": f"{sms.time_label(b['start'])}–{sms.time_label(b['end'])}",
        "menu_name": menu["name"], "price": sms.won(menu["price"]),
        "designer_name": designer_of(b["designer"])["name"], "phone": b["phone"],
    }


# ===== 손님용 화면과 API =====
@app.get("/")
def customer_page():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/config")
def api_config():
    return jsonify(shop={k: SHOP[k] for k in ("name", "address", "phone")},
                   menu=MENU, designers=DESIGNERS, days=open_days())


@app.get("/api/availability")
def api_availability():
    date, menu_id = request.args.get("date", ""), request.args.get("menu", "")
    designer = request.args.get("designer", "any")
    day = next((d for d in open_days() if d["date"] == date), None)
    if not day or day["closed"] or not menu_of(menu_id) or (designer != "any" and not designer_of(designer)):
        return jsonify(times=[])
    conn = database.connect()
    try:
        return jsonify(times=available_starts(conn, date, menu_id, designer))
    finally:
        conn.close()


@app.post("/api/bookings")
def api_create_booking():
    try:
        b, text = create_booking(request.get_json(silent=True) or {}, "online")
    except BookingError as e:
        return jsonify(error=str(e)), 400
    return jsonify(booking=booking_summary(b), sms=text), 201


# ===== 사장님 로그인 =====
def owner_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("owner"):
            return jsonify(error="로그인이 필요해요."), 401
        return fn(*args, **kwargs)
    return wrapper


@app.get("/owner")
def owner_page():
    return send_from_directory(app.static_folder, "owner.html")


@app.post("/api/owner/login")
def api_login():
    password = str((request.get_json(silent=True) or {}).get("password", ""))
    if not hmac.compare_digest(password.encode(), OWNER_PASSWORD.encode()):
        time.sleep(1)  # 비밀번호를 마구 넣어보는 걸 느리게 만들어요
        return jsonify(error="비밀번호가 맞지 않아요."), 401
    session.clear()
    session["owner"] = True
    session.permanent = True
    return jsonify(ok=True)


@app.post("/api/owner/logout")
def api_logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/owner/me")
def api_me():
    return jsonify(owner=bool(session.get("owner")))


# ===== 사장님용 API =====
def row_to_dict(conn, r):
    b = dict(r)
    b.update(booking_summary(b))
    b["messages"] = [dict(m) for m in conn.execute(
        "SELECT kind, phone, text, status, sent_at FROM messages WHERE booking_id = ? ORDER BY id", (r["id"],))]
    return b


@app.get("/api/owner/bookings")
@owner_required
def api_owner_bookings():
    date = request.args.get("date") or now_kst().date().isoformat()
    conn = database.connect()
    try:
        rows = conn.execute("SELECT * FROM bookings WHERE date = ? ORDER BY start", (date,)).fetchall()
        counts = {r["date"]: r["n"] for r in conn.execute(
            "SELECT date, COUNT(*) AS n FROM bookings WHERE status = 'booked' AND date >= ? GROUP BY date",
            (now_kst().date().isoformat(),))}
        return jsonify(date=date, bookings=[row_to_dict(conn, r) for r in rows], counts=counts)
    finally:
        conn.close()


@app.post("/api/owner/bookings")
@owner_required
def api_owner_create():
    try:
        b, text = create_booking(request.get_json(silent=True) or {}, "phone")
    except BookingError as e:
        return jsonify(error=str(e)), 400
    return jsonify(booking=booking_summary(b), sms=text), 201


def load_booking(conn, booking_id):
    r = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    return dict(r) if r else None


@app.post("/api/owner/bookings/<int:booking_id>/cancel")
@owner_required
def api_cancel(booking_id):
    conn = database.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        b = load_booking(conn, booking_id)
        if not b or b["status"] != "booked":
            conn.execute("ROLLBACK")
            return jsonify(error="취소할 수 있는 예약이 아니에요."), 400
        conn.execute("UPDATE bookings SET status = 'canceled' WHERE id = ?", (booking_id,))
        text = sms.cancel_text(b)
        sms.send_sms(conn, booking_id, "cancel", b["phone"], text, now_kst())
        conn.execute("COMMIT")
        return jsonify(ok=True, sms=text)
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.close()


@app.post("/api/owner/bookings/<int:booking_id>/remind")
@owner_required
def api_remind(booking_id):
    conn = database.connect()
    try:
        b = load_booking(conn, booking_id)
        if not b or b["status"] != "booked":
            return jsonify(error="알림을 보낼 수 있는 예약이 아니에요."), 400
        text = sms.remind_text(b)
        sms.send_sms(conn, booking_id, "remind", b["phone"], text, now_kst())
        return jsonify(ok=True, sms=text)
    finally:
        conn.close()


@app.delete("/api/owner/bookings/<int:booking_id>")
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


database.init_db()

if __name__ == "__main__":
    if OWNER_PASSWORD == "practice1234":
        print("⚠️  연습용 사장님 비밀번호(practice1234)를 쓰고 있어요. 실제 운영 전에 OWNER_PASSWORD를 꼭 바꾸세요.")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
