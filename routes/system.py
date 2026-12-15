"""서버 공통 동작: 설정 점검, 메뉴 불러오기, 보안 머리말, 다른 사이트 요청 막기, 매일 밤 정리, 상태 확인.

아래 before_app_request 세 개는 모든 요청 앞에서 이 순서(메뉴 불러오기 → 설정 점검 → 다른 사이트 막기)로 돌아요.
"""

import hmac
import os

from flask import Blueprint, current_app, jsonify, request

import core
import database
import menus


bp = Blueprint("system", __name__)


@bp.before_app_request
def load_menu_settings():
    """관리자가 고친 메뉴·가격을 불러와요 (20초마다 한 번)."""
    if request.path.startswith("/api/") and request.path != "/api/health" and not setup_problems():
        conn = database.connect()
        try:
            menus.refresh(conn)
        finally:
            conn.close()


# ===== 서버 준비 상태 확인 =====
def setup_problems():
    """지금 서버가 예약을 받을 수 없는 이유 목록 (없으면 빈 목록)."""
    problems = list(core.SETUP_PROBLEMS)
    if not problems:
        try:
            database.init_db()  # 처음 한 번만 표를 만들어요
        except Exception as e:  # 데이터베이스 주소가 틀렸거나 연결이 안 될 때
            current_app.logger.exception("데이터베이스 연결 실패")
            problems.append(f"데이터베이스에 연결하지 못했어요 ({type(e).__name__})")
    return problems


@bp.before_app_request
def check_setup():
    if request.path.startswith("/api/") and request.path != "/api/health":
        problems = setup_problems()
        if problems:
            return jsonify(error="사이트 설정이 아직 끝나지 않았어요: " + " / ".join(problems), setup=problems), 503


@bp.get("/api/cron/purge")
def api_cron_purge():
    """매일 밤 버셀이 자동으로 불러서 보관 기간이 지난 손님 정보를 지워요.
    버셀 환경 변수 CRON_SECRET 이 있으면, 그 값을 아는 버셀만 부를 수 있어요."""
    secret = os.environ.get("CRON_SECRET")
    if core.ON_SERVER and not secret:
        return jsonify(error="CRON_SECRET이 설정되지 않았어요."), 403
    if secret and not hmac.compare_digest(request.headers.get("Authorization", "").encode(), f"Bearer {secret}".encode()):
        return jsonify(error="권한이 없어요."), 401
    conn = database.connect()
    try:
        deleted = core.purge_old_data(conn)
    finally:
        conn.close()
    return jsonify(ok=True, deleted_bookings=deleted)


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


@bp.after_app_request
def add_security_headers(resp):
    for k, v in SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    if request.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@bp.before_app_request
def block_cross_site_requests():
    """다른 사이트에서 몰래 우리 서버로 예약·취소·로그인 요청을 보내는 걸 막아요."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/"):
        origin = request.headers.get("Origin")
        if origin and origin.split("://", 1)[-1].rstrip("/") != request.host:
            return jsonify(error="허용되지 않은 요청이에요."), 403


@bp.get("/api/health")
def api_health():
    """설정 점검용 주소. 비밀 값은 보여주지 않고, 무엇이 빠졌는지만 알려줘요."""
    problems = setup_problems()
    return jsonify(ok=not problems, problems=problems,
                   database="postgres" if database.database_url() else "sqlite",
                   database_region=database.database_region(),
                   server_region=os.environ.get("VERCEL_REGION", ""),
                   server="vercel" if core.ON_SERVER else "local"), (200 if not problems else 503)
