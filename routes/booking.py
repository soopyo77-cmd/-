"""손님 예약: 첫 화면·예약 화면, 가게 정보, 빈 시간 조회, 예약 만들기."""

from urllib.parse import quote

from flask import Blueprint, jsonify, request, send_from_directory

import core
import database
import menus
import sms
from booking_logic import (BookingError, available_starts, booking_summary, busy_ranges, create_booking,
                           free_designer, load_days_off, off_busy, open_days)
from config import DESIGNERS, SHOP, designer_of, menu_of
from core import STATIC_DIR


bp = Blueprint("booking", __name__)


# ===== 손님용 화면과 API =====
@bp.get("/")
def landing_page():
    """맨 앞 화면: 로고와 지점 고르기 (인계동 본점 / 동탄호수점)."""
    return send_from_directory(STATIC_DIR, "landing.html")


@bp.get("/dongtan")
def home_page():
    """동탄호수점 첫 화면: 가게 소개, 오늘 예약 가능한 시간, 지도·인스타그램·예약 버튼."""
    return send_from_directory(STATIC_DIR, "home.html")


@bp.get("/book")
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


@bp.get("/api/config")
def api_config():
    return jsonify(shop=shop_public_info(), menu=menus.visible(), designers=DESIGNERS, days=open_days())


@bp.get("/api/today")
def api_today():
    """오늘 아직 예약할 수 있는 시작 시간들 (선생님 아무나, 가장 짧은 시술 기준).
    손님 이름이나 번호는 절대 보내지 않고, 시간만 보내요."""
    today = open_days()[0]
    shortest = min(m["min"] for m in menus.visible())
    if today["closed"]:
        return jsonify(date=today["date"], label=today["label"], closed=True, times=[], slots=[])
    conn = database.connect()
    try:
        now = core.now_kst()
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


@bp.get("/api/availability-all")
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
        days_off = load_days_off(conn)
    finally:
        conn.close()
    busy_by_date = {}
    for r in rows:
        busy_by_date.setdefault(r["date"], []).append((r["designer"], r["start"], r["end"]))
    for d in days:  # 쉬는 선생님은 그날 하루 종일 예약이 있는 것처럼 봐요
        busy_by_date.setdefault(d["date"], []).extend(off_busy(days_off, d["date"]))
    result = {d["date"]: available_starts(None, d["date"], menu_id, designer, busy_by_date.get(d["date"], []))
              for d in days}
    return jsonify(days=result)


@bp.get("/api/availability")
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


@bp.post("/api/bookings")
def api_create_booking():
    try:
        b, text = create_booking(request.get_json(silent=True) or {}, "online")
    except BookingError as e:
        return jsonify(error=str(e)), e.status
    summary = booking_summary(b)
    summary.update(code=b["code"], my_url=f"/my/{b['token']}")
    return jsonify(booking=summary, sms=text), 201


@bp.get("/privacy")
def privacy_page():
    return send_from_directory(STATIC_DIR, "privacy.html")
