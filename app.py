"""티앤리 예약 서버.

내 컴퓨터에서 실행:  .venv/bin/python app.py   →  http://localhost:5000  (손님)  /  http://localhost:5000/owner  (관리자)
버셀에서는 api/index.py가 이 파일의 app을 불러와서 실행해요.
"""

import hashlib
import hmac
import os
import re
import secrets
import time
import json
from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import parse_qsl, quote, urlencode
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request, send_from_directory, session
from werkzeug.exceptions import RequestEntityTooLarge

import ai_fill
import ai_review
import call_parse
import database
import menus
import photos
import sms
from config import DESIGNERS, MENU, SHOP, TIMEZONE, designer_of, menu_of, price_text

menus.reset_cache()  # 서버가 (다시) 켜지면 관리자가 고친 메뉴를 처음부터 다시 읽어요

KST = ZoneInfo(TIMEZONE)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public", "static")
app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")


class RestoreApiPath:
    """버셀은 /api/config 같은 요청을 /api/index 로 바꿔서 서버에 넘겨요.
    vercel.json에서 원래 주소를 __path 로 같이 보내게 해두었으니, 여기서 원래 주소로 되돌려요."""

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        query = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        original = next((v for k, v in query if k == "__path"), None)
        if original is not None:
            environ["PATH_INFO"] = "/api/" + original.lstrip("/")
            environ["QUERY_STRING"] = urlencode([(k, v) for k, v in query if k != "__path"])
        elif path.rstrip("/") in ("/api/index", "/api/index.py"):
            # 혹시 __path 없이 왔을 때: 버셀이 붙여주는 원래 주소 정보를 찾아봐요
            for key in ("HTTP_X_MATCHED_PATH", "HTTP_X_VERCEL_ORIGINAL_PATH", "HTTP_X_FORWARDED_URI",
                        "HTTP_X_ORIGINAL_URL", "REQUEST_URI", "RAW_URI"):
                value = (environ.get(key) or "").split("?", 1)[0]
                if value.startswith("/api/") and not value.startswith("/api/index"):
                    environ["PATH_INFO"] = value
                    break
        return self.wsgi_app(environ, start_response)


app.wsgi_app = RestoreApiPath(app.wsgi_app)

# ===== 비밀 설정 =====
# 버셀(인터넷)에서는 VERCEL이라는 환경변수가 자동으로 생겨요.
ON_SERVER = bool(os.environ.get("VERCEL"))
SECRET_KEY = os.environ.get("SECRET_KEY")
OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD")

# 버셀에서 빠진 설정이 있으면 여기에 모아요. 하나라도 있으면 예약·로그인을 막고,
# 화면에 "무엇이 빠졌는지" 알려줘요. (연습용 비밀번호로 인터넷에 열리는 걸 막기 위해서예요)
SETUP_PROBLEMS = []
if ON_SERVER:
    if not database.database_url():
        SETUP_PROBLEMS.append("데이터베이스가 연결되지 않았어요 (버셀 Storage에서 Neon을 연결해 주세요)")
    if not OWNER_PASSWORD:
        SETUP_PROBLEMS.append("OWNER_PASSWORD(관리자 비밀번호)가 없어요")
    if not SECRET_KEY:
        SETUP_PROBLEMS.append("SECRET_KEY가 없어요")
app.secret_key = SECRET_KEY or secrets.token_hex(32)
OWNER_PASSWORD = OWNER_PASSWORD or "practice1234"  # 내 컴퓨터에서 연습할 때만 쓰는 비밀번호
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=ON_SERVER or os.environ.get("COOKIE_SECURE") == "1",  # 인터넷(HTTPS)에서는 보안 쿠키
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),  # 쿠키 최대 수명 (실제 유지 시간은 아래 로그인 때 정해요)
    MAX_CONTENT_LENGTH=32 * 1024,  # 너무 큰 요청은 받지 않아요
)

