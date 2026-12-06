"""관리자 화면에서 고친 메뉴·가격을 적용해요.

기본 메뉴는 config.py의 MENU예요. 사장님이 관리자 화면에서 가격·시간·이름을 고치거나,
메뉴를 숨기거나, 새 메뉴를 추가하면 그 내용을 데이터베이스(menu_settings 표)에 저장해요.
config.MENU 목록을 '그 자리에서' 바꿔서, MENU를 쓰는 다른 파일(문자·AI·기본 채우기)도 같은 메뉴를 보게 해요.
"""
import copy
import json
import re
import secrets
import time

import config

DEFAULT_MENU = copy.deepcopy(config.MENU)   # 처음 config.py에 적힌 메뉴 (고치기 전)
CACHE_SECONDS = 20                          # 다른 서버에서 고친 내용이 늦어도 20초 안에 보여요
EDITABLE = ("name", "short", "cat", "min", "price", "member_price", "price_from", "hidden")
MAX_CUSTOM = 30

_loaded_at = 0.0


class MenuError(Exception):
    pass


def _apply(rows):
    by_id = {r["id"]: json.loads(r["data"]) for r in rows}
    out = []
    for base in DEFAULT_MENU:
        m = copy.deepcopy(base)
        m.update(by_id.pop(base["id"], {}))
        m["custom"] = False
        out.append(m)
    # 새로 추가한 메뉴: 같은 종류(cat)의 마지막 메뉴 바로 뒤에 넣어요 (없으면 맨 뒤)
    for mid, data in sorted(by_id.items(), key=lambda kv: kv[1].get("added", 0)):
        if not data.get("name"):
            continue
        m = {"id": mid, "instagram": "", "custom": True, **data}
        pos = max((i for i, x in enumerate(out) if x.get("cat") == m.get("cat")), default=len(out) - 1)
        out.insert(pos + 1, m)
    for m in out:
        m.pop("added", None)
        if not m.get("member_price"):
            m.pop("member_price", None)
        if not m.get("short"):
            m.pop("short", None)
        m["price_from"] = bool(m.get("price_from"))
        m["hidden"] = bool(m.get("hidden"))
    config.MENU[:] = out


def refresh(conn, force=False):
    """필요하면(20초마다, 또는 고친 직후) 데이터베이스에서 메뉴 설정을 다시 읽어요."""
    global _loaded_at
    if not force and time.time() - _loaded_at < CACHE_SECONDS:
        return
    _apply(conn.fetchall("SELECT id, data FROM menu_settings"))
    _loaded_at = time.time()


def reset_cache():
    global _loaded_at
    _loaded_at = 0.0


def visible():
    """손님에게 보여줄 메뉴 (숨긴 메뉴 빼고)."""
    return [m for m in config.MENU if not m.get("hidden")]


def _int(v, lo, hi, what):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise MenuError(f"{what}을(를) 숫자로 적어 주세요.")
    if not lo <= n <= hi:
        raise MenuError(f"{what}은(는) {lo:,}~{hi:,} 사이로 적어 주세요.")
    return n


def clean(data):
    """관리자가 보낸 값을 검사해서 저장할 모양으로 만들어요."""
    out = {}
    name = str(data.get("name") or "").strip()[:40]
    if not name:
        raise MenuError("메뉴 이름을 적어 주세요.")
    out["name"] = name
    out["short"] = str(data.get("short") or "").strip()[:20]
    cat = str(data.get("cat") or "").strip()[:30]
    if not cat:
        raise MenuError("종류(예: 손 젤)를 적어 주세요.")
    out["cat"] = cat
    out["min"] = _int(data.get("min"), 10, 600, "시술 시간(분)")
    if out["min"] % 10:
        raise MenuError("시술 시간은 10분 단위로 적어 주세요.")
    out["price"] = _int(data.get("price"), 0, 5_000_000, "가격")
    mp = data.get("member_price")
    out["member_price"] = _int(mp, 0, 5_000_000, "정액권 가격") if str(mp or "").strip() not in ("", "0") else 0
    out["price_from"] = bool(data.get("price_from"))
    out["hidden"] = bool(data.get("hidden"))
    return out


def save(conn, menu_id, data):
    """기존 메뉴 고치기 (menu_id) 또는 새 메뉴 추가 (menu_id 없음). 저장한 메뉴 id를 돌려줘요."""
    values = clean(data)
    if menu_id:
        if not re.fullmatch(r"[a-z0-9_]{1,40}", menu_id) or not any(m["id"] == menu_id for m in config.MENU):
            raise MenuError("없는 메뉴예요.")
        old = conn.fetchone("SELECT data FROM menu_settings WHERE id = ?", (menu_id,))
        if old:
            added = json.loads(old["data"]).get("added")
            if added:
                values["added"] = added
        conn.execute("DELETE FROM menu_settings WHERE id = ?", (menu_id,))
    else:
        n = conn.fetchone("SELECT COUNT(*) AS n FROM menu_settings WHERE substr(id, 1, 2) = 'm_'")
        if n and int(n["n"]) >= MAX_CUSTOM:
            raise MenuError(f"새 메뉴는 {MAX_CUSTOM}개까지 추가할 수 있어요.")
        menu_id = "m_" + secrets.token_hex(4)
        values["added"] = int(time.time())
    conn.execute("INSERT INTO menu_settings (id, data) VALUES (?, ?)", (menu_id, json.dumps(values, ensure_ascii=False)))
    refresh(conn, force=True)
    return menu_id


def restore(conn, menu_id):
    """기본 메뉴를 config.py에 적힌 처음 값으로 되돌려요. (새로 추가한 메뉴는 되돌릴 수 없어요)"""
    if not any(m["id"] == menu_id for m in DEFAULT_MENU):
        raise MenuError("처음부터 있던 메뉴만 되돌릴 수 있어요.")
    conn.execute("DELETE FROM menu_settings WHERE id = ?", (menu_id,))
    refresh(conn, force=True)
