"""예약 계산과 만들기: 예약 가능한 날짜, 빈 시간 찾기, 예약 검사, 예약 저장.

손님 예약(routes/booking.py)과 관리자 전화 예약·시간 옮기기(routes/admin.py)가 같이 써요.
"""

import core
import database
import sms
from datetime import timedelta
from config import DESIGNERS, SHOP, designer_of, menu_of, price_text
from core import (BOOKING_MAX_PER_HOUR, DATE_RE, PHONE_MAX_PER_HOUR, PHONE_MAX_UPCOMING, BookingError,
                  TooManyRequests, add_event, client_key, count_events, new_code, new_token, normalize_phone,
                  phone_key)


# ===== 쉬는 날·휴가 (관리자가 등록, days_off 표) =====
# designer가 ''면 가게 전체가 쉬는 날, 선생님 id면 그 선생님만 쉬는 날이에요.
def load_days_off(conn=None):
    """오늘 이후에 끝나는 쉬는 날·휴가 목록 (지난 건 빼요)."""
    today = core.now_kst().date().isoformat()
    database.init_db()  # 표가 아직 없으면 만들어요 (이미 만들었으면 바로 지나가요)
    own = conn is None
    conn = database.connect() if own else conn
    try:
        return conn.fetchall(
            "SELECT id, designer, start_date, end_date, reason FROM days_off WHERE end_date >= ? ORDER BY start_date, id",
            (today,))
    finally:
        if own:
            conn.close()


def shop_off(days_off, date):
    """그날 가게 전체 쉬는 날이면 그 등록(없으면 None)."""
    return next((o for o in days_off if not o["designer"] and o["start_date"] <= date <= o["end_date"]), None)


def designers_off(days_off, date):
    """그날 쉬는 선생님 id 목록."""
    return [o["designer"] for o in days_off if o["designer"] and o["start_date"] <= date <= o["end_date"]]


def off_busy(days_off, date):
    """쉬는 선생님을 '하루 종일 예약 있음'으로 바꿔서, 빈 시간 계산에 그대로 쓰게 해요."""
    return [(d, 0, 24 * 60) for d in designers_off(days_off, date)]


def open_days(conn=None):
    """오늘부터 예약 가능한 날짜 목록 (쉬는 요일·가게 쉬는 날은 closed=True)."""
    today = core.now_kst().date()
    days_off = load_days_off(conn)
    days = []
    for i in range(SHOP["booking_days"]):
        d = today + timedelta(days=i)
        off = shop_off(days_off, d.isoformat())
        days.append({
            "date": d.isoformat(),
            "label": sms.date_label(d.isoformat()),
            "weekday": sms.WEEK[d.weekday()],
            "day": d.day,
            "closed": d.weekday() == SHOP["closed_weekday"] or bool(off),
        })
    return days


# ===== 빈 시간 계산 =====
def busy_ranges(conn, date):
    rows = conn.fetchall(
        'SELECT designer, start, "end" FROM bookings WHERE date = ? AND status = \'booked\'', (date,))
    return [(r["designer"], r["start"], r["end"]) for r in rows] + off_busy(load_days_off(conn), date)


def free_designer(busy, wanted, start, end):
    """wanted가 'any'면 비어 있는 첫 번째 선생님, 아니면 그 선생님이 비어 있을 때만."""
    candidates = [d["id"] for d in DESIGNERS] if wanted == "any" else [wanted]
    for d in candidates:
        if not any(bd == d and bs < end and start < be for bd, bs, be in busy):
            return d
    return None


def available_starts(conn, date, menu_id, designer, busy=None):
    menu = menu_of(menu_id)
    now = core.now_kst()
    busy = busy_ranges(conn, date) if busy is None else busy
    now_min = now.hour * 60 + now.minute if date == now.date().isoformat() else -1
    out = []
    for t in range(SHOP["open"], SHOP["close"], SHOP["step"]):
        end = t + menu["min"]
        ok = end <= SHOP["close"] and t > now_min and free_designer(busy, designer, t, end) is not None
        out.append({"start": t, "label": sms.time_label(t), "available": ok})
    return out