PHONE_RE = re.compile(r"^01[016789]\d{7,8}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class BookingError(Exception):
    """손님에게 그대로 보여줄 수 있는 오류 문구."""
    status = 400


class TooManyRequests(BookingError):
    """너무 자주 시도했을 때."""
    status = 429


# ===== 보안: 너무 자주 하는 시도 막기 =====
LOGIN_MAX_FAILS = 5            # 같은 곳에서 비밀번호를 5번 틀리면
LOGIN_LOCK_SECONDS = 15 * 60   # 15분 동안 로그인 막기
LOGIN_GLOBAL_MAX_FAILS = 50    # 여러 곳에서 한꺼번에 시도해도 15분에 50번이 넘으면 막기
BOOKING_MAX_PER_HOUR = 5       # 같은 곳에서 1시간에 예약 5번까지
PHONE_MAX_PER_HOUR = 3         # 같은 번호로 1시간에 예약 3번까지
PHONE_MAX_UPCOMING = 3         # 같은 번호로 앞으로 잡힌 예약은 3건까지
RETENTION_DAYS = 90            # 예약일로부터 3개월이 지난 손님 정보는 지워요
LOOKUP_MAX_FAILS = 10          # 내 예약 찾기: 같은 곳에서 10번 틀리면
LOOKUP_GLOBAL_MAX_FAILS = 200  # 여러 곳에서 합쳐 15분에 200번 틀리면 전체 잠금
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # 헷갈리는 글자(0/O, 1/I/L) 뺐어요


def new_code():
    """손님이 읽고 적기 쉬운 8자리 예약번호."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))


def new_token():
    """확인 링크용 긴 비밀 값 (추측할 수 없을 만큼 길어요)."""
    return secrets.token_urlsafe(16)


def client_key():
    """요청한 사람을 구분하는 값. IP를 그대로 저장하지 않고, 알아볼 수 없게 바꿔서 써요."""
    if ON_SERVER:
        ip = request.headers.get("X-Real-IP") or request.headers.get("X-Forwarded-For", "").split(",")[0]
    else:
        ip = request.remote_addr or ""
    return hashlib.sha256(f"{app.secret_key}|ip|{ip.strip()}".encode()).hexdigest()[:32]


def phone_key(phone):
    return hashlib.sha256(f"{app.secret_key}|phone|{phone}".encode()).hexdigest()[:32]


def count_events(conn, kind, key, seconds):
    since = int(time.time()) - seconds
    if key is None:
        row = conn.fetchone("SELECT COUNT(*) AS n FROM rate_events WHERE kind = ? AND at >= ?", (kind, since))
    else:
        row = conn.fetchone("SELECT COUNT(*) AS n FROM rate_events WHERE kind = ? AND key = ? AND at >= ?",
                            (kind, key, since))
    return int(row["n"]) if row else 0


def add_event(conn, kind, key):
    conn.execute("INSERT INTO rate_events (kind, key, at) VALUES (?, ?, ?)", (kind, key, int(time.time())))


def purge_old_data(conn):
    """보관 기간(예약일로부터 3개월)이 지난 손님 정보와 문자 기록, 하루 지난 시도 기록을 지워요."""
    cutoff = (now_kst().date() - timedelta(days=RETENTION_DAYS)).isoformat()
    old = conn.fetchone("SELECT COUNT(*) AS n FROM bookings WHERE date < ?", (cutoff,))
    conn.execute("DELETE FROM messages WHERE booking_id IN (SELECT id FROM bookings WHERE date < ?)", (cutoff,))
    conn.execute("DELETE FROM bookings WHERE date < ?", (cutoff,))
    conn.execute("DELETE FROM rate_events WHERE at < ?", (int(time.time()) - 24 * 3600,))
    # 빈자리 알림 신청은 그 날짜가 지나면 필요 없으니 바로 지워요 (보낸 빈자리 문자 기록도 같이)
    today = now_kst().date().isoformat()
    conn.execute("DELETE FROM waitlist WHERE date < ?", (today,))
    conn.execute("DELETE FROM messages WHERE booking_id = 0 AND sent_at < ?", (today,))
    return int(old["n"]) if old else 0


_last_purge = 0.0


def fill_missing_codes(conn):
    """예약번호가 생기기 전에 들어온 예약에도 번호를 붙여줘요."""
    for r in conn.fetchall("SELECT id FROM bookings WHERE code IS NULL OR token IS NULL"):
        conn.execute("UPDATE bookings SET code = ?, token = ? WHERE id = ?", (new_code(), new_token(), r["id"]))


def purge_if_due(conn):
    """관리자가 장부를 열 때, 6시간에 한 번씩 오래된 정보를 정리해요 (매일 밤 자동 정리와 별도로 한 번 더)."""
    global _last_purge
    if time.time() - _last_purge > 6 * 3600:
        purge_old_data(conn)
        fill_missing_codes(conn)
        _last_purge = time.time()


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
    rows = conn.fetchall(
        'SELECT designer, start, "end" FROM bookings WHERE date = ? AND status = \'booked\'', (date,))
    return [(r["designer"], r["start"], r["end"]) for r in rows]


def free_designer(busy, wanted, start, end):
    """wanted가 'any'면 비어 있는 첫 번째 선생님, 아니면 그 선생님이 비어 있을 때만."""
    candidates = [d["id"] for d in DESIGNERS] if wanted == "any" else [wanted]
    for d in candidates:
        if not any(bd == d and bs < end and start < be for bd, bs, be in busy):
            return d
    return None


def available_starts(conn, date, menu_id, designer, busy=None):
    menu = menu_of(menu_id)
    now = now_kst()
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
    now = now_kst()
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
    now = now_kst()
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


# ===== 손님용 화면과 API =====
@app.get("/")
def landing_page():
    """맨 앞 화면: 로고와 지점 고르기 (인계동 본점 / 동탄호수점)."""
    return send_from_directory(STATIC_DIR, "landing.html")


@app.get("/dongtan")
def home_page():
    """동탄호수점 첫 화면: 가게 소개, 오늘 예약 가능한 시간, 지도·인스타그램·예약 버튼."""
    return send_from_directory(STATIC_DIR, "home.html")


@app.get("/book")
def customer_page():
    """예약 화면."""
    return send_from_directory(STATIC_DIR, "book.html")


def shop_public_info():
    """손님에게 보여줘도 되는 가게 정보."""
    handle = (SHOP.get("instagram") or "").strip().lstrip("@")
    map_url = SHOP.get("map_url") or ("https://map.naver.com/p/search/" + quote(SHOP["name"]))
    return {
        "name": SHOP["name"], "address": SHOP["address"], "phone": SHOP["phone"],
        "naver_review_url": SHOP.get("naver_review_url", ""),
        "event": SHOP.get("event", ""),
        "hours": f"{sms.time_label(SHOP['open'])} – {sms.time_label(SHOP['close'])}",
        "closed_weekday": SHOP["closed_weekday"],
        "instagram_url": f"https://www.instagram.com/{quote(handle)}/" if handle else "https://www.instagram.com/",
        "instagram_handle": handle,
        "map_url": map_url,
        "map_url_mobile": SHOP.get("map_url_mobile") or map_url,
        "kakao_url": kakao if (kakao := (SHOP.get("kakao_channel") or "").strip()).startswith("https://pf.kakao.com/") else "",
    }


@app.get("/api/config")
def api_config():
    return jsonify(shop=shop_public_info(), menu=menus.visible(), designers=DESIGNERS, days=open_days())


@app.get("/api/today")
def api_today():
    """오늘 아직 예약할 수 있는 시작 시간들 (선생님 아무나, 가장 짧은 시술 기준).
    손님 이름이나 번호는 절대 보내지 않고, 시간만 보내요."""
    today = open_days()[0]
    shortest = min(m["min"] for m in menus.visible())
    if today["closed"]:
        return jsonify(date=today["date"], label=today["label"], closed=True, times=[], slots=[])
    conn = database.connect()
    try:
        now = now_kst()
        now_min = now.hour * 60 + now.minute
        busy = busy_ranges(conn, today["date"])
        slots = []  # 영업시간 전체 (예약 가능 여부 포함)
        for t in range(SHOP["open"], SHOP["close"], SHOP["step"]):
            end = t + shortest
            ok = t > now_min and end <= SHOP["close"] and free_designer(busy, "any", t, end) is not None
            slots.append({"start": t, "label": sms.time_label(t), "available": ok})
        times = [{"start": s["start"], "label": s["label"]} for s in slots if s["available"]]
        return jsonify(date=today["date"], label=today["label"], closed=False, times=times, slots=slots)
    finally:
        conn.close()


@app.get("/api/availability-all")
def api_availability_all():
    """예약 가능한 14일치 빈 시간을 한 번에 알려줘요. 날짜를 누를 때마다 서버에 묻지 않아도 돼서 빨라요.
    손님 이름·번호는 보내지 않고 시간만 보내요."""
    menu_id = request.args.get("menu", "")
    designer = request.args.get("designer", "any")
    if not menu_of(menu_id) or menu_of(menu_id).get("hidden") or (designer != "any" and not designer_of(designer)):
        return jsonify(days={})
    days = [d for d in open_days() if not d["closed"]]
    if not days:
        return jsonify(days={})
    change = str(request.args.get("change") or "")[:64]  # 예약 변경 중이면 그 손님의 지금 예약은 빈 시간으로 봐요
    conn = database.connect()
    try:
        rows = conn.fetchall(
            'SELECT date, designer, start, "end" FROM bookings WHERE date >= ? AND date <= ? AND status = \'booked\''
            + (" AND (token IS NULL OR token <> ?)" if len(change) >= 10 else ""),
            (days[0]["date"], days[-1]["date"]) + ((change,) if len(change) >= 10 else ()))
    finally:
        conn.close()
    busy_by_date = {}
    for r in rows:
        busy_by_date.setdefault(r["date"], []).append((r["designer"], r["start"], r["end"]))
    result = {d["date"]: available_starts(None, d["date"], menu_id, designer, busy_by_date.get(d["date"], []))
              for d in days}
    return jsonify(days=result)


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
        return jsonify(error=str(e)), e.status
    summary = booking_summary(b)
    summary.update(code=b["code"], my_url=f"/my/{b['token']}")
    return jsonify(booking=summary, sms=text), 201


# ===== 손님: 내 예약 확인 =====
def mask_name(name):
    """홍길동 → 홍*동, 김민 → 김*"""
    name = str(name)
    if len(name) <= 1:
        return name
    if len(name) == 2:
        return name[0] + "*"
    return name[0] + "*" * (len(name) - 2) + name[-1]


def booking_finished(b):
    """예약된 시술 시간이 다 지났는지 (= 방문 완료)."""
    now = now_kst()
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


def lookup_guard(conn):
    who = client_key()
    if (count_events(conn, "lookup_fail", who, LOGIN_LOCK_SECONDS) >= LOOKUP_MAX_FAILS
            or count_events(conn, "lookup_fail", None, LOGIN_LOCK_SECONDS) >= LOOKUP_GLOBAL_MAX_FAILS):
        return who, (jsonify(error="여러 번 잘못 입력해서 15분 동안 조회할 수 없어요. 잠시 후 다시 시도하거나 가게로 연락 주세요."), 429)
    return who, None


@app.get("/my")
@app.get("/my/<token>")
def my_page(token=None):
    return send_from_directory(STATIC_DIR, "my.html")


@app.get("/api/my/<token>")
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


@app.post("/api/my/lookup")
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
    left = booking_start_dt(b) - now_kst()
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


@app.post("/api/my/<token>/cancel")
def api_my_cancel(token):
    conn = database.connect()
    try:
        b = self_change_start(conn, token)
        conn.execute("UPDATE bookings SET status = 'canceled' WHERE id = ?", (b["id"],))
        now = now_kst()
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


@app.post("/api/my/<token>/change")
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
        busy = [(r["designer"], r["start"], r["end"]) for r in others]
        # 되도록 같은 선생님으로, 안 되면 빈 선생님으로
        designer = free_designer(busy, b["designer"], start, end) or free_designer(busy, "any", start, end)
        if not designer:
            raise BookingError("방금 다른 예약이 들어왔어요. 다른 시간을 골라 주세요.")
        old = dict(b)
        conn.execute('UPDATE bookings SET date = ?, start = ?, "end" = ?, designer = ?, menu = ? WHERE id = ?',
                     (date, start, end, designer, menu["id"], b["id"]))
        now = now_kst()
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


# ===== 손님 리뷰 =====
REVIEW_MIN_TEXT = 5
REVIEW_MAX_TEXT = 500
REVIEW_PAGE = 20
REVIEW_DAYS = 7            # 방문한 날로부터 7일 안에만 리뷰를 쓸 수 있어요
REVIEW_MAX_PER_HOUR = 30   # 같은 곳에서 1시간에 리뷰 쓰기·지우기 30번까지 (가게 와이파이를 같이 쓰는 손님들 생각)
FIND_MAX_PER_HOUR = 20     # 카운터 QR: 같은 곳에서 1시간에 번호로 찾기 20번까지


def review_problem(b):
    """이 예약에 지금 리뷰를 쓸 수 없는 이유 (쓸 수 있으면 빈 글자)."""
    now = now_kst()
    today = now.date()
    if b["status"] != "booked":
        return "취소된 예약에는 리뷰를 쓸 수 없어요."
    if (b["date"], b["start"]) > (today.isoformat(), now.hour * 60 + now.minute):
        return "리뷰는 시술을 받은 뒤에 쓸 수 있어요."
    if b["date"] < (today - timedelta(days=REVIEW_DAYS)).isoformat():
        return f"리뷰는 방문 후 {REVIEW_DAYS}일 안에만 쓸 수 있어요."
    return ""


def review_ticket(b):
    """카운터 QR로 번호를 넣은 손님에게 주는, 그 예약 리뷰 전용 표 (서버만 만들 수 있어요)."""
    sig = hmac.new(app.secret_key.encode(), f"review|{b['id']}|{b['phone']}".encode(), "sha256").hexdigest()[:32]
    return f"{b['id']}.{sig}"


def booking_from_ticket(conn, ticket):
    m = re.fullmatch(r"(\d{1,12})\.([0-9a-f]{32})", str(ticket or ""))
    if not m:
        return None
    b = conn.fetchone("SELECT * FROM bookings WHERE id = ?", (int(m.group(1)),))
    return b if b and hmac.compare_digest(review_ticket(b), m.group(0)) else None


def bookable_menu(menu_id):
    """지금도 예약할 수 있는 시술이면 그 id (메뉴에서 빠졌으면 None) — [이 디자인으로 예약하기]용."""
    return menu_id if menu_of(menu_id) else None


def public_review(r):
    y, m = r["visit_month"].split("-")
    return {"id": r["id"], "rating": int(r["rating"]), "text": r["text"], "menu_name": r["menu_name"],
            "menu": bookable_menu(r["menu"]),
            "name": r["name"], "visit_label": f"{y}년 {int(m)}월 방문", "hidden": bool(r["hidden"])}


def with_photos(conn, reviews):
    """리뷰마다 사진 주소 목록(photos)을 붙여요."""
    ids = [r["id"] for r in reviews]
    by = {i: [] for i in ids}
    if ids:
        marks = ",".join("?" * len(ids))
        for p in conn.fetchall(f"SELECT id, review_id FROM review_photos WHERE review_id IN ({marks}) ORDER BY review_id, pos, id", ids):
            by[p["review_id"]].append({"id": p["id"], "url": f"/api/reviews/photos/{p['id']}.jpg"})
    for r in reviews:
        r["photos"] = by.get(r["id"], [])
    return reviews


def review_input():
    """리뷰 등록 요청 읽기: 글만 있으면 JSON, 사진이 있으면 multipart (data = JSON 글자, photos = 사진 파일들)."""
    if request.mimetype == "multipart/form-data":
        request.max_content_length = photos.MAX_UPLOAD_BYTES
        try:
            data = json.loads(request.form.get("data") or "{}")
        except ValueError:
            data = {}
        files = request.files.getlist("photos")
        return (data if isinstance(data, dict) else {}), files
    return (request.get_json(silent=True) or {}), []


def delete_review_rows(conn, where, params):
    """리뷰와 그 사진을 같이 지워요."""
    conn.execute(f"DELETE FROM review_photos WHERE review_id IN (SELECT id FROM reviews WHERE {where})", params)
    conn.execute(f"DELETE FROM reviews WHERE {where}", params)


@app.get("/reviews")
def reviews_page():
    return send_from_directory(STATIC_DIR, "reviews.html")


@app.get("/api/reviews")
def api_reviews():
    """리뷰 보기 화면: 숨기지 않은 리뷰를 최신순으로 20개씩."""
    try:
        offset = max(0, min(int(request.args.get("offset", 0)), 100000))
    except ValueError:
        offset = 0
    conn = database.connect()
    try:
        stat = conn.fetchone("SELECT COUNT(*) AS n, AVG(rating) AS avg FROM reviews WHERE hidden = 0")
        rows = conn.fetchall("SELECT * FROM reviews WHERE hidden = 0 ORDER BY id DESC LIMIT ? OFFSET ?",
                             (REVIEW_PAGE + 1, offset))
        items = with_photos(conn, [public_review(r) for r in rows[:REVIEW_PAGE]])
    finally:
        conn.close()
    n = int(stat["n"]) if stat else 0
    avg = round(float(stat["avg"]), 1) if n else None
    for it in items:
        it.pop("hidden")  # 손님 화면에는 필요 없어요
    return jsonify(count=n, average=avg, reviews=items, more=len(rows) > REVIEW_PAGE)


def review_booking(conn, data, allow_ticket=True):
    """리뷰를 쓰거나 지우려는 손님의 예약을 찾아요.
    확인 링크 값(token: 문자 링크·손님별 QR) 또는 카운터 QR에서 받은 표(ticket, 쓰기만 가능)."""
    who = client_key()
    if count_events(conn, "review", who, 3600) >= REVIEW_MAX_PER_HOUR:
        raise TooManyRequests("잠시 후 다시 시도해 주세요.")
    token = str(data.get("token") or "")[:64]
    b = conn.fetchone("SELECT * FROM bookings WHERE token = ?", (token,)) if len(token) >= 10 else None
    if not b and allow_ticket and data.get("ticket"):
        b = booking_from_ticket(conn, data.get("ticket"))
    add_event(conn, "review", who)
    if not b:
        raise BookingError("예약을 찾을 수 없어요. 내 예약 확인에서 다시 찾아 주세요.")
    return b


@app.post("/api/reviews")
def api_review_create():
    """방문을 마친 손님만, 예약 1건에 리뷰 1개."""
    try:
        data, files = review_input()
    except RequestEntityTooLarge:
        return jsonify(error="사진이 너무 커요. 사진 수를 줄여서 다시 올려 주세요."), 413
    try:
        rating = int(data.get("rating"))
    except (TypeError, ValueError):
        rating = 0
    text = re.sub(r"\n{3,}", "\n\n", str(data.get("text") or "").replace("\r", "")).strip()
    if not 1 <= rating <= 5:
        return jsonify(error="별점을 골라 주세요."), 400
    if len(text) < REVIEW_MIN_TEXT:
        return jsonify(error=f"후기를 {REVIEW_MIN_TEXT}자 이상 써 주세요."), 400
    if len(text) > REVIEW_MAX_TEXT:
        return jsonify(error=f"후기는 {REVIEW_MAX_TEXT}자까지 쓸 수 있어요."), 400
    if not data.get("agree"):
        return jsonify(error="리뷰 공개에 동의해 주세요."), 400
    files = [f for f in files if f and f.filename is not None][: photos.MAX_PHOTOS + 1]
    if len(files) > photos.MAX_PHOTOS:
        return jsonify(error=f"사진은 {photos.MAX_PHOTOS}장까지 올릴 수 있어요."), 400
    try:
        pics = [photos.clean(f.read()) for f in files]
    except photos.PhotoError as e:
        return jsonify(error=str(e)), 400
    conn = database.connect()
    try:
        b = review_booking(conn, data)
        problem = review_problem(b)
        if problem:
            return jsonify(error=problem), 400
        if conn.fetchone("SELECT id FROM reviews WHERE booking_id = ?", (b["id"],)):
            return jsonify(error="이 예약에는 이미 리뷰를 남기셨어요."), 409
        menu = menu_of(b["menu"])
        rid = conn.insert(
            "INSERT INTO reviews (booking_id, menu, menu_name, visit_month, name, rating, text, hidden, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (b["id"], b["menu"], menu["name"], b["date"][:7], mask_name(b["name"]), rating, text,
             now_kst().isoformat(timespec="seconds")))
        for i, pic in enumerate(pics):
            conn.execute("INSERT INTO review_photos (review_id, pos, data, created_at) VALUES (?, ?, ?, ?)",
                         (rid, i, pic, now_kst().isoformat(timespec="seconds")))
        r = conn.fetchone("SELECT * FROM reviews WHERE id = ?", (rid,))
        return jsonify(ok=True, review=with_photos(conn, [public_review(r)])[0])
    except BookingError as e:
        return jsonify(error=str(e)), e.status
    finally:
        conn.close()


REVIEW_AI_MAX_PER_DAY = 300  # 리뷰 문장 만들기: 하루 전체 300번까지 AI 사용 (넘으면 기본 문장)


@app.post("/api/reviews/draft")
def api_review_draft():
    """터치로 쓰기: 고른 별점·좋았던 점으로 리뷰 문장을 만들어요. 저장은 하지 않아요 (손님이 고친 뒤 직접 등록)."""
    data = request.get_json(silent=True) or {}
    likes = data.get("likes") if isinstance(data.get("likes"), list) else []
    conn = database.connect()
    try:
        b = review_booking(conn, data)
        problem = review_problem(b)
        if problem:
            return jsonify(error=problem), 400
        if conn.fetchone("SELECT id FROM reviews WHERE booking_id = ?", (b["id"],)):
            return jsonify(error="이 예약에는 이미 리뷰를 남기셨어요."), 409
        use_ai = ai_fill.enabled() and count_events(conn, "ai_review", None, 24 * 3600) < REVIEW_AI_MAX_PER_DAY
        text, by = ai_review.draft(b["menu"], data.get("rating"), [str(x) for x in likes][:20], data.get("note"), use_ai)
        if by == "ai":
            add_event(conn, "ai_review", "all")
        return jsonify(text=text, by=by)
    except ai_fill.AiError as e:
        return jsonify(error=str(e)), e.status
    except BookingError as e:
        return jsonify(error=str(e)), e.status
    finally:
        conn.close()


@app.post("/api/reviews/delete")
def api_review_delete():
    """손님이 자기 리뷰를 지워요."""
    data = request.get_json(silent=True) or {}
    conn = database.connect()
    try:
        b = review_booking(conn, data, allow_ticket=False)
        delete_review_rows(conn, "booking_id = ?", (b["id"],))
        return jsonify(ok=True)
    except BookingError as e:
        return jsonify(error=str(e)), e.status
    finally:
        conn.close()


REVIEW_GALLERY_PAGE = 24


@app.get("/api/reviews/gallery")
def api_review_gallery():
    """후기 사진 갤러리: 보이는 리뷰의 사진을 최신순으로 24장씩. 사진마다 받은 시술(예약하기용)이 붙어 있어요."""
    try:
        offset = max(0, min(int(request.args.get("offset", 0)), 100000))
    except ValueError:
        offset = 0
    conn = database.connect()
    try:
        rows = conn.fetchall(
            "SELECT p.id, p.review_id, r.menu, r.menu_name, r.rating FROM review_photos p JOIN reviews r ON r.id = p.review_id "
            "WHERE r.hidden = 0 ORDER BY p.review_id DESC, p.pos, p.id LIMIT ? OFFSET ?", (REVIEW_GALLERY_PAGE + 1, offset))
    finally:
        conn.close()
    photos_out = [{"id": p["id"], "url": f"/api/reviews/photos/{p['id']}.jpg", "review_id": p["review_id"],
                   "menu": bookable_menu(p["menu"]), "menu_name": p["menu_name"], "rating": int(p["rating"])}
                  for p in rows[:REVIEW_GALLERY_PAGE]]
    return jsonify(photos=photos_out, more=len(rows) > REVIEW_GALLERY_PAGE)


# ===== 디자인 사진 슬라이드 (동탄호수점 첫 화면) =====
DESIGN_MAX = 30          # 사장님 디자인 사진은 30장까지
SLIDE_REVIEW_PHOTOS = 12  # 슬라이드 뒤쪽에 붙는 최근 후기 사진 수


def design_item(p):
    m = menu_of(p["menu"]) if p["menu"] else None
    return {"id": p["id"], "url": f"/api/designs/photos/{p['id']}.jpg", "kind": "design",
            "menu": m["id"] if m else None, "menu_name": m["name"] if m else ""}


@app.get("/api/designs")
def api_designs():
    """첫 화면 슬라이드: 사장님이 올린 디자인 사진(최신순) 다음에 손님 후기 사진(최근 12장)."""
    conn = database.connect()
    try:
        own = conn.fetchall("SELECT id, menu FROM design_photos ORDER BY id DESC LIMIT ?", (DESIGN_MAX,))
        rev = conn.fetchall(
            "SELECT p.id, r.menu, r.menu_name, r.rating FROM review_photos p JOIN reviews r ON r.id = p.review_id "
            "WHERE r.hidden = 0 ORDER BY p.review_id DESC, p.pos, p.id LIMIT ?", (SLIDE_REVIEW_PHOTOS,))
    finally:
        conn.close()
    slides = [design_item(p) for p in own]
    slides += [{"id": p["id"], "url": f"/api/reviews/photos/{p['id']}.jpg", "kind": "review", "menu": bookable_menu(p["menu"]),
                "menu_name": p["menu_name"], "rating": int(p["rating"])} for p in rev]
    return jsonify(slides=slides)


@app.get("/api/designs/photos/<int:photo_id>.jpg")
def api_design_photo(photo_id):
    conn = database.connect()
    try:
        p = conn.fetchone("SELECT data FROM design_photos WHERE id = ?", (photo_id,))
    finally:
        conn.close()
    if not p:
        return jsonify(error="사진을 찾을 수 없어요."), 404
    resp = app.response_class(bytes(p["data"]), mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.get("/api/reviews/photos/<int:photo_id>.jpg")
def api_review_photo(photo_id):
    """리뷰 사진. 가게에서 숨긴 리뷰의 사진은 사장님(로그인)만 볼 수 있어요."""
    conn = database.connect()
    try:
        p = conn.fetchone("SELECT p.data, r.hidden FROM review_photos p JOIN reviews r ON r.id = p.review_id WHERE p.id = ?", (photo_id,))
    finally:
        conn.close()
    if not p or (p["hidden"] and not owner_logged_in()):
        return jsonify(error="사진을 찾을 수 없어요."), 404
    resp = app.response_class(bytes(p["data"]), mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, no-store" if p["hidden"] else "public, max-age=600"
    return resp


@app.get("/review")
def review_write_page():
    return send_from_directory(STATIC_DIR, "review.html")


@app.post("/api/reviews/find")
def api_review_find():
    """리뷰 쓰기: 예약번호(8자리)만 넣으면 그 예약의 리뷰를 쓸 수 있어요 (방문 후 7일 안, 아직 안 쓴 예약).
    찾은 뒤엔 리뷰 쓰기에만 쓰는 표(ticket)를 줘요. 이름은 가려서, 휴대폰 번호는 아예 보내지 않아요."""
    data = request.get_json(silent=True) or {}
    code = re.sub(r"[^A-Za-z0-9]", "", str(data.get("code") or "")).upper()[:12]
    if len(code) != 8:
        return jsonify(error="예약번호 8자리를 넣어 주세요."), 400
    conn = database.connect()
    try:
        who, blocked = lookup_guard(conn)
        if blocked:
            return blocked
        if count_events(conn, "review_find", who, 3600) >= FIND_MAX_PER_HOUR:
            return jsonify(error="잠시 후 다시 시도해 주세요."), 429
        add_event(conn, "review_find", who)
        rows = conn.fetchall("SELECT * FROM bookings WHERE code = ? ORDER BY date DESC, start DESC", (code,))
        if not rows:
            add_event(conn, "lookup_fail", who)
            return jsonify(error="예약번호를 찾지 못했어요. 예약 확인 문자에 있는 8자리를 다시 확인해 주세요."), 404
        done = {r["booking_id"] for r in conn.fetchall(
            "SELECT booking_id FROM reviews WHERE booking_id IN (%s)" % ",".join("?" * len(rows)), tuple(b["id"] for b in rows))}
        todo = [b for b in rows if b["id"] not in done]
        if not todo:
            return jsonify(error="이미 리뷰를 남겨 주셨어요. 감사합니다!", all_done=True), 409
        ok = [b for b in todo if not review_problem(b)]
        if not ok:
            return jsonify(error=review_problem(todo[0])), 400
        out = []
        for b in ok:
            info = booking_summary(b)
            out.append({"ticket": review_ticket(b), "date_label": info["date_label"], "menu_name": info["menu_name"],
                        "name": mask_name(b["name"]), "review_points": ai_review.points_for(b["menu"])})
        return jsonify(bookings=out)
    finally:
        conn.close()


# ===== 관리자 로그인 =====
SHORT_LOGIN_SECONDS = 12 * 3600       # 보통 로그인: 12시간
LONG_LOGIN_SECONDS = 30 * 24 * 3600   # "이 PC에서 로그인 유지": 30일


def owner_logged_in():
    return bool(session.get("owner")) and time.time() < float(session.get("exp", 0))


def owner_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not owner_logged_in():
            session.clear()
            return jsonify(error="로그인이 필요해요."), 401
        return fn(*args, **kwargs)
    return wrapper


@app.get("/owner")
def owner_page():
    return send_from_directory(STATIC_DIR, "owner.html")


@app.post("/api/owner/login")
def api_login():
    password = str((request.get_json(silent=True) or {}).get("password", ""))[:200]
    who = client_key()
    conn = database.connect()
    try:
        if (count_events(conn, "login_fail", who, LOGIN_LOCK_SECONDS) >= LOGIN_MAX_FAILS
                or count_events(conn, "login_fail", None, LOGIN_LOCK_SECONDS) >= LOGIN_GLOBAL_MAX_FAILS):
            return jsonify(error="비밀번호를 여러 번 틀려서 15분 동안 로그인할 수 없어요. 잠시 후 다시 시도해 주세요."), 429
        if not hmac.compare_digest(password.encode(), OWNER_PASSWORD.encode()):
            add_event(conn, "login_fail", who)
            time.sleep(1)  # 비밀번호를 마구 넣어보는 걸 느리게 만들어요
            left = max(0, LOGIN_MAX_FAILS - count_events(conn, "login_fail", who, LOGIN_LOCK_SECONDS))
            msg = "비밀번호가 맞지 않아요." + (f" ({left}번 더 틀리면 15분 동안 잠겨요)" if left <= 2 else "")
            return jsonify(error=msg), 401
        conn.execute("DELETE FROM rate_events WHERE kind = 'login_fail' AND key = ?", (who,))
    finally:
        conn.close()
    remember = bool((request.get_json(silent=True) or {}).get("remember"))
    session.clear()
    session["owner"] = True
    session["exp"] = time.time() + (LONG_LOGIN_SECONDS if remember else SHORT_LOGIN_SECONDS)
    session.permanent = True
    return jsonify(ok=True, remember=remember)


@app.post("/api/owner/logout")
def api_logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/owner/me")
def api_me():
    return jsonify(owner=owner_logged_in(), ai=ai_fill.enabled())


# ===== 관리자용 API =====
def row_to_dict(conn, r):
    b = dict(r)
    b.update(booking_summary(b))
    b["messages"] = conn.fetchall(
        "SELECT kind, phone, text, status, sent_at FROM messages WHERE booking_id = ? ORDER BY id", (r["id"],))
    today = now_kst().date()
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
    now = now_kst()
    return (b["date"], b["start"]) <= (now.date().isoformat(), now.hour * 60 + now.minute)


@app.get("/api/owner/bookings")
@owner_required
def api_owner_bookings():
    date = request.args.get("date") or now_kst().date().isoformat()
    conn = database.connect()
    try:
        purge_if_due(conn)
        rows = conn.fetchall("SELECT * FROM bookings WHERE date = ? ORDER BY start", (date,))
        counts = {r["date"]: int(r["n"]) for r in conn.fetchall(
            "SELECT date, COUNT(*) AS n FROM bookings WHERE status = 'booked' AND date >= ? GROUP BY date",
            (now_kst().date().isoformat(),))}
        waits = conn.fetchall("SELECT * FROM waitlist WHERE date = ? AND status <> 'canceled' ORDER BY id", (date,))
        return jsonify(date=date, bookings=[row_to_dict(conn, r) for r in rows], counts=counts,
                       waitlist=[waitlist_view(w) for w in waits])
    finally:
        conn.close()


@app.get("/api/owner/month")
@owner_required
def api_owner_month():
    """달력용: 그 달의 날짜별 예약 수 (취소된 예약은 빼요)."""
    month = str(request.args.get("month") or now_kst().strftime("%Y-%m"))
    if not re.match(r"^\d{4}-\d{2}$", month):
        return jsonify(error="달 형식이 잘못됐어요."), 400
    conn = database.connect()
    try:
        rows = conn.fetchall(
            "SELECT date, COUNT(*) AS n FROM bookings WHERE status = 'booked' AND date >= ? AND date <= ? GROUP BY date",
            (month + "-01", month + "-31"))
    finally:
        conn.close()
    return jsonify(month=month, today=now_kst().date().isoformat(),
                   closed_weekday=SHOP["closed_weekday"], counts={r["date"]: int(r["n"]) for r in rows})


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


@app.get("/api/owner/week")
@owner_required
def api_owner_week():
    """주간 매출 그래프용: 고른 날짜가 들어 있는 주(월~일)와 지난주 합계."""
    raw = str(request.args.get("date") or now_kst().date().isoformat())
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
    return jsonify(start=monday.isoformat(), today=now_kst().date().isoformat(), days=week,
                   total=sum(d["sales"] for d in week), count=sum(d["count"] for d in week),
                   prev_total=sum(d["sales"] for d in prev))


@app.get("/api/owner/new")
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


@app.post("/api/owner/bookings")
@owner_required
def api_owner_create():
    try:
        b, text = create_booking(request.get_json(silent=True) or {}, "phone")
    except BookingError as e:
        return jsonify(error=str(e)), e.status
    return jsonify(booking=booking_summary(b), sms=text), 201


AI_MAX_PER_HOUR = 60   # AI 자동 채우기: 1시간에 60번까지 (요금이 너무 나오지 않게)
AI_MAX_PER_DAY = 300


@app.post("/api/owner/parse")
@owner_required
def api_owner_parse():
    """통화 내용(글자)을 읽고 예약 칸에 넣을 값을 돌려줘요. 저장은 하지 않아요.
    AI 키가 있으면 AI가, 없으면 기본 채우기(call_parse)가 읽어요."""
    text = str((request.get_json(silent=True) or {}).get("text") or "")
    today = now_kst().date().isoformat()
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


@app.post("/api/owner/bookings/<int:booking_id>/cancel")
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
        sms.send_sms(conn, booking_id, "cancel", b["phone"], text, now_kst())
        notified = notify_waitlist(conn, b["date"])
        conn.commit()
        return jsonify(ok=True, sms=text, waitlist_notified=notified)
    finally:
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


# ===== 관리자: 예약 시간 옮기기 =====
def slots_excluding(conn, menu_id, booking_id):
    """이 예약을 빼고 본 14일치 빈 시간 (예약을 옮길 때)."""
    days = [d for d in open_days() if not d["closed"]]
    if not days:
        return {}
    rows = conn.fetchall(
        'SELECT date, designer, start, "end" FROM bookings WHERE date >= ? AND date <= ? AND status = \'booked\' AND id <> ?',
        (days[0]["date"], days[-1]["date"], booking_id))
    busy_by_date = {}
    for r in rows:
        busy_by_date.setdefault(r["date"], []).append((r["designer"], r["start"], r["end"]))
    return {d["date"]: available_starts(None, d["date"], menu_id, "any", busy_by_date.get(d["date"], [])) for d in days}


@app.get("/api/owner/bookings/<int:booking_id>/slots")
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


@app.post("/api/owner/bookings/<int:booking_id>/move")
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
        busy = [(r["designer"], r["start"], r["end"]) for r in others]
        designer = free_designer(busy, b["designer"], start, end) or free_designer(busy, "any", start, end)
        if not designer:
            raise BookingError("그 시간에는 빈 선생님이 없어요. 다른 시간을 골라 주세요.")
        old = dict(b)
        conn.execute('UPDATE bookings SET date = ?, start = ?, "end" = ?, designer = ?, menu = ? WHERE id = ?',
                     (date, start, end, designer, menu["id"], b["id"]))
        b.update(date=date, start=start, end=end, designer=designer, menu=menu["id"])
        now = now_kst()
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
@app.post("/api/owner/bookings/<int:booking_id>/noshow")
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


# ===== 관리자: 메뉴·가격 고치기 =====
def owner_menu_list():
    defaults = {m["id"]: m for m in menus.DEFAULT_MENU}
    out = []
    for m in MENU:
        d = defaults.get(m["id"])
        changed = bool(d) and any(m.get(k, "") != d.get(k, "") and not (k in ("price_from", "hidden") and not m.get(k) and not d.get(k))
                                  for k in menus.EDITABLE)
        out.append({**m, "changed": changed})
    return out


@app.get("/api/owner/menu")
@owner_required
def api_owner_menu():
    cats = list(dict.fromkeys(m["cat"] for m in MENU))
    return jsonify(menu=owner_menu_list(), cats=cats)


def menu_action(fn):
    conn = database.connect()
    try:
        fn(conn)
        return jsonify(ok=True, menu=owner_menu_list(), cats=list(dict.fromkeys(m["cat"] for m in MENU)))
    except menus.MenuError as e:
        return jsonify(error=str(e)), 400
    finally:
        conn.close()


@app.post("/api/owner/menu")
@owner_required
def api_owner_menu_add():
    data = request.get_json(silent=True) or {}
    return menu_action(lambda conn: menus.save(conn, None, data))


@app.put("/api/owner/menu/<menu_id>")
@owner_required
def api_owner_menu_save(menu_id):
    data = request.get_json(silent=True) or {}
    return menu_action(lambda conn: menus.save(conn, menu_id, data))


@app.post("/api/owner/menu/<menu_id>/restore")
@owner_required
def api_owner_menu_restore(menu_id):
    return menu_action(lambda conn: menus.restore(conn, menu_id))


@app.before_request
def load_menu_settings():
    """관리자가 고친 메뉴·가격을 불러와요 (20초마다 한 번)."""
    if request.path.startswith("/api/") and request.path != "/api/health" and not setup_problems():
        conn = database.connect()
        try:
            menus.refresh(conn)
        finally:
            conn.close()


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
    if date < now_kst().date().isoformat():
        return 0
    waits = conn.fetchall("SELECT * FROM waitlist WHERE date = ? AND status = 'waiting' ORDER BY id", (date,))
    if not waits:
        return 0
    busy = busy_ranges(conn, date)
    now = now_kst()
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


@app.post("/api/waitlist")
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
                          (phone, now_kst().date().isoformat()))
        if n and int(n["n"]) >= WAITLIST_MAX_PER_PHONE:
            return jsonify(error=f"빈자리 알림은 한 번호로 {WAITLIST_MAX_PER_PHONE}개까지 신청할 수 있어요."), 400
        # 지금 바로 예약할 수 있는 자리면 신청할 필요가 없어요
        free = [t["start"] for t in available_starts(conn, date, menu["id"], "any") if t["available"]]
        if (start in free) if start is not None else free:
            return jsonify(error="지금 바로 예약할 수 있는 시간이에요. 위에서 시간을 골라 예약해 주세요."), 400
        add_event(conn, "waitlist", who)
        conn.insert("INSERT INTO waitlist (date, menu, start, name, phone, status, created_at) VALUES (?, ?, ?, ?, ?, 'waiting', ?)",
                    (date, menu["id"], start, name, phone, now_kst().isoformat(timespec="seconds")))
        return jsonify(ok=True), 201
    finally:
        conn.close()


@app.delete("/api/owner/waitlist/<int:wait_id>")
@owner_required
def api_owner_waitlist_delete(wait_id):
    conn = database.connect()
    try:
        conn.execute("DELETE FROM waitlist WHERE id = ?", (wait_id,))
        return jsonify(ok=True)
    finally:
        conn.close()


def site_url():
    host = request.host_url.rstrip("/")
    return "https://" + host.split("://", 1)[1] if ON_SERVER else host


def qr_svg(url):
    """주소 → QR 그림(SVG)."""
    import io
    import segno
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=10, border=2, dark="#2a2230", light="#ffffff",
                                    xmldecl=False, svgns=True)
    resp = app.response_class(buf.getvalue(), mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/owner/bookings/<int:booking_id>/review-qr.svg")
@owner_required
def api_owner_review_qr(booking_id):
    """손님별 리뷰 QR: 손님 폰으로 찍으면 아무것도 입력하지 않고 바로 리뷰를 써요."""
    conn = database.connect()
    try:
        b = load_booking(conn, booking_id)
    finally:
        conn.close()
    if not b or not b.get("token"):
        return jsonify(error="예약을 찾을 수 없어요."), 404
    return qr_svg(f"{site_url()}/my/{b['token']}#review")


@app.get("/api/owner/review-qr.svg")
@owner_required
def api_owner_counter_qr():
    """카운터에 붙여 둘 리뷰 QR (휴대폰 번호만 넣고 써요)."""
    return qr_svg(f"{site_url()}/review")


@app.get("/api/owner/reviews")
@owner_required
def api_owner_reviews():
    conn = database.connect()
    try:
        rows = conn.fetchall("SELECT * FROM reviews ORDER BY id DESC LIMIT 200")
        items = with_photos(conn, [{**public_review(r), "created_at": r["created_at"]} for r in rows])
    finally:
        conn.close()
    return jsonify(reviews=items)


@app.post("/api/owner/reviews/<int:review_id>/hidden")
@owner_required
def api_owner_review_hidden(review_id):
    """리뷰 숨기기 / 다시 보이기."""
    hidden = 1 if (request.get_json(silent=True) or {}).get("hidden") else 0
    conn = database.connect()
    try:
        conn.execute("UPDATE reviews SET hidden = ? WHERE id = ?", (hidden, review_id))
    finally:
        conn.close()
    return jsonify(ok=True, hidden=bool(hidden))


@app.delete("/api/owner/reviews/<int:review_id>")
@owner_required
def api_owner_review_delete(review_id):
    conn = database.connect()
    try:
        delete_review_rows(conn, "id = ?", (review_id,))
    finally:
        conn.close()
    return jsonify(ok=True)


@app.get("/api/owner/designs")
@owner_required
def api_owner_designs():
    conn = database.connect()
    try:
        rows = conn.fetchall("SELECT id, menu FROM design_photos ORDER BY id DESC")
    finally:
        conn.close()
    return jsonify(designs=[design_item(p) for p in rows], max=DESIGN_MAX)


@app.post("/api/owner/designs")
@owner_required
def api_owner_design_add():
    """디자인 사진 1장 올리기 (여러 장은 화면에서 한 장씩 차례로 보내요). menu: 시술 id (선택)."""
    request.max_content_length = photos.MAX_UPLOAD_BYTES
    try:
        f = request.files.get("photo")
        menu = str(request.form.get("menu") or "")[:40]
    except RequestEntityTooLarge:
        return jsonify(error="사진이 너무 커요."), 413
    if not f:
        return jsonify(error="사진을 골라 주세요."), 400
    if menu and not menu_of(menu):
        return jsonify(error="없는 시술이에요."), 400
    try:
        pic = photos.clean(f.read())
    except photos.PhotoError as e:
        return jsonify(error=str(e)), 400
    conn = database.connect()
    try:
        n = conn.fetchone("SELECT COUNT(*) AS n FROM design_photos")["n"]
        if int(n) >= DESIGN_MAX:
            return jsonify(error=f"디자인 사진은 {DESIGN_MAX}장까지 올릴 수 있어요. 오래된 사진을 지우고 올려 주세요."), 400
        pid = conn.insert("INSERT INTO design_photos (menu, data, created_at) VALUES (?, ?, ?)",
                          (menu, pic, now_kst().isoformat(timespec="seconds")))
    finally:
        conn.close()
    return jsonify(ok=True, id=pid)


@app.delete("/api/owner/designs/<int:photo_id>")
@owner_required
def api_owner_design_delete(photo_id):
    conn = database.connect()
    try:
        conn.execute("DELETE FROM design_photos WHERE id = ?", (photo_id,))
    finally:
        conn.close()
    return jsonify(ok=True)


@app.delete("/api/owner/reviews/photos/<int:photo_id>")
@owner_required
def api_owner_review_photo_delete(photo_id):
    """사진 한 장만 지워요 (리뷰 글은 남아요)."""
    conn = database.connect()
    try:
        conn.execute("DELETE FROM review_photos WHERE id = ?", (photo_id,))
    finally:
        conn.close()
    return jsonify(ok=True)


# ===== 서버 준비 상태 확인 =====
def setup_problems():
    """지금 서버가 예약을 받을 수 없는 이유 목록 (없으면 빈 목록)."""
    problems = list(SETUP_PROBLEMS)
    if not problems:
        try:
            database.init_db()  # 처음 한 번만 표를 만들어요
        except Exception as e:  # 데이터베이스 주소가 틀렸거나 연결이 안 될 때
            app.logger.exception("데이터베이스 연결 실패")
            problems.append(f"데이터베이스에 연결하지 못했어요 ({type(e).__name__})")
    return problems


@app.before_request
def check_setup():
    if request.path.startswith("/api/") and request.path != "/api/health":
        problems = setup_problems()
        if problems:
            return jsonify(error="사이트 설정이 아직 끝나지 않았어요: " + " / ".join(problems), setup=problems), 503


@app.get("/api/cron/purge")
def api_cron_purge():
    """매일 밤 버셀이 자동으로 불러서 보관 기간이 지난 손님 정보를 지워요.
    버셀 환경 변수 CRON_SECRET 이 있으면, 그 값을 아는 버셀만 부를 수 있어요."""
    secret = os.environ.get("CRON_SECRET")
    if ON_SERVER and not secret:
        return jsonify(error="CRON_SECRET이 설정되지 않았어요."), 403
    if secret and not hmac.compare_digest(request.headers.get("Authorization", "").encode(), f"Bearer {secret}".encode()):
        return jsonify(error="권한이 없어요."), 401
    conn = database.connect()
    try:
        deleted = purge_old_data(conn)
    finally:
        conn.close()
    return jsonify(ok=True, deleted_bookings=deleted)


@app.get("/privacy")
def privacy_page():
    return send_from_directory(STATIC_DIR, "privacy.html")


SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self' 'inline-speculation-rules'; style-src 'self' 'unsafe-inline'; "
                                "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
                                "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(self), geolocation=(), microphone=(self), payment=()",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


@app.after_request
def add_security_headers(resp):
    for k, v in SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    if request.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@app.before_request
def block_cross_site_requests():
    """다른 사이트에서 몰래 우리 서버로 예약·취소·로그인 요청을 보내는 걸 막아요."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/"):
        origin = request.headers.get("Origin")
        if origin and origin.split("://", 1)[-1].rstrip("/") != request.host:
            return jsonify(error="허용되지 않은 요청이에요."), 403


@app.get("/api/health")
def api_health():
    """설정 점검용 주소. 비밀 값은 보여주지 않고, 무엇이 빠졌는지만 알려줘요."""
    problems = setup_problems()
    return jsonify(ok=not problems, problems=problems,
                   database="postgres" if database.database_url() else "sqlite",
                   database_region=database.database_region(),
                   server_region=os.environ.get("VERCEL_REGION", ""),
                   server="vercel" if ON_SERVER else "local"), (200 if not problems else 503)


if __name__ == "__main__":
    if not os.environ.get("OWNER_PASSWORD"):
        print("⚠️  연습용 관리자 비밀번호(practice1234)를 쓰고 있어요. 실제 운영 전에 OWNER_PASSWORD를 꼭 바꾸세요.")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
