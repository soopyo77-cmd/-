"""관리자: 리뷰 관리(숨기기·삭제), 리뷰 QR 그림."""

from flask import Blueprint, current_app, jsonify, request

import core
import database
from routes.admin import load_booking
from routes.admin_auth import owner_required
from routes.reviews import delete_review_rows, public_review, with_photos


bp = Blueprint("admin_content", __name__)


def site_url():
    host = request.host_url.rstrip("/")
    return "https://" + host.split("://", 1)[1] if core.ON_SERVER else host


def qr_svg(url):
    """주소 → QR 그림(SVG)."""
    import io
    import segno
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=10, border=2, dark="#2a2230", light="#ffffff",
                                    xmldecl=False, svgns=True)
    resp = current_app.response_class(buf.getvalue(), mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.get("/api/owner/bookings/<int:booking_id>/review-qr.svg")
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


@bp.get("/api/owner/review-qr.svg")
@owner_required
def api_owner_counter_qr():
    """카운터에 붙여 둘 리뷰 QR (휴대폰 번호만 넣고 써요)."""
    return qr_svg(f"{site_url()}/review")


@bp.get("/api/owner/reviews")
@owner_required
def api_owner_reviews():
    conn = database.connect()
    try:
        rows = conn.fetchall("SELECT * FROM reviews ORDER BY id DESC LIMIT 200")
        items = with_photos(conn, [{**public_review(r), "created_at": r["created_at"]} for r in rows])
    finally:
        conn.close()
    return jsonify(reviews=items)


@bp.post("/api/owner/reviews/<int:review_id>/hidden")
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


@bp.delete("/api/owner/reviews/<int:review_id>")
@owner_required
def api_owner_review_delete(review_id):
    conn = database.connect()
    try:
        delete_review_rows(conn, "id = ?", (review_id,))
    finally:
        conn.close()
    return jsonify(ok=True)


@bp.delete("/api/owner/reviews/photos/<int:photo_id>")
@owner_required
def api_owner_review_photo_delete(photo_id):
    """사진 한 장만 지워요 (리뷰 글은 남아요)."""
    conn = database.connect()
    try:
        conn.execute("DELETE FROM review_photos WHERE id = ?", (photo_id,))
    finally:
        conn.close()
    return jsonify(ok=True)
