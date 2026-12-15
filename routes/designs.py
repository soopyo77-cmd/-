"""디자인 사진: 동탄호수점 첫 화면 슬라이드와, 사장님의 디자인 사진 올리기·지우기."""

from flask import Blueprint, current_app, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

import core
import database
import photos
from config import menu_of
from routes.admin_auth import owner_required
from routes.reviews import bookable_menu


bp = Blueprint("designs", __name__)


# ===== 디자인 사진 슬라이드 (동탄호수점 첫 화면) =====
DESIGN_MAX = 30          # 사장님 디자인 사진은 30장까지
SLIDE_REVIEW_PHOTOS = 12  # 슬라이드 뒤쪽에 붙는 최근 후기 사진 수


def design_item(p):
    m = menu_of(p["menu"]) if p["menu"] else None
    return {"id": p["id"], "url": f"/api/designs/photos/{p['id']}.jpg", "kind": "design",
            "menu": m["id"] if m else None, "menu_name": m["name"] if m else ""}


@bp.get("/api/designs")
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


@bp.get("/api/designs/photos/<int:photo_id>.jpg")
def api_design_photo(photo_id):
    conn = database.connect()
    try:
        p = conn.fetchone("SELECT data FROM design_photos WHERE id = ?", (photo_id,))
    finally:
        conn.close()
    if not p:
        return jsonify(error="사진을 찾을 수 없어요."), 404
    resp = current_app.response_class(bytes(p["data"]), mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@bp.get("/api/owner/designs")
@owner_required
def api_owner_designs():
    conn = database.connect()
    try:
        rows = conn.fetchall("SELECT id, menu FROM design_photos ORDER BY id DESC")
    finally:
        conn.close()
    return jsonify(designs=[design_item(p) for p in rows], max=DESIGN_MAX)


@bp.post("/api/owner/designs")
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
                          (menu, pic, core.now_kst().isoformat(timespec="seconds")))
    finally:
        conn.close()
    return jsonify(ok=True, id=pid)


@bp.delete("/api/owner/designs/<int:photo_id>")
@owner_required
def api_owner_design_delete(photo_id):
    conn = database.connect()
    try:
        conn.execute("DELETE FROM design_photos WHERE id = ?", (photo_id,))
    finally:
        conn.close()
    return jsonify(ok=True)
