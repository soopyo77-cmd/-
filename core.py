"""여러 기능이 같이 쓰는 기본 도구 모음.

- 환경 설정(버셀인지, 관리자 비밀번호, 빠진 설정 목록)
- 시간(한국 시간), 오류 종류, 너무 자주 하는 시도 막기, 오래된 정보 지우기, 전화번호 정리

기능별 파일(routes/)이 `core.now_kst()`처럼 불러 써요. now_kst·ON_SERVER는 자동 검사에서 바꿔 끼우기 때문에
`from core import now_kst`가 아니라 항상 `core.`를 붙여서 불러요.
"""

import hashlib
import os
import re
import secrets
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import current_app, jsonify, request

import database
from config import TIMEZONE

KST = ZoneInfo(TIMEZONE)
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(ROOT_DIR, "public", "static")

# ===== 비밀 설정 (서버가 켜질 때 configure()가 환경변수를 읽어서 채워요) =====
ON_SERVER = False          # 버셀(인터넷)에서 돌고 있는지
OWNER_PASSWORD = ""        # 관리자 비밀번호
SETUP_PROBLEMS = []        # 버셀에서 빠진 설정 목록. 하나라도 있으면 예약·로그인을 막고 화면에 알려줘요
_last_purge = 0.0


def configure():
    """환경변수를 읽어서 설정을 정해요. app.py가 서버를 만들 때 한 번 불러요. 비밀 키(SECRET_KEY)를 돌려줘요."""
    global ON_SERVER, OWNER_PASSWORD, SETUP_PROBLEMS, _last_purge
    # 버셀(인터넷)에서는 VERCEL이라는 환경변수가 자동으로 생겨요.
    ON_SERVER = bool(os.environ.get("VERCEL"))
    secret_key = os.environ.get("SECRET_KEY")
    owner_password = os.environ.get("OWNER_PASSWORD")
    # 버셀에서 빠진 설정이 있으면 여기에 모아요. (연습용 비밀번호로 인터넷에 열리는 걸 막기 위해서예요)
    SETUP_PROBLEMS = []
    if ON_SERVER:
        if not database.database_url():
            SETUP_PROBLEMS.append("데이터베이스가 연결되지 않았어요 (버셀 Storage에서 Neon을 연결해 주세요)")
        if not owner_password:
            SETUP_PROBLEMS.append("OWNER_PASSWORD(관리자 비밀번호)가 없어요")
        if not secret_key:
            SETUP_PROBLEMS.append("SECRET_KEY가 없어요")
    OWNER_PASSWORD = owner_password or "practice1234"  # 내 컴퓨터에서 연습할 때만 쓰는 비밀번호
    _last_purge = 0.0
    return secret_key or secrets.token_hex(32)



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
    return hashlib.sha256(f"{current_app.secret_key}|ip|{ip.strip()}".encode()).hexdigest()[:32]


def phone_key(phone):
    return hashlib.sha256(f"{current_app.secret_key}|phone|{phone}".encode()).hexdigest()[:32]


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
    conn.execute("DELETE FROM days_off WHERE end_date < ?", (today,))  # 지난 쉬는 날은 필요 없어요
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


def now_kst():
    return datetime.now(KST)


def normalize_phone(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    if not PHONE_RE.match(digits):
        raise BookingError("휴대폰 번호를 다시 확인해 주세요. (예: 010-1234-5678)")
    return f"{digits[:3]}-{digits[3:-4]}-{digits[-4:]}"


def mask_name(name):
    """홍길동 → 홍*동, 김민 → 김*"""
    name = str(name)
    if len(name) <= 1:
        return name
    if len(name) == 2:
        return name[0] + "*"
    return name[0] + "*" * (len(name) - 2) + name[-1]


def lookup_guard(conn):
    who = client_key()
    if (count_events(conn, "lookup_fail", who, LOGIN_LOCK_SECONDS) >= LOOKUP_MAX_FAILS
            or count_events(conn, "lookup_fail", None, LOGIN_LOCK_SECONDS) >= LOOKUP_GLOBAL_MAX_FAILS):
        return who, (jsonify(error="여러 번 잘못 입력해서 15분 동안 조회할 수 없어요. 잠시 후 다시 시도하거나 가게로 연락 주세요."), 429)
    return who, None
