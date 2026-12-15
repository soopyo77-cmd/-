"""관리자 로그인·로그아웃과, 관리자만 들어갈 수 있게 막는 도구(owner_required)."""

import hmac
import time
from functools import wraps

from flask import Blueprint, jsonify, request, send_from_directory, session

import ai_fill
import core
import database
from core import (LOGIN_GLOBAL_MAX_FAILS, LOGIN_LOCK_SECONDS, LOGIN_MAX_FAILS, STATIC_DIR, add_event,
                  client_key, count_events)


bp = Blueprint("admin_auth", __name__)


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


@bp.get("/owner")
def owner_page():
    return send_from_directory(STATIC_DIR, "owner.html")


@bp.post("/api/owner/login")
def api_login():
    password = str((request.get_json(silent=True) or {}).get("password", ""))[:200]
    who = client_key()
    conn = database.connect()
    try:
        if (count_events(conn, "login_fail", who, LOGIN_LOCK_SECONDS) >= LOGIN_MAX_FAILS
                or count_events(conn, "login_fail", None, LOGIN_LOCK_SECONDS) >= LOGIN_GLOBAL_MAX_FAILS):
            return jsonify(error="비밀번호를 여러 번 틀려서 15분 동안 로그인할 수 없어요. 잠시 후 다시 시도해 주세요."), 429
        if not hmac.compare_digest(password.encode(), core.OWNER_PASSWORD.encode()):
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


@bp.post("/api/owner/logout")
def api_logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/api/owner/me")
def api_me():
    return jsonify(owner=owner_logged_in(), ai=ai_fill.enabled())
