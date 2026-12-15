"""손님 리뷰: 리뷰 보기·쓰기·삭제, 사진 갤러리, 카운터 QR로 쓰기."""

import hmac
import json
import re
from datetime import timedelta

from flask import Blueprint, current_app, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

import ai_fill
import ai_review
import core
import database
import photos
from booking_logic import BookingError, booking_summary
from config import menu_of
from core import STATIC_DIR, TooManyRequests, add_event, client_key, count_events, lookup_guard, mask_name
from routes.admin_auth import owner_logged_in


bp = Blueprint("reviews", __name__)


# ===== 손님 리뷰 =====
REVIEW_MIN_TEXT = 5
REVIEW_MAX_TEXT = 500
REVIEW_PAGE = 20
REVIEW_DAYS = 7            # 방문한 날로부터 7일 안에만 리뷰를 쓸 수 있어요
REVIEW_MAX_PER_HOUR = 30   # 같은 곳에서 1시간에 리뷰 쓰기·지우기 30번까지 (가게 와이파이를 같이 쓰는 손님들 생각)
FIND_MAX_PER_HOUR = 20     # 카운터 QR: 같은 곳에서 1시간에 번호로 찾기 20번까지


def review_problem(b):
    """이 예약에 지금 리뷰를 쓸 수 없는 이유 (쓸 수 있으면 빈 글자)."""
    now = core.now_kst()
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
    sig = hmac.new(current_app.secret_key.encode(), f"review|{b['id']}|{b['phone']}".encode(), "sha256").hexdigest()[:32]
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


@bp.get("/reviews")
def reviews_page():
    return send_from_directory(STATIC_DIR, "reviews.html")


@bp.get("/api/reviews")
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


@bp.post("/api/reviews")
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
             core.now_kst().isoformat(timespec="seconds")))
        for i, pic in enumerate(pics):
            conn.execute("INSERT INTO review_photos (review_id, pos, data, created_at) VALUES (?, ?, ?, ?)",
                         (rid, i, pic, core.now_kst().isoformat(timespec="seconds")))
        r = conn.fetchone("SELECT * FROM reviews WHERE id = ?", (rid,))
        return jsonify(ok=True, review=with_photos(conn, [public_review(r)])[0])
    except BookingError as e:
        return jsonify(error=str(e)), e.status
    finally:
        conn.close()


REVIEW_AI_MAX_PER_DAY = 300  # 리뷰 문장 만들기: 하루 전체 300번까지 AI 사용 (넘으면 기본 문장)


@bp.post("/api/reviews/draft")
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


@bp.post("/api/reviews/delete")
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


@bp.get("/api/reviews/gallery")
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


@bp.get("/api/reviews/photos/<int:photo_id>.jpg")
def api_review_photo(photo_id):
    """리뷰 사진. 가게에서 숨긴 리뷰의 사진은 사장님(로그인)만 볼 수 있어요."""
    conn = database.connect()
    try:
        p = conn.fetchone("SELECT p.data, r.hidden FROM review_photos p JOIN reviews r ON r.id = p.review_id WHERE p.id = ?", (photo_id,))
    finally:
        conn.close()
    if not p or (p["hidden"] and not owner_logged_in()):
        return jsonify(error="사진을 찾을 수 없어요."), 404
    resp = current_app.response_class(bytes(p["data"]), mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, no-store" if p["hidden"] else "public, max-age=600"
    return resp


@bp.get("/review")
def review_write_page():
    return send_from_directory(STATIC_DIR, "review.html")


@bp.post("/api/reviews/find")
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