# ===== 예약 만들기 (손님 / 전화 공통) =====
def validate_slot(data, keep_menu=None):
    """시술·날짜·시간만 검사해요 (새 예약과 손님의 예약 변경에서 같이 써요).
    keep_menu: 예약을 옮길 때 원래 시술 (숨긴 메뉴여도 그대로 둘 수 있어요)"""
    menu = menu_of(data.get("menu"))
    if not menu:
        raise BookingError("시술을 골라 주세요.")
    if menu.get("hidden") and menu["id"] != keep_menu:
        raise BookingError("지금은 예약을 받지 않는 시술이에요. 다른 시술을 골라 주세요.")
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
    now = core.now_kst()
    if date == now.date().isoformat() and start <= now.hour * 60 + now.minute:
        raise BookingError("이미 지난 시간이에요. 다른 시간을 골라 주세요.")
    return menu, date, start


def validate(data):
    menu, date, start = validate_slot(data)
    designer = data.get("designer") or "any"
    if designer != "any" and not designer_of(designer):
        raise BookingError("선생님을 다시 골라 주세요.")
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
    if source == "online" and str(data.get("website") or "").strip():
        # 사람 눈에는 안 보이는 칸이에요. 여기에 뭔가 적혀 있으면 자동 프로그램(스팸)이에요
        raise BookingError("예약하지 못했어요. 새로고침 후 다시 시도해 주세요.")
    b = validate(data)
    now = core.now_kst()
    conn = database.connect()
    try:
        # 두 사람이 동시에 같은 시간을 눌러도 한 명만 예약되게 장부를 잠가요
        conn.begin_locked()
        if source == "online":
            # 가짜 예약을 마구 넣는 걸 막아요 (관리자가 넣는 전화 예약은 제외)
            who, pkey = client_key(), phone_key(b["phone"])
            if count_events(conn, "booking", who, 3600) >= BOOKING_MAX_PER_HOUR:
                conn.rollback()
                raise TooManyRequests("짧은 시간에 예약을 너무 많이 하셨어요. 잠시 후 다시 시도하거나 가게로 연락 주세요.")
            if count_events(conn, "booking_phone", pkey, 3600) >= PHONE_MAX_PER_HOUR:
                conn.rollback()
                raise TooManyRequests("같은 번호로 예약을 너무 자주 하셨어요. 잠시 후 다시 시도하거나 가게로 연락 주세요.")
            upcoming = conn.fetchone(
                "SELECT COUNT(*) AS n FROM bookings WHERE phone = ? AND status = 'booked' AND date >= ?",
                (b["phone"], now.date().isoformat()))
            if upcoming and int(upcoming["n"]) >= PHONE_MAX_UPCOMING:
                conn.rollback()
                raise TooManyRequests(f"같은 번호로 잡힌 예약이 이미 {PHONE_MAX_UPCOMING}건 있어요. 추가 예약은 가게로 연락 주세요.")
        designer = free_designer(busy_ranges(conn, b["date"]), b["designer"], b["start"], b["end"])
        if not designer:
            conn.rollback()
            raise BookingError("방금 다른 예약이 들어왔어요. 다른 시간을 골라 주세요.")
        b["designer"] = designer
        b["code"], b["token"] = new_code(), new_token()
        b["id"] = conn.insert(
            'INSERT INTO bookings (date, start, "end", designer, menu, name, phone, memo, source, status, created_at, code, token) '
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?)",
            (b["date"], b["start"], b["end"], designer, b["menu"], b["name"], b["phone"], b["memo"],
             source, now.isoformat(timespec="seconds"), b["code"], b["token"]),
        )
        text = sms.confirm_text(b)
        sms.send_sms(conn, b["id"], "confirm", b["phone"], text, now)
        if source == "online":
            add_event(conn, "booking", who)
            add_event(conn, "booking_phone", pkey)
        conn.commit()
    finally:
        conn.close()
    return b, text


def booking_summary(b):
    menu = menu_of(b["menu"])
    return {
        "date_label": sms.date_label(b["date"]),
        "time_label": f"{sms.time_label(b['start'])}–{sms.time_label(b['end'])}",
        "menu_name": menu["name"], "price": price_text(menu),
        "designer_name": designer_of(b["designer"])["name"], "phone": b["phone"],
    }
