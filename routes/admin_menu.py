"""관리자: 시술 메뉴·가격 관리 (추가, 고치기, 처음 값으로 되돌리기)."""

from flask import Blueprint, jsonify, request

import database
import menus
from config import MENU
from routes.admin_auth import owner_required


bp = Blueprint("admin_menu", __name__)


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


@bp.get("/api/owner/menu")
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


@bp.post("/api/owner/menu")
@owner_required
def api_owner_menu_add():
    data = request.get_json(silent=True) or {}
    return menu_action(lambda conn: menus.save(conn, None, data))


@bp.put("/api/owner/menu/<menu_id>")
@owner_required
def api_owner_menu_save(menu_id):
    data = request.get_json(silent=True) or {}
    return menu_action(lambda conn: menus.save(conn, menu_id, data))


@bp.post("/api/owner/menu/<menu_id>/restore")
@owner_required
def api_owner_menu_restore(menu_id):
    return menu_action(lambda conn: menus.restore(conn, menu_id))
